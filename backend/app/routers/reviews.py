"""Reviews: findings that cite stored rows, and the reviewer decision that admits them.

A review is the container a report is compiled from. A finding is one statement in it.
The evidence gate here is the load-bearing rule of the product: a finding that asserts
something must point at rows that exist, in this tenant, and every one of them must still
resolve at the moment it is approved.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, get_current_user, require_role
from ..models import Exercise, Finding, Review, User
from ..schemas import CitationRef, FindingCreate, FindingOut, ReviewCreate, ReviewOut
from ..services.exercises import citation_rows
from ..services.report import compile_report, report_markdown

router = APIRouter(prefix="/api/v1/reviews", tags=["reviews"])

VALID_KINDS = {"evidence", "assumption", "hypothesis", "conclusion"}
ASSERTING_KINDS = {"evidence", "conclusion"}
VALID_STATUS = {"open", "in_review", "closed"}
WRITE_ROLES = ("platform_admin", "org_admin", "analyst", "reviewer")
REVIEW_ROLES = ("platform_admin", "org_admin", "reviewer")


def _scoped(db, current):
    q = db.query(Review)
    if current.role != "platform_admin":
        q = q.filter(Review.organization_id == current.organization_id)
    return q


def _normalise_refs(payload: list) -> list[dict]:
    """Turn whatever the client sent into canonical citation objects.

    A bare string is read as an observation citation — that is the only thing evidence
    pointed at before citations were typed, and it is the only thing it can sensibly mean.
    Anything that is not a known `{kind, id}` is refused here rather than stored.
    """
    out: list[dict] = []
    for ref in payload or []:
        if isinstance(ref, str):
            ref = {"kind": "observation", "id": ref}
        elif not isinstance(ref, dict):
            raise HTTPException(400, "each evidence reference must be an object or a string id")
        try:
            cookie = CitationRef(**ref)
        except ValidationError:
            raise HTTPException(
                400,
                "citation kind must be one of ['exercise', 'observation', 'track']",
            )
        if not cookie.id.strip():
            raise HTTPException(400, "citation requires an id")
        out.append({"kind": cookie.kind, "id": cookie.id.strip()})
    return out


@router.get("", response_model=list[ReviewOut])
def list_reviews(exercise_id: str | None = Query(None, description="Only reviews of this exercise"),
                 current: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = _scoped(db, current)
    if exercise_id:
        q = q.filter(Review.exercise_id == exercise_id)
    return q.order_by(Review.updated_at.desc()).all()


@router.post("", response_model=ReviewOut)
def create_review(payload: ReviewCreate,
                  current: User = Depends(require_role(*WRITE_ROLES)),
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
            "reviewed_at": f.reviewed_at.isoformat() if f.reviewed_at else None,
            "created_by": f.created_by, "created_at": f.created_at.isoformat(),
        } for f in findings],
    }


@router.post("/{review_id}/findings", response_model=FindingOut)
def add_finding(review_id: str, payload: FindingCreate,
                current: User = Depends(require_role(*WRITE_ROLES)),
                db: Session = Depends(get_db)):
    r = _scoped(db, current).filter(Review.id == review_id).first()
    if not r:
        raise HTTPException(404, "Review not found")
    if payload.kind not in VALID_KINDS:
        raise HTTPException(400, f"kind must be one of {sorted(VALID_KINDS)}")
    if r.status == "closed":
        raise HTTPException(400, "This review is closed; reopen it before adding findings")

    refs = _normalise_refs(payload.evidence_refs)
    if payload.kind in ASSERTING_KINDS and not refs:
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
                   current: User = Depends(require_role(*REVIEW_ROLES)),
                   db: Session = Depends(get_db)):
    if decision not in {"approved", "rejected", "needs_revision"}:
        raise HTTPException(400, "decision must be approved|rejected|needs_revision")
    f = db.query(Finding).filter(Finding.id == finding_id, Finding.review_id == review_id).first()
    if not f:
        raise HTTPException(404, "Finding not found")
    if current.role != "platform_admin" and f.organization_id != current.organization_id:
        raise HTTPException(403, "Cross-tenant access denied")

    # A finding that asserts something cannot be approved while its citations do not resolve.
    # Data can be removed after a finding is written; approval is where that is caught. Every
    # citation must resolve, not merely one: a partially traceable statement is not traceable.
    if decision == "approved" and f.kind in ASSERTING_KINDS:
        checked = citation_rows(db, f.organization_id, f.evidence_refs or [])
        if checked["unresolved"]:
            bad = checked["unresolved"][0]
            raise HTTPException(
                400,
                f"This finding cites a row that no longer resolves ({bad['ref']}), so it cannot "
                "be approved. A partially traceable statement is not traceable.",
            )
        if not checked["resolved"]:
            raise HTTPException(
                400,
                "This finding cites no row that still exists, so it cannot be approved. "
                "Attach a citation to a stored observation first.",
            )

    f.reviewer_status = decision
    f.reviewed_by = current.email
    f.reviewed_at = datetime.now(timezone.utc)
    db.commit()
    audit(db, current, "finding.review", f.id, f"{decision} by {current.email}")
    return {"id": f.id, "reviewer_status": f.reviewer_status, "reviewed_by": f.reviewed_by}


@router.post("/{review_id}/status")
def set_status(review_id: str, status: str,
               current: User = Depends(require_role(*REVIEW_ROLES)),
               db: Session = Depends(get_db)):
    """Move a review between open, in_review and closed.

    Closing is refused while an asserting finding is still undecided. A report signed off
    around undecided assertions is the failure mode this product exists to prevent, so the
    container cannot be closed while one is inside it.
    """
    if status not in VALID_STATUS:
        raise HTTPException(400, f"status must be one of {sorted(VALID_STATUS)}")
    r = _scoped(db, current).filter(Review.id == review_id).first()
    if not r:
        raise HTTPException(404, "Review not found")

    if status == "closed":
        undecided = (
            db.query(Finding)
            .filter(Finding.review_id == r.id,
                    Finding.kind.in_(ASSERTING_KINDS),
                    Finding.reviewer_status != "approved")
            .count()
        )
        if undecided:
            raise HTTPException(
                400,
                f"{undecided} asserting finding(s) are not approved. Decide each one before "
                "closing the review, or the report would be signed off around them.",
            )

    previous = r.status
    r.status = status
    db.commit()
    audit(db, current, "review.status", r.id, f"{previous} -> {status}")
    return {"id": r.id, "status": r.status, "previous": previous}


@router.get("/{review_id}/report")
def get_report(review_id: str,
               include_pending: bool = Query(
                   False, description="Reviewer preview: include undecided statements"),
               current: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    """Compile the review into a report where every statement carries the rows it cites.

    Approved statements only. `include_pending` exists so a reviewer can see what is still
    waiting, and is restricted — an unapproved body one screenshot away from being signed is
    not a preview, it is a leak.
    """
    r = _scoped(db, current).filter(Review.id == review_id).first()
    if not r:
        raise HTTPException(404, "Review not found")
    if include_pending and current.role not in REVIEW_ROLES:
        raise HTTPException(403, "Only a reviewer may preview undecided statements")

    report = compile_report(db, r, include_pending=include_pending)
    audit(db, current, "review.report", r.id,
          f"statements={report['traceability']['statements']} "
          f"complete={report['traceability']['complete']}"
          f"{' preview' if include_pending else ''}")
    return report


@router.get("/{review_id}/report.md", response_class=PlainTextResponse)
def get_report_markdown(review_id: str,
                        current: User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    """The same report, rendered as a printable document.

    One compile call feeds both renderings, so the document can never describe a review
    differently from the data.
    """
    r = _scoped(db, current).filter(Review.id == review_id).first()
    if not r:
        raise HTTPException(404, "Review not found")

    report = compile_report(db, r)
    audit(db, current, "review.report.export", r.id,
          f"statements={report['traceability']['statements']}")

    exercise = report.get("exercise")
    stem = (exercise or {}).get("code") or r.title
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in stem).strip("-") or "report"
    return PlainTextResponse(
        report_markdown(report),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'inline; filename="{safe}-report.md"'},
    )
