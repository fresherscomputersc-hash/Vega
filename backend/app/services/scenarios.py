"""Threat-manifestation scenario library (PS-1 §6.2, §7 training mode).

A scenario is a deterministic, synthetic pattern of tracks over time. It is not a
recording and it is not intelligence: every generated observation is flagged synthetic
and the scenario response names the archetype that produced it. Scenarios exist to show
*how a threat develops* — formation, axis, saturation, ingress profile — so an analyst
can rehearse recognition and compare against a recorded exercise.

Scenario archetypes (from PS-1 §1 / §6.2):
  single_axis        one inbound manned aircraft on a steady bearing
  multi_axis         coordinated approach from two or more bearings
  swarm_saturation   many slow contacts converging on one point
  terrain_following  low-level, low-speed cruise-missile profile
  steep_ballistic    high-altitude, high-speed descending missile
  deceptive          weaving track that changes bearing repeatedly

Generation is pure: (archetype, parameters) -> same observations every time.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Callable

from sqlalchemy.orm import Session

from ..models import Exercise, Observation, Track, User

SCENARIOS = (
    "single_axis", "multi_axis", "swarm_saturation",
    "terrain_following", "steep_ballistic", "deceptive",
)

DESCRIPTIONS = {
    "single_axis": "One fast contact inbound on a steady bearing — basic detection and tracking.",
    "multi_axis": "Several contacts approaching from different bearings at once — coordinated attack.",
    "swarm_saturation": "Many slow contacts converging on one point — mass and distributed tactics.",
    "terrain_following": "Low-level, low-speed ingress — cruise missile terrain-following profile.",
    "steep_ballistic": "Very fast, high, descending contact — ballistic missile trajectory.",
    "deceptive": "Weaving contact that changes bearing repeatedly — deceptive manoeuvre.",
}

# Archetype -> (speed m/s, altitude m, class label)
PROFILES = {
    "single_axis": (250, 9000, "fighter"),
    "multi_axis": (230, 8500, "fighter"),
    "swarm_saturation": (35, 150, "drone"),
    "terrain_following": (280, 80, "cruise_missile"),
    "steep_ballistic": (900, 24000, "ballistic_missile"),
    "deceptive": (220, 7000, "ucav"),
}


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _point(origin: tuple[float, float], bearing_deg: float, distance_m: float) -> tuple[float, float]:
    """Move from origin along a bearing by a distance, in local degrees."""
    lat0, lon0 = origin
    R = 6371000.0
    br = math.radians(bearing_deg)
    dlat = (distance_m * math.cos(br)) / R
    dlon = (distance_m * math.sin(br)) / (R * math.cos(math.radians(lat0)))
    return round(lat0 + math.degrees(dlat), 6), round(lon0 + math.degrees(dlon), 6)


def list_scenarios() -> dict:
    """Describe the archetype library without generating any data."""
    return {
        "count": len(SCENARIOS),
        "scenarios": [
            {
                "archetype": name,
                "description": DESCRIPTIONS[name],
                "speed_mps": PROFILES[name][0],
                "altitude_m": PROFILES[name][1],
                "default_class": PROFILES[name][2],
            }
            for name in SCENARIOS
        ],
    }


def generate_scenario(
    archetype: str,
    *,
    origin: tuple[float, float] = (20.0, 86.0),
    start: datetime | None = None,
    steps: int = 12,
    step_s: int = 30,
    seed: int = 0,
) -> dict:
    """Generate a deterministic synthetic scenario as normalised observation rows.

    `origin` is the notional defended point. Tracks start at a standoff distance and
    move inward, so proximity metrics are meaningful. No stores are written here.
    """
    if archetype not in SCENARIOS:
        raise ValueError(f"unknown scenario archetype: {archetype}")
    start = _utc(start) if start else datetime(2026, 3, 14, 9, 0, tzinfo=timezone.utc)
    speed, alt, klass = PROFILES[archetype]
    rows: list[dict] = []

    def emit(ref: str, bearing: float, i: int, distance: float, altitude: float,
             heading: float, speed_value: float):
        lat, lon = _point(origin, bearing, distance)
        rows.append({
            "track_ref": ref,
            "observed_at": (start + timedelta(seconds=step_s * i)).isoformat(),
            "latitude": lat, "longitude": lon,
            "altitude_m": round(altitude, 1),
            "speed_mps": round(speed_value, 1),
            "heading_deg": round((bearing + 180) % 360, 1),
            "sensor": "synthetic",
            "confidence": 1.0,
            "platform_class": klass,
        })

    if archetype == "single_axis":
        for i in range(steps):
            emit("SGL-01", 180, i, max(500, 60000 - speed * step_s * i), alt, 0, speed)
    elif archetype == "multi_axis":
        for idx, bearing in enumerate((90, 180, 270), start=1):
            for i in range(steps):
                emit(f"MUL-{idx:02d}", bearing, i, max(500, 70000 - speed * step_s * i),
                     alt, 0, speed)
    elif archetype == "swarm_saturation":
        count = 12
        for idx in range(count):
            bearing = (idx * 360 / count + seed) % 360
            for i in range(steps):
                emit(f"SW-{idx:02d}", bearing, i, max(200, 40000 - speed * step_s * i),
                     alt + (idx % 3) * 20, 0, speed)
    elif archetype == "terrain_following":
        for i in range(steps):
            emit("CM-01", 180, i, max(300, 80000 - speed * step_s * i),
                 40 + (i % 3) * 15, 0, speed)
    elif archetype == "steep_ballistic":
        for i in range(steps):
            # Descending altitude with accelerating descent rate.
            altitude = max(2000, alt - (i * 2200))
            emit("BM-01", 180, i, max(1000, 90000 - speed * step_s * i), altitude, 0, speed)
    elif archetype == "deceptive":
        for i in range(steps):
            bearing = 180 + (35 if i % 2 else -35)
            emit("DEC-01", bearing, i, max(1000, 50000 - speed * step_s * i), alt, 0, speed)

    return {
        "archetype": archetype,
        "description": DESCRIPTIONS[archetype],
        "origin": {"latitude": origin[0], "longitude": origin[1]},
        "start": start.isoformat(),
        "steps": steps,
        "step_s": step_s,
        "track_count": len({r["track_ref"] for r in rows}),
        "observation_count": len(rows),
        "is_synthetic": True,
        "rows": rows,
        "model": f"scenario_{archetype}_v1",
    }


def _rows_to_csv(rows: list[dict]) -> bytes:
    if not rows:
        return b"track_ref,observed_at,latitude,longitude\n"
    cols = list(rows[0].keys())
    lines = [",".join(cols)]
    for row in rows:
        lines.append(",".join(str(row.get(c, "")) for c in cols))
    return ("\n".join(lines) + "\n").encode("utf-8")


def materialise_scenario(
    db: Session,
    *,
    archetype: str,
    organization_id: str,
    user: User,
    name: str | None = None,
    origin: tuple[float, float] = (20.0, 86.0),
    steps: int = 12,
    step_s: int = 30,
    seed: int = 0,
) -> dict:
    """Generate a scenario and import it as a normal, synthetic exercise.

    It goes through the same ingest path as a file, so replay, classification, analysis,
    citation, review and audit all work on it unchanged. This is the training-mode bridge.
    """
    from .exercises import ingest_exercise

    scenario = generate_scenario(archetype, origin=origin, steps=steps, step_s=step_s, seed=seed)
    csv = _rows_to_csv(scenario["rows"])
    result = ingest_exercise(
        db, organization_id=organization_id,
        name=name or f"{archetype.replace('_', ' ').title()} scenario (synthetic)",
        description=f"Synthetic training scenario: {DESCRIPTIONS[archetype]}",
        filename=f"scenario_{archetype}.csv", raw=csv, user=user,
        classification="INTERNAL",
        code=f"SCN-{archetype[:6].upper()}",
        stale_after_s=max(step_s * 2, 30),
    )
    result.update({
        "archetype": archetype,
        "scenario_model": scenario["model"],
        "expected_tracks": scenario["track_count"],
    })
    return result
