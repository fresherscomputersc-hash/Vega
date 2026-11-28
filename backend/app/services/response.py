"""AD coverage, engagement windows and decision-ready responses (PS-1 §6.5, §11).

Given an exercise's assets and the analysis engine's ranked threats, this computes:

* coverage: which assets can reach which predicted track points, with altitude-band checks;
* engagement windows: time intervals where a track is inside a usable asset's envelope;
* response options: ranked, explainable recommendations with expected effectiveness.

The product advises. It does not assign, fire, guide or otherwise act on a weapon.
Every option names the evidence (observation ids, analysis method, asset ref) behind it,
and a human must record a decision.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from ..models import ADAsset
from .analysis import analyse_exercise


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres."""
    R = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def coverage_map(db: Session, exercise, *, ref_lat: float | None = None,
                 ref_lon: float | None = None, horizon_s: int = 300) -> dict:
    """Asset coverage geometry and which predicted points fall inside it."""
    assets = (
        db.query(ADAsset)
        .filter(ADAsset.exercise_id == exercise.id)
        .order_by(ADAsset.ref)
        .all()
    )
    analysis = analyse_exercise(db, exercise, ref_lat=ref_lat, ref_lon=ref_lon, horizon_s=horizon_s)

    rows = []
    for asset in assets:
        covered: list[dict] = []
        for track in analysis["results"]:
            traj = track["trajectory"]
            if not traj.get("available"):
                continue
            hits = []
            for point in traj["points"]:
                dist = _distance_m(asset.latitude, asset.longitude,
                                   point["latitude"], point["longitude"])
                # Altitude band: use the track's observed envelope from metrics.
                alt = track["metrics"].get("altitude_max_m")
                alt_ok = alt is None or (asset.min_altitude_m <= alt <= asset.max_altitude_m)
                if asset.readiness == "ready" and dist <= asset.engagement_radius_m and alt_ok:
                    hits.append({
                        "t_s": point["t_s"], "distance_m": round(dist, 1),
                        "latitude": point["latitude"], "longitude": point["longitude"],
                        "uncertainty_m": point["uncertainty_m"],
                    })
            if hits:
                covered.append({
                    "track_id": track["track_id"], "track_ref": track["track_ref"],
                    "priority": track["priority"], "risk": track["risk"]["score"],
                    "windows": hits,
                })
        rows.append({
            "asset_id": asset.id,
            "ref": asset.ref,
            "name": asset.name,
            "asset_type": asset.asset_type,
            "latitude": asset.latitude,
            "longitude": asset.longitude,
            "engagement_radius_m": asset.engagement_radius_m,
            "altitude_band_m": [asset.min_altitude_m, asset.max_altitude_m],
            "readiness": asset.readiness,
            "covered_tracks": covered,
        })

    return {
        "exercise_id": exercise.id,
        "asset_count": len(rows),
        "assets": rows,
        "reference_point": analysis["reference_point"],
        "method": "coverage_v1",
    }


def response_options(db: Session, exercise, *, ref_lat: float | None = None,
                     ref_lon: float | None = None, horizon_s: int = 300) -> dict:
    """Ranked engagement options for each threat, bounded by available coverage."""
    coverage = coverage_map(db, exercise, ref_lat=ref_lat, ref_lon=ref_lon, horizon_s=horizon_s)
    analysis = analyse_exercise(db, exercise, ref_lat=ref_lat, ref_lon=ref_lon, horizon_s=horizon_s)

    by_track: dict[str, list[dict]] = {}
    for asset in coverage["assets"]:
        for covered in asset["covered_tracks"]:
            by_track.setdefault(covered["track_id"], []).append({
                "asset_ref": asset["ref"],
                "asset_type": asset["asset_type"],
                "radius_m": asset["engagement_radius_m"],
                "first_window_s": covered["windows"][0]["t_s"],
                "last_window_s": covered["windows"][-1]["t_s"],
                "closest_m": min(w["distance_m"] for w in covered["windows"]),
                "readiness": asset["readiness"],
            })

    options = []
    for track in analysis["results"]:
        matches = by_track.get(track["track_id"], [])
        preferred = {
            "ballistic_missile": ("interceptor", 0.85),
            "cruise_missile": ("sam", 0.80),
            "fighter": ("sam", 0.75),
            "ucav": ("sam", 0.70),
            "swarm": ("aaa", 0.65),
            "uav": ("aaa", 0.60),
            "drone": ("aaa", 0.55),
            "unknown": ("sensor", 0.30),
        }.get(track["predicted_class"], ("sensor", 0.30))

        if matches:
            best = sorted(matches, key=lambda m: (
                0 if m["asset_type"] == preferred[0] else 1, m["closest_m"]
            ))[0]
            effectiveness = round(min(0.95, preferred[1] + 0.05 * (best["readiness"] == "ready")), 3)
            recommendation = {
                "status": "respond",
                "asset_ref": best["asset_ref"],
                "asset_type": best["asset_type"],
                "window_s": [best["first_window_s"], best["last_window_s"]],
                "expected_effectiveness": effectiveness,
                "rationale": [
                    f"track class {track['predicted_class']} (confidence {track['classification_confidence']:.2f})",
                    f"risk {track['risk']['score']}/100 ({track['risk']['level']})",
                    f"asset {best['asset_ref']} covers the predicted path from "
                    f"{best['first_window_s']:.0f}s to {best['last_window_s']:.0f}s",
                    "preferred counter class: " + preferred[0],
                ],
            }
        else:
            recommendation = {
                "status": "no_coverage",
                "asset_ref": None,
                "asset_type": None,
                "window_s": None,
                "expected_effectiveness": 0.0,
                "rationale": [
                    f"track class {track['predicted_class']} (confidence {track['classification_confidence']:.2f})",
                    f"risk {track['risk']['score']}/100 ({track['risk']['level']})",
                    "no ready asset covers the predicted path — re-task or accept the risk",
                ],
            }

        options.append({
            "track_id": track["track_id"],
            "track_ref": track["track_ref"],
            "priority": track["priority"],
            "risk": track["risk"],
            "predicted_class": track["predicted_class"],
            "recommendation": recommendation,
            "evidence_observation_ids": track["metrics"].get("evidence_observation_ids", []),
            "human_authorisation_required": True,
        })

    return {
        "exercise_id": exercise.id,
        "method": "response_v1",
        "option_count": len(options),
        "options": options,
        "boundary": "Advisory only. No assignment, firing, guidance or automated action is performed.",
    }
