"""Air-defence asset, coverage and response endpoints (PS-1 §6.5, §11).

All routes are scoped to an exercise the caller may read. Asset creation is a write role.
Responses are advisory and always state that a human must authorise any action.
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, get_current_user, require_role
from ..models import ADAsset, Exercise, User
from ..policy import scope_query
from ..services.response import coverage_map, response_options

router = APIRouter(prefix="/api/v1", tags=["defence"])

WRITE_ROLES = ("platform_admin", "org_admin", "analyst")


def _get(db: Session, current: User, exercise_id: str) -> Exercise:
    exercise = scope_query(db.query(Exercise), Exercise, current).filter(Exercise.id == exercise_id).first()
    if not exercise:
        raise HTTPException(404, "Exercise not found")
    return exercise


@router.get("/exercises/{exercise_id}/assets")
def list_assets(exercise_id: str, current: User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    _get(db, current, exercise_id)
    rows = (
        db.query(ADAsset).filter(ADAsset.exercise_id == exercise_id).order_by(ADAsset.ref).all()
    )
    return [{
        "id": a.id, "ref": a.ref, "name": a.name, "asset_type": a.asset_type,
        "latitude": a.latitude, "longitude": a.longitude,
        "engagement_radius_m": a.engagement_radius_m,
        "min_altitude_m": a.min_altitude_m, "max_altitude_m": a.max_altitude_m,
        "readiness": a.readiness, "is_synthetic": a.is_synthetic,
    } for a in rows]


@router.post("/exercises/{exercise_id}/assets")
def add_asset(
    exercise_id: str,
    ref: str = Query(..., min_length=1, max_length=40),
    name: str = Query(""),
    asset_type: str = Query("sam"),
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    engagement_radius_m: float = Query(50000, gt=0, le=2000000),
    min_altitude_m: float = Query(0, ge=0),
    max_altitude_m: float = Query(30000, gt=0),
    readiness: str = Query("ready"),
    current: User = Depends(require_role(*WRITE_ROLES)),
    db: Session = Depends(get_db),
):
    """Register a synthetic AD asset for coverage and response planning."""
    exercise = _get(db, current, exercise_id)
    if readiness not in ("ready", "degraded", "unavailable"):
        raise HTTPException(400, "readiness must be ready, degraded or unavailable")
    if min_altitude_m > max_altitude_m:
        raise HTTPException(400, "min_altitude_m must not exceed max_altitude_m")
    existing = db.query(ADAsset).filter(
        ADAsset.exercise_id == exercise.id, ADAsset.ref == ref).first()
    if existing:
        raise HTTPException(409, f"asset {ref} already exists in this exercise")
    asset = ADAsset(
        exercise_id=exercise.id, organization_id=current.organization_id,
        ref=ref, name=name, asset_type=asset_type,
        latitude=latitude, longitude=longitude,
        engagement_radius_m=engagement_radius_m,
        min_altitude_m=min_altitude_m, max_altitude_m=max_altitude_m,
        readiness=readiness, is_synthetic=True,
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)
    audit(db, current, "asset.create", asset.id, f"{ref} type={asset_type} at={latitude},{longitude}")
    return {"id": asset.id, "ref": asset.ref, "asset_type": asset.asset_type,
            "latitude": asset.latitude, "longitude": asset.longitude}


@router.get("/exercises/{exercise_id}/coverage")
def coverage(exercise_id: str,
             ref_lat: float | None = Query(None, ge=-90, le=90),
             ref_lon: float | None = Query(None, ge=-180, le=180),
             horizon_s: int = Query(300, ge=30, le=3600),
             current: User = Depends(get_current_user),
             db: Session = Depends(get_db)):
    """AD coverage geometry and which predicted tracks pass through it (§11)."""
    exercise = _get(db, current, exercise_id)
    result = coverage_map(db, exercise, ref_lat=ref_lat, ref_lon=ref_lon, horizon_s=horizon_s)
    audit(db, current, "defence.coverage", exercise.id, f"assets={result['asset_count']}")
    return result


@router.get("/exercises/{exercise_id}/responses")
def responses(exercise_id: str,
              ref_lat: float | None = Query(None, ge=-90, le=90),
              ref_lon: float | None = Query(None, ge=-180, le=180),
              horizon_s: int = Query(300, ge=30, le=3600),
              current: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    """Decision-ready, human-authorised response options (§6.5)."""
    exercise = _get(db, current, exercise_id)
    result = response_options(db, exercise, ref_lat=ref_lat, ref_lon=ref_lon, horizon_s=horizon_s)
    audit(db, current, "defence.responses", exercise.id, f"options={result['option_count']}")
    return result
