"""Adversary air-track classification and quantitative feature extraction (PS-1 §6.1, §6.3).

This is VEGA's first analysis engine. It deliberately sits *apart from* ingestion:

* Import stores only supplied labels (``label_source='provided'``). It never infers.
* Classification is an explicit, audited operation. It derives features from recorded
  observations, scores each threat class, stores the result with
  ``label_source='inferred'``, and records the evidence (observation ids) behind it.

Nothing here is a weapon, and nothing here takes an automated consequential action. A
classification is an assessment a human may accept or reject, not a targeting decision.

Design notes on the model
-------------------------
The scorer is a transparent rule-based baseline, not a trained classifier. Each class
has a feature signature; a track's features are compared to each signature and the
scores are normalised into a confidence. This is intentionally inspectable: an analyst
can see exactly which features drove an assessment, which is a requirement for a
defensible report. A future learned model can replace ``score_signatures`` without
changing the storage, API or UI contract.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from ..models import Classification, Observation, Track

# Target classes from PS-1 §1 / §6.1. 'unknown' is a fallback, not a class.
THREAT_CLASSES = (
    "fighter", "uav", "ucav", "cruise_missile", "ballistic_missile", "drone", "swarm",
)

# Feature signature per class. Values are normalised 0..1 over the ranges below.
# The weights encode domain reasoning and are exposed in the API response as the
# explanation, so an analyst can challenge them.
FEATURE_RANGES = {
    "speed_mps": (0.0, 1000.0),           # 0 m/s .. Mach 3
    "altitude_m": (0.0, 30000.0),         # sea level .. 30 km
    "turn_rate_dps": (0.0, 90.0),         # deg/s
    "acceleration_mps2": (0.0, 200.0),    # m/s^2
    "altitude_change_mps": (0.0, 300.0),  # climb/descent rate magnitude
    "reports_per_min": (0.0, 10.0),       # reporting density (proxy for swarm mass)
}

# signature: feature -> (target normalised value, weight)
SIGNATURES = {
    "fighter": {
        "speed_mps": (0.60, 2.0), "altitude_m": (0.55, 1.0),
        "turn_rate_dps": (0.55, 1.2), "acceleration_mps2": (0.55, 1.0),
    },
    "uav": {
        "speed_mps": (0.18, 1.5), "altitude_m": (0.30, 1.0),
        "turn_rate_dps": (0.25, 1.0), "acceleration_mps2": (0.20, 1.0),
    },
    "ucav": {
        "speed_mps": (0.45, 1.5), "altitude_m": (0.40, 1.0),
        "turn_rate_dps": (0.45, 1.2), "acceleration_mps2": (0.40, 1.0),
    },
    "cruise_missile": {
        "speed_mps": (0.45, 1.5), "altitude_m": (0.08, 2.5),
        "turn_rate_dps": (0.18, 1.0), "acceleration_mps2": (0.15, 1.0),
    },
    "ballistic_missile": {
        "speed_mps": (0.90, 2.5), "altitude_m": (0.75, 1.5),
        "turn_rate_dps": (0.08, 1.0), "acceleration_mps2": (0.60, 1.0),
        "altitude_change_mps": (0.70, 1.5),
    },
    "drone": {
        "speed_mps": (0.08, 1.5), "altitude_m": (0.08, 2.0),
        "turn_rate_dps": (0.30, 1.0), "acceleration_mps2": (0.20, 1.0),
    },
    "swarm": {
        "speed_mps": (0.15, 0.8), "altitude_m": (0.15, 0.8),
        "reports_per_min": (0.70, 2.5),
    },
}

# Classes that are plausible only when their signature's key features exist.
MIN_FEATURES = {"swarm": 3}


def _utc(value: datetime) -> datetime:
    """Coerce a datetime to aware UTC (SQLite returns naive rows)."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _norm(feature: str, value: float) -> float:
    lo, hi = FEATURE_RANGES[feature]
    return max(0.0, min(1.0, (value - lo) / (hi - lo)))


def _angle_delta(a: float, b: float) -> float:
    """Smallest absolute difference between two compass headings, in degrees."""
    d = abs((a - b) % 360.0)
    return min(d, 360.0 - d)


def extract_features(observations: list[Observation], cadence_s: float) -> dict:
    """Compute measurable features from a track's recorded observations.

    Returns raw values, normalised values, and the observation ids used. Missing
    measurements are None and are simply omitted from scoring — never invented.
    """
    ordered = sorted(observations, key=lambda o: _utc(o.observed_at))
    n = len(ordered)
    if n == 0:
        return {"observation_count": 0, "raw": {}, "normalised": {}, "observation_ids": []}

    speeds = [o.speed_mps for o in ordered if o.speed_mps is not None]
    alts = [o.altitude_m for o in ordered if o.altitude_m is not None]
    headings = [o.heading_deg for o in ordered if o.heading_deg is not None]

    speed = sum(speeds) / len(speeds) if speeds else None
    altitude = sum(alts) / len(alts) if alts else None

    # Turn rate: mean absolute heading change per second where both ends are known.
    turns: list[float] = []
    for prev, cur in zip(ordered, ordered[1:]):
        if prev.heading_deg is None or cur.heading_deg is None:
            continue
        dt = (_utc(cur.observed_at) - _utc(prev.observed_at)).total_seconds()
        if dt > 0:
            turns.append(_angle_delta(prev.heading_deg, cur.heading_deg) / dt)
    turn_rate = sum(turns) / len(turns) if turns else None

    # Acceleration: mean absolute speed change per second.
    accels: list[float] = []
    for prev, cur in zip(ordered, ordered[1:]):
        if prev.speed_mps is None or cur.speed_mps is None:
            continue
        dt = (_utc(cur.observed_at) - _utc(prev.observed_at)).total_seconds()
        if dt > 0:
            accels.append(abs(cur.speed_mps - prev.speed_mps) / dt)
    accel = sum(accels) / len(accels) if accels else None

    # Altitude change rate: mean absolute climb/descent per second.
    climbs: list[float] = []
    for prev, cur in zip(ordered, ordered[1:]):
        if prev.altitude_m is None or cur.altitude_m is None:
            continue
        dt = (_utc(cur.observed_at) - _utc(prev.observed_at)).total_seconds()
        if dt > 0:
            climbs.append(abs(cur.altitude_m - prev.altitude_m) / dt)
    climb_rate = sum(climbs) / len(climbs) if climbs else None

    span = (_utc(ordered[-1].observed_at) - _utc(ordered[0].observed_at)).total_seconds()
    reports_per_min = (n / span * 60.0) if span > 0 else None

    raw = {
        "speed_mps": round(speed, 2) if speed is not None else None,
        "altitude_m": round(altitude, 2) if altitude is not None else None,
        "turn_rate_dps": round(turn_rate, 2) if turn_rate is not None else None,
        "acceleration_mps2": round(accel, 2) if accel is not None else None,
        "altitude_change_mps": round(climb_rate, 2) if climb_rate is not None else None,
        "reports_per_min": round(reports_per_min, 2) if reports_per_min is not None else None,
    }
    normalised = {
        key: round(_norm(key, value), 4)
        for key, value in raw.items()
        if value is not None
    }
    return {
        "observation_count": n,
        "raw": raw,
        "normalised": normalised,
        "observation_ids": [o.id for o in ordered],
    }


def score_signatures(features: dict) -> dict:
    """Score every threat class against a track's normalised features.

    Confidence is a weighted similarity in 0..1, calibrated so a class whose key
    features are all present and close to signature scores near 1. A class with no
    supporting features scores 0 and is not returned. Scores are comparative: the
    caller stores the top class and the full ranking as the explanation.
    """
    norm = features.get("normalised", {})
    scores: dict[str, dict] = {}
    for cls, signature in SIGNATURES.items():
        used = {f: norm[f] for f in signature if f in norm}
        if not used:
            continue
        min_needed = MIN_FEATURES.get(cls, 1)
        if len(used) < min_needed:
            continue
        total_weight = sum(signature[f][1] for f in used)
        if total_weight <= 0:
            continue
        similarity = sum(
            weight * max(0.0, 1.0 - abs(used[f] - target))
            for f, (target, weight) in signature.items() if f in used
        ) / total_weight
        scores[cls] = {
            "score": round(similarity, 4),
            "features_used": sorted(used),
        }
    return scores


def classify_track(db: Session, track: Track, cadence_s: float) -> dict:
    """Classify one track from its stored observations. Pure: does not write to the DB."""
    observations = (
        db.query(Observation)
        .filter(Observation.track_id == track.id, Observation.exercise_id == track.exercise_id)
        .order_by(Observation.observed_at.asc())
        .all()
    )
    features = extract_features(observations, cadence_s)
    scores = score_signatures(features)
    ranking = sorted(scores.items(), key=lambda kv: kv[1]["score"], reverse=True)
    predicted = ranking[0][0] if ranking and ranking[0][1]["score"] > 0 else "unknown"
    confidence = ranking[0][1]["score"] if predicted != "unknown" else 0.0
    runner_up = ranking[1] if len(ranking) > 1 else None
    margin = round(confidence - runner_up[1]["score"], 4) if runner_up else round(confidence, 4)
    return {
        "predicted_class": predicted,
        "confidence": round(confidence, 4),
        "margin": margin,
        "ranking": [{"class": c, **v} for c, v in ranking],
        "features": features,
        "method": "rule_signature_v1",
    }


def _cadence(db: Session, exercise_id: str) -> float:
    """Median interval between consecutive observations of the same track."""
    rows = (
        db.query(Observation.track_id, Observation.observed_at)
        .filter(Observation.exercise_id == exercise_id)
        .order_by(Observation.track_id, Observation.observed_at)
        .all()
    )
    deltas: list[float] = []
    prev_t = prev_id = None
    for tid, ts in rows:
        if tid == prev_id and prev_t is not None:
            delta = _utc(ts).timestamp() - _utc(prev_t).timestamp()
            if delta > 0:
                deltas.append(delta)
        prev_id, prev_t = tid, ts
    if not deltas:
        return 0.0
    ordered = sorted(deltas)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2


def classify_exercise(db: Session, exercise, user, *, persist: bool = True) -> dict:
    """Classify every track in an exercise and optionally persist the results.

    Persisting writes one current Classification row per track, with the features,
    full ranking, method version and the observation ids used as evidence. Each row is
    a snapshot: re-running replaces the current row for that track rather than
    appending history, but the audit event records every run.
    """
    tracks = db.query(Track).filter(Track.exercise_id == exercise.id).order_by(Track.track_ref).all()
    cadence = _cadence(db, exercise.id)
    out = []
    for track in tracks:
        result = classify_track(db, track, cadence)
        result["track_id"] = track.id
        result["track_ref"] = track.track_ref
        result["supplied_class"] = track.platform_class
        result["supplied_label_source"] = track.label_source

        if persist:
            existing = db.query(Classification).filter(Classification.track_id == track.id).first()
            if existing is None:
                existing = Classification(track_id=track.id, exercise_id=exercise.id,
                                          organization_id=track.organization_id)
                db.add(existing)
            existing.predicted_class = result["predicted_class"]
            existing.confidence = result["confidence"]
            existing.margin = result["margin"]
            existing.ranking = result["ranking"]
            existing.features = result["features"]
            existing.method = result["method"]
            existing.evidence_observation_ids = result["features"]["observation_ids"]
            existing.classified_by = user.email if user else ""
            existing.supplied_class = track.platform_class
            # Keep supplied labels as supplied; inference is stored separately.
            # The track's own label is only upgraded when it was previously unknown
            # and a human later accepts the classification (a separate operation).
        out.append(result)
    if persist:
        db.commit()
    return {
        "exercise_id": exercise.id,
        "method": "rule_signature_v1",
        "track_count": len(out),
        "results": out,
    }
