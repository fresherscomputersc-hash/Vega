"""Airspace exercise scenarios: import, replay, per-track history and summary.

Scope statement (enforced by what these endpoints return): this is an exercise
review capability. It replays recorded observations and reports counts over them.
It performs no trajectory prediction, no intent assessment, and no engagement
recommendation.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, get_current_user, require_role
from ..models import Scenario, Track, User
from ..policy import scope_query
from ..services.scenarios import (
    ScenarioFileError,
    ingest_scenario,
    replay_state,
    scenario_summary,
    scenario_timeline,
    track_timeline,
)

router = APIRouter(prefix="/api/v1/scenarios", tags=["scenarios"])

WRITE_ROLES = ("platform_admin", "org_admin", "data_admin", "analyst")


def _scoped(db: Session, current: User):
    return scope_query(db.query(Scenario), Scenario, current)


def _get(db: Session, current: User, scenario_id: str) -> Scenario:
    scenario = _scoped(db, current).filter(Scenario.id == scenario_id).first()
    if not scenario:
        # 404 rather than 403: do not disclose the existence of records above clearance.
        raise HTTPException(404, "Scenario not found")
    return scenario


def _parse_at(at: str | None) -> datetime | None:
    if not at:
        return None
    try:
        return datetime.fromisoformat(at.strip().replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(400, "at must be an ISO-8601 timestamp")


@router.get("")
def list_scenarios(current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = _scoped(db, current).order_by(Scenario.created_at.desc()).all()
    return [{
        "id": s.id, "code": s.code, "name": s.name, "description": s.description,
        "status": s.status, "classification": s.classification,
        "exercise_at": s.exercise_at.isoformat() if s.exercise_at else None,
        "source_file": s.source_file, "is_synthetic": s.is_synthetic,
        "stale_after_s": s.stale_after_s, "created_by": s.created_by,
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "track_count": db.query(Track).filter(Track.scenario_id == s.id).count(),
    } for s in rows]


@router.post("")
async def create_scenario(
    file: UploadFile = File(...),
    name: str = Form(""),
    description: str = Form(""),
    code: str = Form(""),
    classification: str = Form("INTERNAL"),
    stale_after_s: int = Form(30),
    current: User = Depends(require_role(*WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    raw = await file.read()
    try:
        result = ingest_scenario(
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
        )
    except ScenarioFileError as exc:
        audit(db, current, "scenario.import_failed", "", f"{file.filename}: {exc}")
        raise HTTPException(400, str(exc))
    audit(db, current, "scenario.import", result["scenario_id"],
          f"{file.filename} rows={result['rows_accepted']} rejected={result['rows_rejected']} "
          f"tracks={result['tracks']}")
    return result


@router.get("/{scenario_id}")
def get_scenario(scenario_id: str, current: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    return scenario_summary(db, _get(db, current, scenario_id))


@router.get("/{scenario_id}/replay")
def replay(scenario_id: str, at: str | None = Query(None, description="ISO-8601 instant to replay"),
           window_s: int = Query(60, ge=1, le=3600),
           current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    scenario = _get(db, current, scenario_id)
    state = replay_state(db, scenario, _parse_at(at), window_s=window_s)
    audit(db, current, "scenario.replay", scenario.id, f"at={state.get('at')}")
    return state


@router.get("/{scenario_id}/tracks")
def list_tracks(scenario_id: str, current: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    scenario = _get(db, current, scenario_id)
    rows = db.query(Track).filter(Track.scenario_id == scenario.id).order_by(Track.track_ref).all()
    return [{"id": t.id, "track_ref": t.track_ref, "label": t.label,
             "platform_class": t.platform_class, "label_source": t.label_source}
            for t in rows]


@router.get("/{scenario_id}/timeline")
def get_timeline(scenario_id: str, current: User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    """Compact per-track observation times, for drawing the coverage strip.

    The frontend needs to show *where the recording has holes* without fetching
    every coordinate. Offsets are seconds from the start of the recorded window.
    """
    scenario = _get(db, current, scenario_id)
    return scenario_timeline(db, scenario)


@router.get("/{scenario_id}/tracks/{track_id}")
def get_track(scenario_id: str, track_id: str, current: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    scenario = _get(db, current, scenario_id)
    data = track_timeline(db, scenario.id, track_id)
    if not data:
        raise HTTPException(404, "Track not found in this scenario")
    return data
