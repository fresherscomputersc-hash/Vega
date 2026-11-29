"""Airspace exercise endpoints: import, replay, classification, per-track history and summary.

Import and replay remain descriptive. Classification (§6.1) is a separate, explicit,
audited operation: supplied labels are never inferred at import time. Trajectory
prediction, intent assessment and engagement recommendation are not yet implemented.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, get_current_user, require_role
from ..models import Classification, Exercise, Track, User
from ..policy import scope_query
from ..services.analysis import analyse_exercise
from ..services.classification import classify_exercise, classify_track, _cadence
from ..services.scenarios import generate_scenario, list_scenarios, materialise_scenario
from ..services.exercises import (
    ExerciseFileError,
    exercise_summary,
    exercise_timeline,
    ingest_exercise,
    replay_state,
    track_timeline,
)

router = APIRouter(prefix="/api/v1/exercises", tags=["exercises"])

WRITE_ROLES = ("platform_admin", "org_admin", "analyst")


def _scoped(db: Session, current: User):
    return scope_query(db.query(Exercise), Exercise, current)


def _get(db: Session, current: User, exercise_id: str) -> Exercise:
    exercise = _scoped(db, current).filter(Exercise.id == exercise_id).first()
    if not exercise:
        # 404 rather than 403: do not disclose the existence of records above clearance.
        raise HTTPException(404, "Exercise not found")
    return exercise


def _parse_at(at: str | None) -> datetime | None:
    if not at:
        return None
    try:
        return datetime.fromisoformat(at.strip().replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(400, "at must be an ISO-8601 timestamp")


@router.get("")
def list_exercises(current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = _scoped(db, current).order_by(Exercise.created_at.desc()).all()
    return [{
        "id": e.id, "code": e.code, "name": e.name, "description": e.description,
        "status": e.status, "classification": e.classification,
        "exercise_at": e.exercise_at.isoformat() if e.exercise_at else None,
        "source_file": e.source_file, "is_synthetic": e.is_synthetic,
        "stale_after_s": e.stale_after_s, "created_by": e.created_by,
        "created_at": e.created_at.isoformat() if e.created_at else None,
        "track_count": db.query(Track).filter(Track.exercise_id == e.id).count(),
    } for e in rows]


@router.post("")
async def create_exercise(
    file: UploadFile = File(...),
    name: str = Form(""),
    description: str = Form(""),
    code: str = Form(""),
    classification: str = Form("INTERNAL"),
    stale_after_s: int = Form(30),
    adapter: str = Form("generic"),
    current: User = Depends(require_role(*WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    raw = await file.read()
    try:
        result = ingest_exercise(
            db,
            organization_id=current.organization_id,
            name=name or (file.filename or "Untitled exercise"),
            description=description,
            filename=file.filename or "upload",
            raw=raw,
            user=current,
            classification=classification,
            code=code,
            stale_after_s=stale_after_s,
            adapter=adapter,
        )
    except ExerciseFileError as exc:
        audit(db, current, "exercise.import_failed", "", f"{file.filename}: {exc}")
        raise HTTPException(400, str(exc))
    audit(db, current, "exercise.import", result["exercise_id"],
          f"{file.filename} rows={result['rows_accepted']} rejected={result['rows_rejected']} "
          f"tracks={result['tracks']}")
    return result


@router.get("/{exercise_id}")
def get_exercise(exercise_id: str, current: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    return exercise_summary(db, _get(db, current, exercise_id))


@router.get("/{exercise_id}/replay")
def replay(exercise_id: str, at: str | None = Query(None, description="ISO-8601 instant to replay"),
           window_s: int = Query(60, ge=1, le=3600),
           current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    exercise = _get(db, current, exercise_id)
    state = replay_state(db, exercise, _parse_at(at), window_s=window_s)
    audit(db, current, "exercise.replay", exercise.id, f"at={state.get('at')}")
    return state


@router.get("/{exercise_id}/tracks")
def list_tracks(exercise_id: str, current: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    exercise = _get(db, current, exercise_id)
    rows = db.query(Track).filter(Track.exercise_id == exercise.id).order_by(Track.track_ref).all()
    return [{"id": t.id, "track_ref": t.track_ref, "label": t.label,
             "platform_class": t.platform_class, "label_source": t.label_source}
            for t in rows]


@router.get("/{exercise_id}/timeline")
def get_timeline(exercise_id: str, current: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    """Compact per-track observation times, for drawing the coverage strip.

    The interface needs to show *where the recording has holes* without fetching
    every coordinate. Offsets are seconds from the start of the recorded window.
    """
    exercise = _get(db, current, exercise_id)
    return exercise_timeline(db, exercise)


@router.get("/{exercise_id}/tracks/{track_id}")
def get_track(exercise_id: str, track_id: str, current: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    exercise = _get(db, current, exercise_id)
    data = track_timeline(db, exercise.id, track_id)
    if not data:
        raise HTTPException(404, "Track not found in this exercise")
    return data


# --------------------------------------------------------------------------- §6.1

@router.post("/{exercise_id}/classify")
def run_classification(
    exercise_id: str,
    current: User = Depends(require_role(*WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    """Run automated threat classification over every track in the exercise.

    An explicit analysis operation, not part of import. Stores one current assessment
    per track with features and evidence, and writes a hash-chained audit event.
    """
    exercise = _get(db, current, exercise_id)
    result = classify_exercise(db, exercise, current)
    audit(db, current, "exercise.classify", exercise.id,
          f"tracks={result['track_count']} method={result['method']}")
    return result


@router.get("/{exercise_id}/classifications")
def list_classifications(exercise_id: str, current: User = Depends(get_current_user),
                         db: Session = Depends(get_db)):
    """Return the stored current assessment for each track, or an empty list if none ran."""
    exercise = _get(db, current, exercise_id)
    rows = (
        db.query(Classification, Track)
        .join(Track, Classification.track_id == Track.id)
        .filter(Classification.exercise_id == exercise.id)
        .order_by(Track.track_ref)
        .all()
    )
    return [{
        "track_id": track.id,
        "track_ref": track.track_ref,
        "supplied_class": c.supplied_class,
        "predicted_class": c.predicted_class,
        "confidence": c.confidence,
        "margin": c.margin,
        "method": c.method,
        "ranking": c.ranking,
        "features": c.features,
        "evidence_observation_ids": c.evidence_observation_ids,
        "classified_by": c.classified_by,
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
    } for c, track in rows]


@router.get("/{exercise_id}/tracks/{track_id}/classify")
def preview_classification(exercise_id: str, track_id: str,
                           current: User = Depends(get_current_user),
                           db: Session = Depends(get_db)):
    """Compute a classification without storing it — the 'what-if' preview for analysts."""
    exercise = _get(db, current, exercise_id)
    track = db.query(Track).filter(Track.id == track_id, Track.exercise_id == exercise.id).first()
    if not track:
        raise HTTPException(404, "Track not found in this exercise")
    return classify_track(db, track, _cadence(db, exercise.id))


# --------------------------------------------------------------------- §6.3 / §6.4

@router.get("/{exercise_id}/analysis")
def analyse(
    exercise_id: str,
    ref_lat: float | None = Query(None, ge=-90, le=90, description="Defended-area latitude"),
    ref_lon: float | None = Query(None, ge=-180, le=180, description="Defended-area longitude"),
    horizon_s: int = Query(300, ge=30, le=3600),
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Quantitative metrics, risk, predicted tracks, intent hypotheses and priority (§6.3/§6.4).

    Deterministic from stored rows plus the reference point. Nothing is stored; an analyst
    records a finding against the observation ids in the response if they want a permanent
    assessment. Prediction is linear extrapolation with an uncertainty cone, not a claim
    to know a deliberate manoeuvre.
    """
    exercise = _get(db, current, exercise_id)
    result = analyse_exercise(db, exercise, ref_lat=ref_lat, ref_lon=ref_lon, horizon_s=horizon_s)
    audit(db, current, "exercise.analyse", exercise.id,
          f"tracks={result['track_count']} horizon={horizon_s} ref={result['reference_point']['source']}")
    return result
