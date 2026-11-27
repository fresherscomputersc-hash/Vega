"""Audit: the hash-chained event log, and verification that the chain is intact.

The chain is an invariant of the product. A report is only worth signing if you can show
who wrote each finding and that the record has not been edited since.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, get_current_user, require_role, verify_audit_chain
from ..models import AuditEvent, User

router = APIRouter(prefix="/api/v1", tags=["audit"])


@router.get("/audit")
def audit_log(action: str | None = None, limit: int = 100,
              current: User = Depends(require_role("platform_admin", "org_admin", "auditor")),
              db: Session = Depends(get_db)):
    q = db.query(AuditEvent)
    if current.role != "platform_admin":
        q = q.filter(AuditEvent.organization_id == current.organization_id)
    if action:
        q = q.filter(AuditEvent.action == action)
    rows = q.order_by(AuditEvent.created_at.desc()).limit(min(limit, 500)).all()
    return [{"id": r.id, "seq": r.seq, "action": r.action, "resource": r.resource,
             "detail": r.detail, "user_id": r.user_id, "ip_address": r.ip_address,
             "row_hash": r.row_hash, "prev_hash": r.prev_hash,
             "created_at": r.created_at.isoformat()} for r in rows]


@router.get("/audit/verify")
def verify_chain(current: User = Depends(require_role("platform_admin", "org_admin", "auditor")),
                 db: Session = Depends(get_db)):
    """Recompute the SHA-256 hash chain over the audit log and report the first broken link."""
    result = verify_audit_chain(db)
    audit(db, current, "audit.verify", "audit_events",
          f"valid={result['valid']} checked={result['checked']}")
    return result
