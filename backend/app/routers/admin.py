"""Administration: who may use the product, and at what clearance.

Nothing here touches exercises or findings. Administration is about people.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, require_role
from ..models import User
from ..policy import CLASSIFICATION_RANK

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

VALID_ROLES = {"platform_admin", "org_admin", "analyst", "reviewer", "readonly", "auditor"}


@router.get("/users")
def list_users(current: User = Depends(require_role("platform_admin", "org_admin")),
               db: Session = Depends(get_db)):
    q = db.query(User)
    if current.role != "platform_admin":
        q = q.filter(User.organization_id == current.organization_id)
    return [{"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role,
             "is_active": u.is_active, "organization_id": u.organization_id,
             "clearance": u.clearance or "INTERNAL", "mfa_enabled": u.mfa_enabled,
             "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None}
            for u in q.all()]


@router.patch("/users/{user_id}/role")
def set_role(user_id: str, role: str,
             current: User = Depends(require_role("platform_admin", "org_admin")),
             db: Session = Depends(get_db)):
    if role not in VALID_ROLES:
        raise HTTPException(400, f"role must be one of {sorted(VALID_ROLES)}")
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(404, "User not found")
    if current.role != "platform_admin" and u.organization_id != current.organization_id:
        raise HTTPException(403, "Cross-tenant access denied")
    if current.role == "org_admin" and role == "platform_admin":
        raise HTTPException(403, "Only a platform administrator may grant platform_admin")
    u.role = role
    db.commit()
    audit(db, current, "admin.role_change", u.id, f"{u.email} -> {role}")
    return {"id": u.id, "role": u.role}


@router.get("/clearances")
def list_clearances(current: User = Depends(require_role("platform_admin", "org_admin")),
                    db: Session = Depends(get_db)):
    q = db.query(User)
    if current.role != "platform_admin":
        q = q.filter(User.organization_id == current.organization_id)
    return {
        "levels": list(CLASSIFICATION_RANK.keys()),
        "users": [{"id": u.id, "email": u.email, "role": u.role,
                   "clearance": u.clearance or "INTERNAL", "mfa_enabled": u.mfa_enabled}
                  for u in q.all()],
    }


@router.patch("/users/{user_id}/clearance")
def set_clearance(user_id: str, clearance: str,
                  current: User = Depends(require_role("platform_admin", "org_admin")),
                  db: Session = Depends(get_db)):
    if clearance not in CLASSIFICATION_RANK:
        raise HTTPException(400, f"clearance must be one of {list(CLASSIFICATION_RANK)}")
    u = db.query(User).filter(User.id == user_id).first()
    if not u:
        raise HTTPException(404, "User not found")
    if current.role != "platform_admin" and u.organization_id != current.organization_id:
        raise HTTPException(403, "Cross-tenant access denied")
    if current.role == "org_admin" and clearance == "PROTECTED":
        raise HTTPException(403, "Only a platform administrator may grant PROTECTED clearance")
    previous = u.clearance
    u.clearance = clearance
    db.commit()
    audit(db, current, "admin.clearance_change", u.id, f"{u.email}: {previous} -> {clearance}")
    return {"id": u.id, "clearance": u.clearance}
