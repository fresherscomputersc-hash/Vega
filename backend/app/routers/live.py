"""Live operations endpoints (PS-1 §7).

Separate router so fixed paths register before the exercise catch-all. All routes are
tenant scoped, require a write role for mutations, and audit every write.
"""
import json

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi import UploadFile, File, Form
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, get_current_user, require_role
from ..models import Exercise, User
from ..policy import scope_query
from ..services.exercises import ExerciseFileError, MAX_BYTES, MAX_ROWS, _rows_from_upload
from ..services.live import append_batch, create_live_exercise, live_status

router = APIRouter(prefix="/api/v1/live", tags=["live"])

WRITE_ROLES = ("platform_admin", "org_admin", "analyst")


def _get(db: Session, current: User, exercise_id: str) -> Exercise:
    exercise = scope_query(db.query(Exercise), Exercise, current).filter(
        Exercise.id == exercise_id
    ).first()
    if not exercise:
        raise HTTPException(404, "Exercise not found")
    return exercise


@router.post("/exercises")
def start_live(
    name: str = Form(...),
    code: str = Form(""),
    adapter: str = Form("generic"),
    stale_after_s: int = Form(30),
    current: User = Depends(require_role(*WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    """Start a new empty live exercise that accepts observation batches."""
    result = create_live_exercise(
        db, organization_id=current.organization_id, user=current,
        name=name, code=code, adapter=adapter, stale_after_s=stale_after_s,
    )
    audit(db, current, "live.start", result["exercise_id"], f"adapter={adapter}")
    return result


@router.get("/exercises/{exercise_id}")
def status(exercise_id: str,
           current: User = Depends(get_current_user),
           db: Session = Depends(get_db)):
    """Current live clock, counts and boundary statement."""
    return live_status(db, _get(db, current, exercise_id))


@router.post("/exercises/{exercise_id}/batch")
async def push_batch(
    exercise_id: str,
    file: UploadFile = File(...),
    current: User = Depends(require_role(*WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    """Append one CSV or JSON batch of observations to a live exercise."""
    exercise = _get(db, current, exercise_id)
    raw = await file.read()
    if len(raw) > MAX_BYTES:
        raise HTTPException(400, "Batch exceeds the 25MB limit")
    try:
        rows = _rows_from_upload(file.filename or "batch", raw)
    except (ExerciseFileError, json.JSONDecodeError) as exc:
        raise HTTPException(400, f"Malformed batch: {exc}")
    if len(rows) > MAX_ROWS:
        raise HTTPException(400, f"Batch has {len(rows)} rows; the limit is {MAX_ROWS}")
    try:
        result = append_batch(db, exercise, rows=rows)
    except ExerciseFileError as exc:
        audit(db, current, "live.batch_failed", exercise.id, str(exc))
        raise HTTPException(400, str(exc))
    audit(db, current, "live.batch", exercise.id,
          f"accepted={result['rows_accepted']} rejected={result['rows_rejected']} "
          f"clock={result['feed_clock']}")
    return result


@router.post("/exercises/{exercise_id}/stop")
def stop_live(exercise_id: str,
              current: User = Depends(require_role(*WRITE_ROLES)),
              db: Session = Depends(get_db)):
    """Stop accepting batches; the exercise remains fully replayable and analysable."""
    exercise = _get(db, current, exercise_id)
    exercise.status = "ready"
    db.commit()
    audit(db, current, "live.stop", exercise.id, "live mode closed")
    return {"exercise_id": exercise.id, "status": exercise.status,
            "boundary": "Exercise is now a normal recorded exercise; all analysis remains available."}
