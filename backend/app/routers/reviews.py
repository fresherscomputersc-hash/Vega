"""Reviews: findings that cite stored rows, and the reviewer decision that admits them.

A review is the container a report is compiled from. A finding is one statement in it.
The evidence gate here is the load-bearing rule of the product: a finding that asserts
something must point at rows that exist, in this tenant, or it cannot be recorded.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, get_current_user, require_role
from ..models import Exercise, Finding, Review, User
from ..schemas import FindingCreate, FindingOut, ReviewCreate, ReviewOut
from ..services.exercises import citation_rows

router = APIRouter(prefix="/api/v1/reviews", tags=["reviews"])

VALID_KINDS = {"evidence", "assumption", "hypothesis", "conclusion"}
CITATION_KINDS = {"observation", "track", "exercise"}


def _scoped(db, current):
    q = db.query(Review)
    if current.role != "platform_admin":
        q = q.filter(Review.organization_id == current.organization_id)
    return q


def _normalise_refs(payload: list) -> list[dict]:
    """Accept both the old bare-id form and the citation form, and reject anything else.

    Older clients posted a list of entity ids. A bare string is read as an observation
    citation, which is the only thing PS-1 evidence can mean.
    """
    out: list[dict] = []
    for ref in payload or []:
        if isinstance(ref, str):
            out.append({"kind": "observation", "id": ref})
        elif isinstance(ref, dict):
            kind = str(ref.get("kind") or "").strip()
            rid = str(ref.get("id") or "").strip()
            if kind not in CITATION_KINDS:
                raise HTTPException(400, f"citation kind must be one of {sorted(CITATION_KINDS)}")
            if not rid:
                raise HTTPException(400, "citation requires an id")
            out.append({"kind": kind, "id": rid})
        else:
            raise HTTPException(400, "each evidence reference must be an object or a string id")
    return out


@router.get("", response_model=list[ReviewOut])
def list_reviews(current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _scoped(db, current).order_by(Review.updated_at.desc()).all()


@router.post("", response_model=ReviewOut)
def create_review(payload: ReviewCreate,
                  current: User = Depends(require_role("platform_admin", "org_admin", "analyst", "reviewer")),
                  db: Session = Depends(get_db)):
    if payload.exercise_id:
        exercise = db.query(Exercise).filter(Exercise.id == payload.exercise_id).first()
        if not exercise or (current.role != "platform_admin"
                            and exercise.organization_id != current.organization_id):
            raise HTTPException(400, "exercise_id not found in your organization")
    r = Review(organization_id=current.organization_id, created_by=current.email, **payload.model_dump())
    db.add(r); db.commit(); db.refresh(r)
    audit(db, current, "review.create", r.id, r.title)
    return r


@router.get("/{review_id}")
def get_review(review_id: str, current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    r = _scoped(db, current).filter(Review.id == review_id).first()
    if not r:
        raise HTTPException(404, "Review not found")
    findings = db.query(Finding).filter(Finding.review_id == r.id).order_by(Finding.created_at).all()
    return {
        "review": {"id": r.id, "title": r.title, "description": r.description, "status": r.status,
                   "classification": r.classification, "exercise_id": r.exercise_id,
                   "created_by": r.created_by, "created_at": r.created_at.isoformat()},
        "findings": [{
            "id": f.id, "title": f.title, "description": f.description, "kind": f.kind,
            "confidence": f.confidence, "evidence_refs": f.evidence_refs,
            "reviewer_status": f.reviewer_status, "reviewed_by": f.reviewed_by,
            "created_by": f.created_by, "created_at": f.created_at.isoformat(),
        } for f in findings],
    }


@router.post("/{review_id}/findings", response_model=FindingOut)
def add_finding(review_id: str, payload: FindingCreate,
                current: User = Depends(require_role("platform_admin", "org_admin", "analyst", "reviewer")),
                db: Session = Depends(get_db)):
    r = _scoped(db, current).filter(Review.id == review_id).first()
    if not r:
        raise HTTPException(404, "Review not found")
    if payload.kind not in VALID_KINDS:
        raise HTTPException(400, f"kind must be one of {sorted(VALID_KINDS)}")

    refs = _normalise_refs(payload.evidence_refs)
    if payload.kind in {"evidence", "conclusion"} and not refs:
        raise HTTPException(400, "Evidence and conclusion findings require at least one citation")

    # Every citation must resolve to a stored row in this organization. This is what
    # stops a report from containing a statement that points at nothing.
    checked = citation_rows(db, r.organization_id, refs)
    if checked["unresolved"]:
        bad = checked["unresolved"][0]
        raise HTTPException(
            400,
            f"Citation {bad['ref']} could not be resolved in this organization: {bad['reason']}",
        )

    data = payload.model_dump()
    data["evidence_refs"] = refs
    f = Finding(review_id=r.id, organization_id=r.organization_id,
                created_by=current.email, **data)
    db.add(f); db.commit(); db.refresh(f)
    audit(db, current, "finding.create", f.id, f"{payload.kind}: {payload.title}")
    return f


@router.post("/{review_id}/findings/{finding_id}/review")
def review_finding(review_id: str, finding_id: str, decision: str = "approved",
                   current: User = Depends(require_role("platform_admin", "org_admin", "reviewer")),
                   db: Session = Depends(get_db)):
    if decision not in {"approved", "rejected", "needs_revision"}:
        raise HTTPException(400, "decision must be approved|rejected|needs_revision")
    f = db.query(Finding).filter(Finding.id == finding_id, Finding.review_id == review_id).first()
    if not f:
        raise HTTPException(404, "Finding not found")
    if current.role != "platform_admin" and f.organization_id != current.organization_id:
        raise HTTPException(403, "Cross-tenant access denied")

    # A finding that asserts something cannot be approved while its citations do not resolve.
    # Data can be removed after a finding is written; approval is where that is caught.
    if decision == "approved" and f.kind in {"evidence", "conclusion"}:
        checked = citation_rows(db, f.organization_id, f.evidence_refs or [])
        if not checked["resolved"]:
            raise HTTPException(
                400,
                "This finding cites no row that still exists, so it cannot be approved. "
                "Attach a citation to a stored observation first.",
            )

    from datetime import datetime, timezone
    f.reviewer_status = decision
    f.reviewed_by = current.email
    f.reviewed_at = datetime.now(timezone.utc)
    db.commit()
    audit(db, current, "finding.review", f.id, f"{decision} by {current.email}")
    return {"id": f.id, "reviewer_status": f.reviewer_status, "reviewed_by": f.reviewed_by}
