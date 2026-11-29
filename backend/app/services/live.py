"""Live operations mode over the same analysis engine (PS-1 §7).

A live exercise is a normal exercise with ``status='live'``. An operator advances it
by POSTing a batch of source rows; each batch goes through the same per-vector adapter
and validation path as a file import, then becomes stored observations. Replay,
classification, analysis, coverage, responses and TTP mapping therefore work on live
data exactly as they do on a recorded file.

This is a *synthetic, push-driven* live mode. There is no socket, no external radar or
ADS-B integration and no background thread: the clock is the caller's batch timestamp.
That boundary is stated in every response so it cannot be mistaken for a real feed.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import Exercise, Observation, Track
from .adapters import adapt_rows
from .exercises import ExerciseFileError, normalise_rows

LIVE_STATUS = "live"


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def create_live_exercise(db: Session, *, organization_id: str, user,
                         name: str, code: str, adapter: str = "generic",
                         stale_after_s: int = 30, classification: str = "INTERNAL") -> dict:
    """Create an empty live exercise that accepts observation batches."""
    from datetime import datetime
    exercise = Exercise(
        organization_id=organization_id,
        code=code.strip()[:40],
        name=name.strip()[:200] or "Live exercise",
        description="Live operations mode: observation batches appended over time (synthetic).",
        classification=classification if classification in ("INTERNAL", "RESTRICTED", "PROTECTED") else "INTERNAL",
        status=LIVE_STATUS,
        exercise_at=datetime.now(timezone.utc),
        source_file="live://synthetic-feed",
        is_synthetic=True,
        stale_after_s=max(1, int(stale_after_s)),
        created_by=user.email,
        provenance={
            "label": "SYNTHETIC LIVE FEED",
            "adapter": adapter,
            "mode": "live",
            "clock": "caller-supplied batch timestamps",
            "boundary": "No external sensor or network feed is connected.",
        },
    )
    db.add(exercise)
    db.commit()
    db.refresh(exercise)
    return {
        "exercise_id": exercise.id,
        "status": exercise.status,
        "adapter": adapter,
        "mode": "live",
        "boundary": "Synthetic live mode. No external feed; batches are supplied by the caller.",
    }


def live_status(db: Session, exercise: Exercise) -> dict:
    """Current state of a live exercise: clock, counts and the boundary statement."""
    obs = db.query(
        func.count(Observation.id),
        func.min(Observation.observed_at),
        func.max(Observation.observed_at),
    ).filter(Observation.exercise_id == exercise.id).one()
    tracks = db.query(func.count(Track.id)).filter(Track.exercise_id == exercise.id).scalar() or 0
    return {
        "exercise_id": exercise.id,
        "status": exercise.status,
        "mode": "live" if exercise.status == LIVE_STATUS else "recorded",
        "observation_count": obs[0] or 0,
        "track_count": tracks,
        "feed_start": obs[1].isoformat() if obs[1] else None,
        "feed_clock": obs[2].isoformat() if obs[2] else None,
        "adapter": (exercise.provenance or {}).get("adapter", "generic"),
        "boundary": "Synthetic live mode. Batches are caller-supplied; no external sensor is connected.",
    }


def append_batch(db: Session, exercise: Exercise, *, rows: list[dict],
                 adapter: str | None = None) -> dict:
    """Append one batch of source rows to a live exercise.

    Rows are adapted, validated and stored with the same rules as a file import. Bad
    rows are reported with their source line and never partially applied. New track refs
    create new tracks; existing refs accumulate observations.
    """
    if exercise.status != LIVE_STATUS:
        raise ExerciseFileError("Exercise is not in live mode")
    source_adapter = adapter or (exercise.provenance or {}).get("adapter", "generic")
    if source_adapter != "generic":
        rows, adapter_errors = adapt_rows(source_adapter, rows)
    else:
        adapter_errors = []
    accepted, errors = normalise_rows(rows)
    all_errors = sorted(adapter_errors + errors, key=lambda e: e["line"])
    if not accepted:
        first = all_errors[0]["reason"] if all_errors else "unknown"
        raise ExerciseFileError(f"No usable rows in live batch. First problem: {first}")

    tracks = {
        t.track_ref: t for t in db.query(Track).filter(Track.exercise_id == exercise.id).all()
    }
    for row in accepted:
        ref = row["track_ref"]
        track = tracks.get(ref)
        if track is None:
            track = Track(
                exercise_id=exercise.id,
                organization_id=exercise.organization_id,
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
            organization_id=exercise.organization_id,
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

    # Advance the nominal clock so replay and gap disclosure stay meaningful.
    latest = max(r["observed_at"] for r in accepted)
    if exercise.exercise_at is None or latest < _utc(exercise.exercise_at):
        exercise.exercise_at = latest
    db.commit()

    return {
        "exercise_id": exercise.id,
        "batch_rows_supplied": len(rows),
        "rows_accepted": len(accepted),
        "rows_rejected": len(all_errors),
        "errors": all_errors[:100],
        "track_count": len(tracks),
        "feed_clock": latest.isoformat(),
        "status": exercise.status,
    }
