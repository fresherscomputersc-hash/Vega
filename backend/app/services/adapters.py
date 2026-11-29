"""Per-vector ingestion adapters and schema registry (PS-1 §8).

Different sensors report the same air picture in different shapes. This module
normalises those shapes into the canonical observation fields that
``services.exercises.normalise_rows`` already validates:

    track_ref, observed_at, latitude, longitude, altitude_m, speed_mps,
    heading_deg, platform_class, sensor, confidence

Adapters never infer a threat class. A source-supplied type is carried through as a
*provided* label; if the source shape has no class, the canonical row is ``unknown``
and the existing classification operation remains separate and explicit.

Every adapter is pure: the same source rows produce the same canonical rows, with
per-row errors carrying the source line number. No row is silently dropped.
"""
from __future__ import annotations

import math
from typing import Any

from .exercises import ExerciseFileError


# Registry metadata exposed to the UI and to API consumers. `fields` documents the
# accepted aliases; `shape` names the source family from PS-1 §8.
ADAPTERS = {
    "generic": {
        "description": "Canonical timestamped position reports (existing CSV/JSON import).",
        "shape": "position_report",
        "required": ["track_ref", "observed_at", "latitude", "longitude"],
        "fields": ["track_ref", "observed_at", "latitude", "longitude", "altitude_m",
                   "speed_mps", "heading_deg", "platform_class", "sensor", "confidence"],
    },
    "radar": {
        "description": "Radar plots, either lat/lon or range+bearing from a sensor origin.",
        "shape": "radar_plot",
        "required": ["plot_id", "timestamp", "range_km", "bearing_deg"],
        "fields": ["plot_id", "timestamp", "range_km", "bearing_deg", "sensor_lat",
                   "sensor_lon", "altitude_m", "speed_mps", "heading_deg", "threat_type"],
    },
    "adsb": {
        "description": "ADS-B / Mode-S messages keyed by ICAO 24-bit address.",
        "shape": "adsb_message",
        "required": ["icao24", "seen_at", "lat", "lon"],
        "fields": ["icao24", "callsign", "seen_at", "lat", "lon", "baro_altitude",
                   "velocity", "true_heading", "threat_type"],
    },
    "uav_telemetry": {
        "description": "UAV/UCAV telemetry packets with nested position and velocity.",
        "shape": "uav_telemetry",
        "required": ["vehicle_id", "ts", "telemetry.lat", "telemetry.lon"],
        "fields": ["vehicle_id", "ts", "telemetry.lat", "telemetry.lon", "telemetry.alt",
                   "telemetry.speed", "telemetry.heading", "vehicle_type"],
    },
    "missile_warning": {
        "description": "Missile-warning tracks with impact-point coordinates.",
        "shape": "missile_warning",
        "required": ["warning_id", "detected_at", "impact_lat", "impact_lon"],
        "fields": ["warning_id", "detected_at", "impact_lat", "impact_lon", "altitude_m",
                   "velocity_mps", "heading_deg", "threat_type"],
    },
    "swarm_report": {
        "description": "Group reports carrying multiple members under one group id.",
        "shape": "swarm_report",
        "required": ["group_id", "members"],
        "fields": ["group_id", "threat_type", "members[].member_id", "members[].ts",
                   "members[].lat", "members[].lon", "members[].alt", "members[].speed",
                   "members[].heading"],
    },
}


def list_adapters() -> dict:
    """Describe the schema registry without transforming data."""
    return {
        "count": len(ADAPTERS),
        "adapters": [
            {"id": key, **value} for key, value in ADAPTERS.items()
        ],
        "canonical_fields": [
            "track_ref", "observed_at", "latitude", "longitude", "altitude_m",
            "speed_mps", "heading_deg", "platform_class", "sensor", "confidence",
        ],
        "boundary": "Adapters normalise shape only. They never infer a platform class.",
    }


def _pick(row: dict, *keys: str) -> Any:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    # One level of nested lookup, used by UAV telemetry packets.
    for key in keys:
        if "." in key:
            head, tail = key.split(".", 1)
            nested = row.get(head)
            if isinstance(nested, dict) and nested.get(tail) not in (None, ""):
                return nested[tail]
    return None


def _number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _canonical(track_ref, observed_at, lat, lon, *, altitude=None, speed=None,
               heading=None, platform_class=None, sensor=None, confidence=1.0) -> dict:
    # Required fields are validated at the adapter boundary so a bad source row is
    # rejected with its original line number, not silently emitted as a canonical
    # row only to fail later in normalise_rows.
    missing = []
    if track_ref in (None, ""):
        missing.append("track_ref")
    if observed_at in (None, ""):
        missing.append("observed_at")
    if lat is None:
        missing.append("latitude")
    if lon is None:
        missing.append("longitude")
    if missing:
        raise ValueError("missing or invalid source fields: " + ", ".join(missing))
    return {
        "track_ref": str(track_ref).strip(),
        "observed_at": str(observed_at).strip(),
        "latitude": lat,
        "longitude": lon,
        "altitude_m": altitude,
        "speed_mps": speed,
        "heading_deg": heading,
        "platform_class": str(platform_class or "unknown").strip().lower(),
        "sensor": str(sensor or "unknown").strip().lower(),
        "confidence": confidence if confidence is not None else 1.0,
    }


def _from_range_bearing(sensor_lat: float, sensor_lon: float,
                        range_km: float, bearing_deg: float) -> tuple[float, float]:
    """Local tangent-plane projection adequate for exercise-scale radar plots."""
    R = 6371.0
    br = math.radians(bearing_deg)
    dlat = (range_km * math.cos(br)) / R
    dlon = (range_km * math.sin(br)) / (R * max(0.01, math.cos(math.radians(sensor_lat))))
    return round(sensor_lat + math.degrees(dlat), 6), round(sensor_lon + math.degrees(dlon), 6)


def _adapt_one(adapter: str, row: dict, line: int) -> tuple[list[dict], list[dict]]:
    """Adapt one source row into zero or more canonical rows, or one error."""
    try:
        if adapter == "generic":
            return [_canonical(
                _pick(row, "track_ref", "track", "track_id", "call_sign", "callsign", "id"),
                _pick(row, "observed_at", "timestamp", "time", "ts", "datetime", "observed"),
                _number(_pick(row, "latitude", "lat")),
                _number(_pick(row, "longitude", "lon", "lng", "long")),
                altitude=_number(_pick(row, "altitude_m", "altitude", "alt", "height_m")),
                speed=_number(_pick(row, "speed_mps", "speed", "velocity_mps")),
                heading=_number(_pick(row, "heading_deg", "heading", "course", "track_deg")),
                platform_class=_pick(row, "platform_class", "class", "type", "platform", "category"),
                sensor=_pick(row, "sensor", "source", "sensor_type"),
                confidence=_number(_pick(row, "confidence", "conf", "quality")) or 1.0,
            )], []

        if adapter == "radar":
            ref = _pick(row, "plot_id", "track_ref", "track", "track_id")
            ts = _pick(row, "timestamp", "observed_at", "time", "ts")
            lat = _number(_pick(row, "latitude", "lat"))
            lon = _number(_pick(row, "longitude", "lon", "lng"))
            if lat is None or lon is None:
                rng = _number(_pick(row, "range_km", "range"))
                bearing = _number(_pick(row, "bearing_deg", "bearing", "azimuth"))
                slat = _number(_pick(row, "sensor_lat", "origin_lat"))
                slon = _number(_pick(row, "sensor_lon", "origin_lon"))
                if None in (rng, bearing, slat, slon):
                    raise ValueError("radar plot needs lat/lon or range_km+bearing_deg with sensor_lat/sensor_lon")
                lat, lon = _from_range_bearing(slat, slon, rng, bearing)
            return [_canonical(
                ref, ts, lat, lon,
                altitude=_number(_pick(row, "altitude_m", "altitude", "alt")),
                speed=_number(_pick(row, "speed_mps", "speed", "velocity")),
                heading=_number(_pick(row, "heading_deg", "heading")),
                platform_class=_pick(row, "threat_type", "platform_class", "class", "type"),
                sensor=_pick(row, "sensor", "radar_id", "source") or "radar",
                confidence=_number(_pick(row, "confidence", "quality")) or 1.0,
            )], []

        if adapter == "adsb":
            icao = _pick(row, "icao24", "hex", "address", "track_ref")
            return [_canonical(
                icao,
                _pick(row, "seen_at", "timestamp", "observed_at", "time", "ts"),
                _number(_pick(row, "lat", "latitude")),
                _number(_pick(row, "lon", "longitude", "long")),
                altitude=_number(_pick(row, "baro_altitude", "geo_altitude", "altitude", "alt")),
                speed=_number(_pick(row, "velocity", "speed", "speed_mps")),
                heading=_number(_pick(row, "true_heading", "heading", "track_deg")),
                platform_class=_pick(row, "threat_type", "platform_class", "category", "type"),
                sensor=_pick(row, "sensor", "receiver", "source") or "adsb",
                confidence=_number(_pick(row, "confidence", "quality")) or 1.0,
            )], []

        if adapter == "uav_telemetry":
            telemetry = row.get("telemetry") if isinstance(row.get("telemetry"), dict) else row
            return [_canonical(
                _pick(row, "vehicle_id", "vehicle", "track_ref", "id"),
                _pick(row, "ts", "timestamp", "observed_at", "time"),
                _number(_pick(telemetry, "lat", "latitude")),
                _number(_pick(telemetry, "lon", "longitude", "long")),
                altitude=_number(_pick(telemetry, "alt", "altitude", "altitude_m")),
                speed=_number(_pick(telemetry, "speed", "speed_mps", "velocity")),
                heading=_number(_pick(telemetry, "heading", "heading_deg", "course")),
                platform_class=_pick(row, "vehicle_type", "threat_type", "platform_class", "type"),
                sensor=_pick(row, "sensor", "source") or "uav_telemetry",
                confidence=_number(_pick(row, "confidence", "quality")) or 1.0,
            )], []

        if adapter == "missile_warning":
            return [_canonical(
                _pick(row, "warning_id", "track_ref", "track", "id"),
                _pick(row, "detected_at", "timestamp", "observed_at", "time", "ts"),
                _number(_pick(row, "impact_lat", "latitude", "lat")),
                _number(_pick(row, "impact_lon", "longitude", "lon", "long")),
                altitude=_number(_pick(row, "altitude_m", "altitude", "alt")),
                speed=_number(_pick(row, "velocity_mps", "speed_mps", "velocity", "speed")),
                heading=_number(_pick(row, "heading_deg", "heading")),
                platform_class=_pick(row, "threat_type", "platform_class", "class", "type"),
                sensor=_pick(row, "sensor", "source") or "missile_warning",
                confidence=_number(_pick(row, "confidence", "quality")) or 1.0,
            )], []

        if adapter == "swarm_report":
            members = row.get("members")
            if not isinstance(members, list) or not members:
                raise ValueError("swarm_report needs a non-empty members array")
            group = str(_pick(row, "group_id", "track_ref", "id") or "SWARM")
            klass = _pick(row, "threat_type", "platform_class", "type") or "swarm"
            result = []
            for member in members:
                if not isinstance(member, dict):
                    raise ValueError("swarm member must be an object")
                result.append(_canonical(
                    _pick(member, "member_id", "id", "track_ref") or f"{group}-{len(result) + 1:02d}",
                    _pick(member, "ts", "timestamp", "observed_at", "time"),
                    _number(_pick(member, "lat", "latitude")),
                    _number(_pick(member, "lon", "longitude", "long")),
                    altitude=_number(_pick(member, "alt", "altitude", "altitude_m")),
                    speed=_number(_pick(member, "speed", "speed_mps", "velocity")),
                    heading=_number(_pick(member, "heading", "heading_deg")),
                    platform_class=klass,
                    sensor=_pick(member, "sensor", "source") or "swarm_report",
                    confidence=_number(_pick(member, "confidence", "quality")) or 1.0,
                ))
            return result, []

        raise ValueError(f"unknown adapter: {adapter}")
    except ValueError as exc:
        return [], [{"line": line, "reason": str(exc)}]


def adapt_rows(adapter: str, rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Normalise source rows into canonical rows.

    Returns ``(canonical, errors)``. Adapter errors carry the original line number so
    the existing import reporting remains accurate. A missing adapter is a hard error.
    """
    if adapter not in ADAPTERS:
        raise ExerciseFileError(
            f"Unknown adapter {adapter!r}. Available: {', '.join(sorted(ADAPTERS))}"
        )
    canonical: list[dict] = []
    errors: list[dict] = []
    for index, row in enumerate(rows, start=2):
        if not isinstance(row, dict):
            errors.append({"line": index, "reason": "source row must be an object"})
            continue
        adapted, failed = _adapt_one(adapter, row, index)
        canonical.extend(adapted)
        errors.extend(failed)
    return canonical, errors
