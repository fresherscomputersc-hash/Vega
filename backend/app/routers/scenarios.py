"""Threat-manifestation scenario endpoints (PS-1 §6.2, §7 training mode).

Separate router so the fixed paths are registered before the exercise catch-all and
cannot be shadowed by an exercise id.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, get_current_user, require_role
from ..models import User
from ..services.scenarios import generate_scenario, list_scenarios, materialise_scenario

router = APIRouter(prefix="/api/v1/scenarios", tags=["scenarios"])

WRITE_ROLES = ("platform_admin", "org_admin", "analyst")


@router.get("")
def scenarios(current: User = Depends(get_current_user)):
    """List the available threat-manifestation archetypes. No data is generated."""
    return list_scenarios()


@router.post("/preview")
def preview_scenario(
    archetype: str = Query(..., description="One of the scenario archetypes"),
    steps: int = Query(12, ge=2, le=200),
    step_s: int = Query(30, ge=1, le=3600),
    origin_lat: float = Query(20.0, ge=-90, le=90),
    origin_lon: float = Query(86.0, ge=-180, le=180),
    current: User = Depends(get_current_user),
):
    """Generate a deterministic scenario preview without storing anything."""
    try:
        return generate_scenario(
            archetype, origin=(origin_lat, origin_lon), steps=steps, step_s=step_s,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.post("/materialise")
def materialise(
    archetype: str = Query(..., description="One of the scenario archetypes"),
    name: str = Query(""),
    steps: int = Query(12, ge=2, le=200),
    step_s: int = Query(30, ge=1, le=3600),
    origin_lat: float = Query(20.0, ge=-90, le=90),
    origin_lon: float = Query(86.0, ge=-180, le=180),
    current: User = Depends(require_role(*WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    """Create a training exercise from a scenario archetype, using the normal ingest path.

    The result is a normal exercise: replay, classification, analysis, findings, review
    and report all work on it. Every row remains synthetic and labelled as such.
    """
    try:
        result = materialise_scenario(
            db, archetype=archetype, organization_id=current.organization_id,
            user=current, name=name or None,
            origin=(origin_lat, origin_lon), steps=steps, step_s=step_s,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    audit(db, current, "scenario.materialise", result["exercise_id"],
          f"archetype={archetype} tracks={result['tracks']} observations={result['rows_accepted']}")
    return result
