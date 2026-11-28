"""Quantitative analysis, risk, trajectory prediction, intent and priority (PS-1 §6.3, §6.4).

This engine consumes the same stored observations as replay and classification. It is
deterministic: the same exercise and reference point always produce the same assessment.
Every output carries the observation ids it rests on, so a finding can cite them.

Honest scope
------------
* Trajectory prediction is **linear extrapolation in local ENU coordinates** with an
  uncertainty cone that grows with look-ahead time. It is not a manoeuvre model and it
  does not claim to predict a deliberate turn. The cone is the uncertainty statement.
* "Reference point" is the defended area of interest. Until AD asset models ship (§11),
  the endpoint defaults to the centroid of the exercise's observations and accepts an
  explicit ``ref_lat``/``ref_lon`` override. The response names which was used.
* Intent hypotheses are rule-derived readings of observable behaviour, with evidence.
  They are assessments for a human to weigh, not determinations.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from ..models import Observation, Track

EARTH_R = 6371000.0  # metres


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _local_xy(lat0: float, lon0: float, lat: float, lon: float) -> tuple[float, float]:
    """Approximate local East/North metres around (lat0, lon0). Valid over exercise scale."""
    x = math.radians(lon - lon0) * EARTH_R * math.cos(math.radians(lat0))
    y = math.radians(lat - lat0) * EARTH_R
    return x, y


def _latlon(lat0: float, lon0: float, x: float, y: float) -> tuple[float, float]:
    lat = lat0 + math.degrees(y / EARTH_R)
    lon = lon0 + math.degrees(x / (EARTH_R * math.cos(math.radians(lat0))))
    return round(lat, 6), round(lon, 6)


def _ordered(db: Session, exercise_id: str, track_id: str) -> list[Observation]:
    return (
        db.query(Observation)
        .filter(Observation.exercise_id == exercise_id, Observation.track_id == track_id)
        .order_by(Observation.observed_at.asc())
        .all()
    )


def exercise_centroid(db: Session, exercise_id: str) -> tuple[float, float]:
    """Centroid of all recorded positions — the default defended-area proxy."""
    rows = (
        db.query(Observation.latitude, Observation.longitude)
        .filter(Observation.exercise_id == exercise_id)
        .all()
    )
    if not rows:
        return 0.0, 0.0
    return (round(sum(r[0] for r in rows) / len(rows), 6),
            round(sum(r[1] for r in rows) / len(rows), 6))


def _velocity(observations: list[Observation]) -> tuple[float, float, float]:
    """Mean East/North velocity (m/s) and its magnitude from consecutive fixes."""
    if len(observations) < 2:
        return 0.0, 0.0, 0.0
    # Use the most recent window — a turn should affect the forward projection.
    window = observations[-6:] if len(observations) > 6 else observations
    lat0 = window[0].latitude
    lon0 = window[0].longitude
    vx = vy = 0.0
    pairs = 0
    for prev, cur in zip(window, window[1:]):
        dt = (_utc(cur.observed_at) - _utc(prev.observed_at)).total_seconds()
        if dt <= 0:
            continue
        dx, dy = _local_xy(lat0, lon0, cur.latitude, cur.longitude)
        px, py = _local_xy(lat0, lon0, prev.latitude, prev.longitude)
        vx += (dx - px) / dt
        vy += (dy - py) / dt
        pairs += 1
    if pairs:
        vx, vy = vx / pairs, vy / pairs
    return vx, vy, math.hypot(vx, vy)


def predict_trajectory(observations: list[Observation], horizon_s: int,
                       steps: int = 6) -> dict:
    """Linear extrapolation with an uncertainty radius growing with look-ahead.

    Uncertainty is modelled as 2% of distance travelled plus a fixed 100 m floor,
    which reflects fix resolution and the absence of a manoeuvre model. A wider cone
    is returned for a track whose recent heading varies.
    """
    if not observations:
        return {"available": False, "reason": "no observations", "points": []}
    last = observations[-1]
    lat0, lon0 = last.latitude, last.longitude
    vx, vy, speed = _velocity(observations)

    # Heading variability widens the cone: a weaving track is less predictable.
    headings = [o.heading_deg for o in observations[-6:] if o.heading_deg is not None]
    turn_variability = 0.0
    if len(headings) >= 2:
        deltas = [abs((a - b + 180) % 360 - 180) for a, b in zip(headings, headings[1:])]
        turn_variability = sum(deltas) / len(deltas) / 90.0  # 0..~1
    turn_variability = min(1.0, turn_variability)

    points = []
    for i in range(1, steps + 1):
        t = horizon_s * i / steps
        x, y = vx * t, vy * t
        lat, lon = _latlon(lat0, lon0, x, y)
        travelled = math.hypot(x, y)
        radius = 100.0 + travelled * (0.02 + 0.05 * turn_variability)
        points.append({
            "t_s": round(t, 1), "latitude": lat, "longitude": lon,
            "uncertainty_m": round(radius, 1),
        })
    return {
        "available": True,
        "origin": {"latitude": lat0, "longitude": lon0,
                   "observed_at": _utc(last.observed_at).isoformat() if last.observed_at else None},
        "velocity_east_mps": round(vx, 2),
        "velocity_north_mps": round(vy, 2),
        "speed_mps": round(speed, 2),
        "heading_deg": round((math.degrees(math.atan2(vx, vy)) % 360), 1),
        "turn_variability": round(turn_variability, 3),
        "horizon_s": horizon_s,
        "model": "linear_enu_v1",
        "points": points,
        "evidence_observation_ids": [o.id for o in observations],
    }


def quantitative_metrics(observations: list[Observation], ref_lat: float,
                         ref_lon: float) -> dict:
    """Measurable metrics for §6.3, including CPA and time to the reference point."""
    if not observations:
        return {"available": False}
    last = observations[-1]
    vx, vy, speed = _velocity(observations)
    rx, ry = _local_xy(last.latitude, last.longitude, ref_lat, ref_lon)  # ref relative to track
    # Track position at t relative to its current point: (vx*t, vy*t).
    # Vector from predicted track to reference: (rx - vx*t, ry - vy*t).
    denom = vx * vx + vy * vy
    t_cpa = max(0.0, (rx * vx + ry * vy) / denom) if denom > 0 else 0.0
    cpa_x, cpa_y = rx - vx * t_cpa, ry - vy * t_cpa
    cpa_m = math.hypot(cpa_x, cpa_y)
    distance_m = math.hypot(rx, ry)

    alts = [o.altitude_m for o in observations if o.altitude_m is not None]
    speeds = [o.speed_mps for o in observations if o.speed_mps is not None]
    return {
        "available": True,
        "distance_to_reference_m": round(distance_m, 1),
        "cpa_m": round(cpa_m, 1),
        "time_to_cpa_s": round(t_cpa, 1),
        "closing": bool(denom > 0 and cpa_m < distance_m),
        "altitude_min_m": round(min(alts), 1) if alts else None,
        "altitude_max_m": round(max(alts), 1) if alts else None,
        "mean_speed_mps": round(sum(speeds) / len(speeds), 1) if speeds else None,
        "derived_speed_mps": round(speed, 1),
        "observation_count": len(observations),
        "evidence_observation_ids": [o.id for o in observations],
    }


def risk_assessment(predicted_class: str, confidence: float, metrics: dict,
                    features: dict) -> dict:
    """Composite risk score in 0..100, with the components that produced it.

    The weights are explicit and inspectable so an analyst can challenge the score.
    This is a prioritisation aid, not a targeting determination.
    """
    if not metrics.get("available"):
        return {"available": False, "score": 0.0, "level": "unknown", "components": {}}

    class_weight = {
        "ballistic_missile": 1.00, "cruise_missile": 0.90, "fighter": 0.80,
        "ucav": 0.75, "swarm": 0.70, "uav": 0.50, "drone": 0.40, "unknown": 0.30,
    }.get(predicted_class, 0.30)

    cpa_m = metrics.get("cpa_m", float("inf"))
    proximity = max(0.0, 1.0 - min(cpa_m, 50000.0) / 50000.0)
    closing = 1.0 if metrics.get("closing") else 0.4
    speed = metrics.get("mean_speed_mps") or metrics.get("derived_speed_mps") or 0.0
    speed_factor = min(1.0, speed / 600.0)
    low_alt = features.get("raw", {}).get("altitude_m")
    stealth_factor = 1.0 if (low_alt is not None and low_alt < 200) else 0.7

    score = 100.0 * (
        0.35 * class_weight * (0.6 + 0.4 * confidence)
        + 0.30 * proximity * closing
        + 0.20 * speed_factor
        + 0.15 * stealth_factor
    )
    score = round(min(100.0, max(0.0, score)), 1)
    level = "critical" if score >= 75 else "high" if score >= 55 else "medium" if score >= 30 else "low"
    return {
        "available": True,
        "score": score,
        "level": level,
        "components": {
            "class_weight": class_weight,
            "confidence": confidence,
            "proximity": round(proximity, 3),
            "closing": closing,
            "speed_factor": round(speed_factor, 3),
            "low_altitude_factor": stealth_factor,
        },
        "method": "weighted_score_v1",
    }


def intent_hypotheses(predicted_class: str, metrics: dict, features: dict,
                      trajectory: dict) -> list[dict]:
    """Rule-derived intent hypotheses with the observations/features that support each."""
    if not metrics.get("available"):
        return []
    raw = features.get("raw", {})
    out: list[dict] = []

    def add(intent: str, weight: float, evidence: list[str]):
        out.append({"intent": intent, "weight": round(weight, 3), "evidence": evidence})

    closing = metrics.get("closing", False)
    cpa = metrics.get("cpa_m", 99999)
    if closing and cpa < 15000:
        add("strike", 0.85, ["closing track", f"CPA {cpa:.0f} m to reference point"])
    elif closing:
        add("approach", 0.60, ["closing track", f"CPA {cpa:.0f} m"])

    alt = raw.get("altitude_m")
    if alt is not None and alt < 200 and predicted_class in ("cruise_missile", "drone", "uav"):
        add("low_level_ingress", 0.75, [f"mean altitude {alt:.0f} m", "terrain-following profile"])

    if predicted_class == "ballistic_missile":
        add("high_velocity_strike", 0.90, ["ballistic signature", "steep climb/descent"])

    if predicted_class == "swarm" or (features.get("normalised", {}).get("reports_per_min", 0) > 0.7):
        add("saturation", 0.80, ["high reporting density", "mass/coordinated behaviour"])

    if not closing and cpa > 25000:
        add("standoff_or_reconnaissance", 0.55, ["not closing", f"CPA {cpa:.0f} m"])

    if trajectory.get("turn_variability", 0) > 0.5:
        add("deceptive_manoeuvre", 0.65, ["high heading variability"])

    return sorted(out, key=lambda h: h["weight"], reverse=True)


def analyse_exercise(db: Session, exercise, *, ref_lat: float | None = None,
                     ref_lon: float | None = None, horizon_s: int = 300) -> dict:
    """Full §6.3/§6.4 assessment for every track in an exercise.

    Classification results are read from the stored `classifications` table when present
    so risk and intent build on the explainable assessment the analyst has already seen;
    if classification has not run, predicted_class is 'unknown' and confidence is 0.
    """
    from ..models import Classification

    if ref_lat is None or ref_lon is None:
        ref_lat, ref_lon = exercise_centroid(db, exercise.id)
        ref_source = "exercise_centroid"
    else:
        ref_source = "caller_supplied"

    tracks = db.query(Track).filter(Track.exercise_id == exercise.id).order_by(Track.track_ref).all()
    results = []
    for track in tracks:
        obs = _ordered(db, exercise.id, track.id)
        cls = db.query(Classification).filter(Classification.track_id == track.id).first()
        predicted = cls.predicted_class if cls else "unknown"
        confidence = cls.confidence if cls else 0.0
        cls_features = cls.features if cls and cls.features else {}

        traj = predict_trajectory(obs, horizon_s)
        metrics = quantitative_metrics(obs, ref_lat, ref_lon)
        risk = risk_assessment(predicted, confidence, metrics, cls_features)
        intents = intent_hypotheses(predicted, metrics, cls_features, traj)
        results.append({
            "track_id": track.id,
            "track_ref": track.track_ref,
            "predicted_class": predicted,
            "classification_confidence": confidence,
            "metrics": metrics,
            "trajectory": traj,
            "risk": risk,
            "intents": intents,
        })

    # Priority: risk first, then intent confidence, then classification confidence.
    ranked = sorted(
        results,
        key=lambda r: (
            r["risk"].get("score", 0.0),
            r["intents"][0]["weight"] if r["intents"] else 0.0,
            r["classification_confidence"],
        ),
        reverse=True,
    )
    for i, row in enumerate(ranked, start=1):
        row["priority"] = i

    return {
        "exercise_id": exercise.id,
        "reference_point": {"latitude": ref_lat, "longitude": ref_lon, "source": ref_source},
        "horizon_s": horizon_s,
        "method": "analysis_v1",
        "track_count": len(results),
        "results": ranked,
    }
