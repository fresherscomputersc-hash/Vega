"""TTP catalogue and per-exercise mapping endpoints (PS-1 §13).

Separate router so the fixed `/api/v1/ttps` path is registered before the exercise
catch-all. Mapping is read-only and tenant scoped through the exercise lookup.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, get_current_user
from ..models import Exercise, User
from ..policy import scope_query
from ..services.ttp import list_ttps, map_exercise

router = APIRouter(prefix="/api/v1", tags=["ttp"])


@router.get("/ttps")
def ttps(current: User = Depends(get_current_user)):
    """Return the open exercise-grade TTP catalogue and process boundary."""
    return list_ttps()


@router.get("/exercises/{exercise_id}/ttp")
def exercise_ttp(
    exercise_id: str,
    ref_lat: float | None = Query(None, ge=-90, le=90),
    ref_lon: float | None = Query(None, ge=-180, le=180),
    horizon_s: int = Query(300, ge=30, le=3600),
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Map the analysed tracks of an exercise to named TTPs and response playbooks."""
    exercise = scope_query(db.query(Exercise), Exercise, current).filter(
        Exercise.id == exercise_id
    ).first()
    if not exercise:
        raise HTTPException(404, "Exercise not found")
    result = map_exercise(db, exercise, ref_lat=ref_lat, ref_lon=ref_lon, horizon_s=horizon_s)
    audit(db, current, "exercise.ttp_map", exercise.id, f"tracks={result['track_count']}")
    return result
