"""Exercise ingestion and replay state reconstruction.

Design notes
------------
VEGA replays *recorded* observations. Nothing here predicts, classifies automatically,
or infers intent. A track's ``platform_class`` comes from the exercise file
(``label_source="provided"``) and is displayed as supplied information; the interface
must not present it as an automated determination.

Replay is a pure function of stored rows plus a chosen timestamp, so the same replay
instant always yields the same picture. That determinism is what the tests assert, and
it is what makes an after-action review reproducible.
"""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import Exercise, Observation, Track, User

# Accepted column aliases so a supplied file does not need to match our names exactly.
TRACK_ALIASES = ("track_ref", "track", "track_id", "call_sign", "callsign", "id")
TIME_ALIASES = ("observed_at", "timestamp", "time", "ts", "datetime", "observed")
LAT_ALIASES = ("latitude", "lat")
LON_ALIASES = ("longitude", "lon", "lng", "long")
ALT_ALIASES = ("altitude_m", "altitude", "alt", "alt_m", "height_m")
SPEED_ALIASES = ("speed_mps", "speed", "velocity_mps", "gs_mps")
HEADING_ALIASES = ("heading_deg", "heading", "course", "track_deg")
CLASS_ALIASES = ("platform_class", "class", "type", "platform", "category")
SENSOR_ALIASES = ("sensor", "source", "sensor_type")
CONF_ALIASES = ("confidence", "conf", "quality")

MAX_ROWS = 200_000
MAX_BYTES = 25 * 1024 * 1024


class ExerciseFileError(ValueError):
    """Raised when an uploaded exercise file cannot be used. Message is shown to the user."""


def _rows_from_upload(filename: str, raw: bytes) -> list[dict]:
    name = (filename or "").lower()
    if name.endswith(".csv"):
        text = raw.decode("utf-8-sig", errors="replace")
        return [dict(r) for r in csv.DictReader(io.StringIO(text))]
    if name.endswith(".json"):
        data = json.loads(raw.decode("utf-8", errors="replace"))
        if isinstance(data, dict):
            data = data.get("observations") or data.get("records") or data.get("data") or [data]
        if not isinstance(data, list):
            raise ExerciseFileError("JSON must be an array of observations or {observations: []}")
        return [r for r in data if isinstance(r, dict)]
    raise ExerciseFileError("Unsupported format. Supply a .csv or .json exercise file.")


def _pick(row: dict, aliases: tuple[str, ...]):
    for key in aliases:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return None


def _as_float(value, field: str) -> float:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        raise ExerciseFileError(f"{field} must be a number, got {value!r}")


def _as_time(value, field: str) -> datetime:
    """Parse an ISO-8601 timestamp. Naive values are treated as UTC so replay ordering is total."""
    text = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise ExerciseFileError(
            f"{field} must be ISO-8601 (e.g. 2026-03-01T09:15:00Z), got {value!r}"
        )
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _utc(value: datetime) -> datetime:
    """Coerce a datetime to an aware UTC datetime.

    SQLite returns naive datetimes while PostgreSQL returns aware ones. Every
    comparison and subtraction in this module goes through this helper so the
    replay result is identical on both backends.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def normalise_rows(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Validate and normalise every row.

    Returns ``(accepted, errors)``. Rows are never silently dropped: anything that
    cannot be parsed comes back in ``errors`` with its line number and reason, so a
    reviewer can see exactly which records were rejected and why.
    """
    accepted: list[dict] = []
    errors: list[dict] = []
    for index, row in enumerate(rows, start=2):  # row 1 is the header in CSV
        try:
            ref = _pick(row, TRACK_ALIASES)
            if ref is None:
                raise ExerciseFileError("track_ref is required")
            lat = _as_float(_pick(row, LAT_ALIASES), "latitude")
            lon = _as_float(_pick(row, LON_ALIASES), "longitude")
            if not -90 <= lat <= 90:
                raise ExerciseFileError(f"latitude out of range: {lat}")
            if not -180 <= lon <= 180:
                raise ExerciseFileError(f"longitude out of range: {lon}")
            observed = _as_time(_pick(row, TIME_ALIASES), "observed_at")

            alt = _pick(row, ALT_ALIASES)
            speed = _pick(row, SPEED_ALIASES)
            heading = _pick(row, HEADING_ALIASES)
            conf = _pick(row, CONF_ALIASES)
            accepted.append({
                "line": index,
                "track_ref": str(ref).strip(),
                "observed_at": observed,
                "latitude": lat,
                "longitude": lon,
                "altitude_m": _as_float(alt, "altitude_m") if alt is not None else None,
                "speed_mps": _as_float(speed, "speed_mps") if speed is not None else None,
                "heading_deg": _as_float(heading, "heading_deg") if heading is not None else None,
                "platform_class": (str(_pick(row, CLASS_ALIASES) or "").strip().lower() or "unknown"),
                "sensor": (str(_pick(row, SENSOR_ALIASES) or "unknown").strip().lower()),
                "confidence": _as_float(conf, "confidence") if conf is not None else 1.0,
            })
        except ExerciseFileError as exc:
            errors.append({"line": index, "reason": str(exc)})
    return accepted, errors


def ingest_exercise(
    db: Session,
    *,
    organization_id: str,
    name: str,
    description: str,
    filename: str,
    raw: bytes,
    user: User,
    classification: str = "INTERNAL",
    code: str = "",
    stale_after_s: int = 30,
    adapter: str = "generic",
) -> dict:
    """Create an exercise from an uploaded file.

    Raises ``ExerciseFileError`` when the file is unusable as a whole. Individual bad
    rows are reported in the result instead of aborting the import.
    """
    if len(raw) > MAX_BYTES:
        raise ExerciseFileError("File exceeds the 25MB exercise-file limit")
    try:
        rows = _rows_from_upload(filename, raw)
    except json.JSONDecodeError as exc:
        raise ExerciseFileError(f"Malformed JSON: {exc}")
    if not rows:
        raise ExerciseFileError("No observation rows found in the file")
    if len(rows) > MAX_ROWS:
        raise ExerciseFileError(f"File has {len(rows)} rows; the limit is {MAX_ROWS}")

    # §8 — per-vector adapters turn a source-specific shape into the canonical
    # observation model. Adapter errors are merged with validation errors so every
    # rejected source row is reported once. The generic adapter is a shape-preserving
    # identity, so existing CSV/JSON imports are unchanged.
    if adapter != "generic":
        from .adapters import adapt_rows
        rows, adapter_errors = adapt_rows(adapter, rows)
        if not rows:
            first = adapter_errors[0]["reason"] if adapter_errors else "unknown"
            raise ExerciseFileError(f"No usable rows after {adapter} adaptation. First problem: {first}")
    else:
        adapter_errors = []

    source_rows = len(rows)
    accepted, errors = normalise_rows(rows)
    errors = sorted(adapter_errors + errors, key=lambda e: e["line"])
    if not accepted:
        raise ExerciseFileError(
            "No usable rows. First problem: " + (errors[0]["reason"] if errors else "unknown")
        )

    if classification not in ("INTERNAL", "RESTRICTED", "PROTECTED"):
        classification = "INTERNAL"

    times = [r["observed_at"] for r in accepted]
    exercise = Exercise(
        organization_id=organization_id,
        code=code.strip()[:40],
        name=name.strip()[:200] or (filename or "Untitled exercise"),
        description=description.strip(),
        classification=classification,
        status="ready",
        exercise_at=min(times),
        source_file=filename or "",
        is_synthetic=True,
        stale_after_s=max(1, int(stale_after_s)),
        created_by=user.email,
        provenance={
            "source_file": filename or "",
            "adapter": adapter,
            "rows_supplied": source_rows,
            "rows_accepted": len(accepted),
            "rows_rejected": len(errors),
            "window_start": min(times).isoformat(),
            "window_end": max(times).isoformat(),
            "imported_at": datetime.now(timezone.utc).isoformat(),
            "label": "SYNTHETIC EXERCISE DATA",
        },
    )
    db.add(exercise)
    db.flush()

    tracks: dict[str, Track] = {}
    for row in accepted:
        ref = row["track_ref"]
        track = tracks.get(ref)
        if track is None:
            track = Track(
                exercise_id=exercise.id,
                organization_id=organization_id,
                track_ref=ref[:80],
                label=ref[:80],
                platform_class=row["platform_class"],
                label_source="provided" if row["platform_class"] != "unknown" else "unknown",
            )
            db.add(track)
            db.flush()
            tracks[ref] = track
        db.add(Observation(
            exercise_id=exercise.id,
            track_id=track.id,
            organization_id=organization_id,
            observed_at=row["observed_at"],
            latitude=row["latitude"],
            longitude=row["longitude"],
            altitude_m=row["altitude_m"],
            speed_mps=row["speed_mps"],
            heading_deg=row["heading_deg"],
            sensor=row["sensor"][:32],
            confidence=row["confidence"],
            is_synthetic=True,
            raw={k: v for k, v in row.items() if k not in ("observed_at", "line")},
        ))

    db.commit()
    return {
        "exercise_id": exercise.id,
        "adapter": adapter,
        "rows_supplied": source_rows,
        "rows_accepted": len(accepted),
        "rows_rejected": len(errors),
        "tracks": len(tracks),
        "errors": errors[:100],
        "error_count": len(errors),
        "window_start": min(times).isoformat(),
        "window_end": max(times).isoformat(),
    }


def exercise_bounds(db: Session, exercise_id: str) -> dict:
    """Start/end of the recorded window, plus observation count."""
    row = db.query(
        func.min(Observation.observed_at),
        func.max(Observation.observed_at),
        func.count(Observation.id),
    ).filter(Observation.exercise_id == exercise_id).one()
    start, end, count = row
    return {
        "start": _utc(start).isoformat() if start else None,
        "end": _utc(end).isoformat() if end else None,
        "observation_count": int(count or 0),
    }


def _median(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def _cadence_seconds(db: Session, exercise_id: str) -> float:
    """Typical reporting interval across the whole exercise, in seconds.

    A gap is only a gap relative to the exercise's normal cadence. Without this, a
    track that reports every 30s would show every interval as a "gap", which would
    present healthy reporting as missing data.
    """
    rows = (
        db.query(Observation.track_id, Observation.observed_at)
        .filter(Observation.exercise_id == exercise_id)
        .order_by(Observation.track_id, Observation.observed_at.asc())
        .all()
    )
    deltas: list[float] = []
    prev_track = None
    prev_time = None
    for track_id, observed_at in rows:
        current = _utc(observed_at)
        if track_id == prev_track and prev_time is not None:
            delta = (current - prev_time).total_seconds()
            if delta > 0:
                deltas.append(delta)
        prev_track, prev_time = track_id, current
    return _median(deltas)


def _is_gap(delta: float, cadence: float) -> bool:
    """An interval is irregular when it clearly exceeds the exercise's cadence."""
    if cadence <= 0:
        return False
    return delta > cadence * 1.5


def _staleness_seconds(observed_at: datetime, at: datetime) -> float:
    return (_utc(at) - _utc(observed_at)).total_seconds()


def replay_state(
    db: Session,
    exercise: Exercise,
    at: datetime | None = None,
    *,
    window_s: int = 30,
) -> dict:
    """Reconstruct the exercise picture at instant ``at``.

    Each track is represented by its most recent observation at or before ``at``.
    A track whose latest observation is older than ``exercise.stale_after_s`` is
    flagged ``stale`` — this is how missing or late data becomes visible rather than
    being silently interpolated.

    Tracks with no observation yet at ``at`` are returned as ``not_yet_seen`` so the
    timeline shows what had not appeared, instead of hiding it.
    """
    bounds = exercise_bounds(db, exercise.id)
    if not bounds["start"]:
        return {"at": None, "tracks": [], "bounds": bounds, "counts": {}}

    start = datetime.fromisoformat(bounds["start"])
    end = datetime.fromisoformat(bounds["end"])
    at = _utc(at) if at is not None else end
    at = max(start, min(at, end))  # clamp: replay never runs past the recording

    tracks = db.query(Track).filter(Track.exercise_id == exercise.id).order_by(Track.track_ref).all()

    # Latest observation at or before `at`, per track. One query, then reduce in Python.
    since = at - timedelta(seconds=max(window_s, 1))
    rows = (
        db.query(Observation)
        .filter(
            Observation.exercise_id == exercise.id,
            Observation.observed_at <= at,
            Observation.observed_at >= since,
        )
        .order_by(Observation.track_id, Observation.observed_at.desc())
        .all()
    )
    latest: dict[str, Observation] = {}
    for obs in rows:
        latest.setdefault(obs.track_id, obs)

    # Fall back to the all-time latest position so a slow-updating track still shows.
    missing = [t.id for t in tracks if t.id not in latest]
    if missing:
        older = (
            db.query(Observation)
            .filter(
                Observation.exercise_id == exercise.id,
                Observation.track_id.in_(missing),
                Observation.observed_at <= at,
            )
            .order_by(Observation.track_id, Observation.observed_at.desc())
            .all()
        )
        for obs in older:
            latest.setdefault(obs.track_id, obs)

    out = []
    counts = {"visible": 0, "stale": 0, "not_yet_seen": 0}
    for track in tracks:
        obs = latest.get(track.id)
        if obs is None:
            counts["not_yet_seen"] += 1
            out.append({
                "track_id": track.id, "track_ref": track.track_ref, "label": track.label,
                "platform_class": track.platform_class, "label_source": track.label_source,
                "state": "not_yet_seen", "latitude": None, "longitude": None,
                "observed_at": None, "age_s": None,
            })
            continue
        age = _staleness_seconds(obs.observed_at, at)
        stale = age > exercise.stale_after_s
        counts["stale" if stale else "visible"] += 1
        out.append({
            "track_id": track.id,
            "track_ref": track.track_ref,
            "label": track.label,
            "platform_class": track.platform_class,
            "label_source": track.label_source,
            "state": "stale" if stale else "visible",
            "observation_id": obs.id,
            "latitude": obs.latitude,
            "longitude": obs.longitude,
            "altitude_m": obs.altitude_m,
            "speed_mps": obs.speed_mps,
            "heading_deg": obs.heading_deg,
            "sensor": obs.sensor,
            "confidence": obs.confidence,
            "observed_at": _utc(obs.observed_at).isoformat(),
            "age_s": round(age, 1),
        })

    return {
        "exercise": {"id": exercise.id, "code": exercise.code, "name": exercise.name,
                     "stale_after_s": exercise.stale_after_s},
        "at": at.isoformat(),
        "bounds": bounds,
        "tracks": out,
        "counts": counts,
    }


def track_timeline(db: Session, exercise_id: str, track_id: str) -> dict:
    """Full recorded observation history for one track (used by the detail panel)."""
    track = db.query(Track).filter(Track.id == track_id, Track.exercise_id == exercise_id).first()
    if not track:
        return {}
    rows = (
        db.query(Observation)
        .filter(Observation.exercise_id == exercise_id, Observation.track_id == track_id)
        .order_by(Observation.observed_at.asc())
        .all()
    )
    gaps = []
    cadence = _cadence_seconds(db, exercise_id)
    for prev, cur in zip(rows, rows[1:]):
        delta = (_utc(cur.observed_at) - _utc(prev.observed_at)).total_seconds()
        if _is_gap(delta, cadence):
            gaps.append({"from": _utc(prev.observed_at).isoformat(), "to": _utc(cur.observed_at).isoformat(),
                         "gap_s": round(delta, 1)})
    return {
        "track": {"id": track.id, "track_ref": track.track_ref, "label": track.label,
                  "platform_class": track.platform_class, "label_source": track.label_source},
        "observations": [{
            "id": o.id, "observed_at": _utc(o.observed_at).isoformat(),
            "latitude": o.latitude, "longitude": o.longitude,
            "altitude_m": o.altitude_m, "speed_mps": o.speed_mps,
            "heading_deg": o.heading_deg, "sensor": o.sensor, "confidence": o.confidence,
        } for o in rows],
        "gaps": gaps,
        "typical_interval_s": round(cadence, 1),
        "observation_count": len(rows),
    }


def exercise_summary(db: Session, exercise: Exercise) -> dict:
    """Exercise-level statistics. All figures are counts over the recorded rows."""
    bounds = exercise_bounds(db, exercise.id)
    tracks = db.query(Track).filter(Track.exercise_id == exercise.id).all()
    labelled = sum(1 for t in tracks if t.label_source == "provided")
    per_track = []
    cadence = _cadence_seconds(db, exercise.id)
    for t in tracks:
        times = [
            r[0] for r in db.query(Observation.observed_at)
            .filter(Observation.exercise_id == exercise.id, Observation.track_id == t.id)
            .order_by(Observation.observed_at.asc()).all()
        ]
        if times:
            times = [_utc(x) for x in times]
            span = (times[-1] - times[0]).total_seconds()
            deltas = [(b - a).total_seconds() for a, b in zip(times, times[1:])]
            irregular = [d for d in deltas if _is_gap(d, cadence)]
            per_track.append({
                "track_ref": t.track_ref,
                "observations": len(times),
                "first_seen": times[0].isoformat(),
                "last_seen": times[-1].isoformat(),
                "span_s": round(span, 1),
                "max_gap_s": round(max(irregular), 1) if irregular else 0.0,
            })
    gaps = [p["max_gap_s"] for p in per_track if p["max_gap_s"]]
    return {
        "exercise": {"id": exercise.id, "code": exercise.code, "name": exercise.name,
                     "status": exercise.status, "stale_after_s": exercise.stale_after_s,
                     "created_by": exercise.created_by, "source_file": exercise.source_file,
                     "provenance": exercise.provenance},
        "bounds": bounds,
        "track_count": len(tracks),
        "labelled_track_count": labelled,
        "unlabelled_track_count": len(tracks) - labelled,
        "tracks": per_track,
        "longest_gap_s": round(max(gaps), 1) if gaps else 0.0,
        "mean_gap_s": round(sum(gaps) / len(gaps), 1) if gaps else 0.0,
    }


def exercise_timeline(db: Session, exercise: Exercise) -> dict:
    """Per-track observation times as offsets from the start of the recorded window.

    The replay screen draws a coverage strip from this: a row of ticks per track, so a
    gap in reporting is visible as an empty stretch rather than something the viewer
    has to infer from a counter.
    """
    bounds = exercise_bounds(db, exercise.id)
    if not bounds["start"]:
        return {"start": None, "end": None, "duration_s": 0.0, "tracks": []}
    start = datetime.fromisoformat(bounds["start"])
    end = datetime.fromisoformat(bounds["end"])
    duration = (end - start).total_seconds()

    tracks = db.query(Track).filter(Track.exercise_id == exercise.id).order_by(Track.track_ref).all()
    rows = (
        db.query(Observation.track_id, Observation.observed_at)
        .filter(Observation.exercise_id == exercise.id)
        .order_by(Observation.observed_at.asc())
        .all()
    )
    by_track: dict[str, list[float]] = {}
    for track_id, observed_at in rows:
        offset = (_utc(observed_at) - start).total_seconds()
        by_track.setdefault(track_id, []).append(round(offset, 1))

    out = []
    cadence = _cadence_seconds(db, exercise.id)
    for track in tracks:
        offsets = by_track.get(track.id, [])
        gaps = [
            {"from_s": a, "to_s": b, "gap_s": round(b - a, 1)}
            for a, b in zip(offsets, offsets[1:])
            if _is_gap(b - a, cadence)
        ]
        out.append({
            "track_id": track.id,
            "track_ref": track.track_ref,
            "label": track.label,
            "platform_class": track.platform_class,
            "label_source": track.label_source,
            "observation_count": len(offsets),
            "offsets_s": offsets,
            "max_gap_s": round(max((g["gap_s"] for g in gaps), default=0.0), 1),
        })
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "duration_s": round(duration, 1),
        "stale_after_s": exercise.stale_after_s,
        "typical_interval_s": round(cadence, 1),
        "tracks": out,
    }


def citation_rows(db: Session, organization_id: str, refs: list[dict]) -> dict:
    """Resolve a finding's citations to the stored rows they name.

    This is what makes a report defensible: a citation is not a string a reviewer typed,
    it is a pointer to a row that still exists in this tenant's data. Anything that does
    not resolve comes back in ``unresolved`` so the report can say so plainly instead of
    quietly dropping it.
    """
    resolved: list[dict] = []
    unresolved: list[dict] = []
    for ref in refs or []:
        if not isinstance(ref, dict):
            unresolved.append({"ref": ref, "reason": "citation is not an object"})
            continue
        kind = str(ref.get("kind") or "").strip()
        rid = str(ref.get("id") or "").strip()
        if not rid:
            unresolved.append({"ref": ref, "reason": "citation has no id"})
            continue
        if kind == "observation":
            row = db.query(Observation).filter(
                Observation.id == rid,
                Observation.organization_id == organization_id,
            ).first()
            if row:
                track = db.query(Track).filter(Track.id == row.track_id).first()
                resolved.append({
                    "kind": "observation", "id": row.id,
                    "exercise_id": row.exercise_id,
                    "track_id": row.track_id,
                    "track_ref": track.track_ref if track else "",
                    "observed_at": _utc(row.observed_at).isoformat(),
                    "latitude": row.latitude, "longitude": row.longitude,
                    "altitude_m": row.altitude_m, "speed_mps": row.speed_mps,
                    "heading_deg": row.heading_deg, "sensor": row.sensor,
                })
                continue
        elif kind == "track":
            row = db.query(Track).filter(
                Track.id == rid,
                Track.organization_id == organization_id,
            ).first()
            if row:
                count = db.query(func.count(Observation.id)).filter(
                    Observation.track_id == row.id).scalar() or 0
                resolved.append({
                    "kind": "track", "id": row.id, "exercise_id": row.exercise_id,
                    "track_ref": row.track_ref, "label": row.label,
                    "platform_class": row.platform_class, "label_source": row.label_source,
                    "observation_count": int(count),
                })
                continue
        elif kind == "exercise":
            row = db.query(Exercise).filter(
                Exercise.id == rid,
                Exercise.organization_id == organization_id,
            ).first()
            if row:
                resolved.append({
                    "kind": "exercise", "id": row.id, "code": row.code,
                    "name": row.name, "source_file": row.source_file,
                })
                continue
        unresolved.append({"ref": {"kind": kind, "id": rid}, "reason": "no such row in this organization"})
    return {"resolved": resolved, "unresolved": unresolved}
