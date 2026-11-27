"""Report compilation: a review, rendered with the stored rows every statement rests on.

Definitions this module holds itself to
--------------------------------------
**Statement** — one finding in the review. Nothing else is a statement; the exercise
context and the traceability figures are metadata about statements, not statements.

**Traceable statement** — every citation it makes resolves *and* it makes at least one
citation when its kind asserts something (`evidence`, `conclusion`). A statement that cites
three rows, two of which still exist, is not partly traceable. It is untraceable, and the
report says so.

**Traceability computed at read time** — never stored. Rows can be deleted after a finding
was approved, and the whole point of the figure is that it reflects the data as it stands
now rather than the data as it stood when someone clicked approve.

Citations are resolved through ``citation_rows`` in ``.exercises`` — the same function the
evidence gate uses. Two resolvers would eventually disagree, and the report would then be
claiming something the gate never checked.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import Exercise, Finding, Observation, Review, Track
from .exercises import citation_rows, exercise_bounds

ASSERTING_KINDS = {"evidence", "conclusion"}


def _utc(value: datetime | None) -> str | None:
    """Render a stored timestamp as aware UTC.

    SQLite hands back naive datetimes and Postgres hands back aware ones. A report that
    printed both forms would look like two different clocks.
    """
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _statement_traceable(kind: str, resolved: list, unresolved: list) -> bool:
    if unresolved:
        return False
    if kind in ASSERTING_KINDS and not resolved:
        return False
    return True


def _exercise_context(db: Session, exercise: Exercise | None) -> dict | None:
    if exercise is None:
        return None
    bounds = exercise_bounds(db, exercise.id)
    tracks = db.query(func.count(Track.id)).filter(Track.exercise_id == exercise.id).scalar() or 0
    return {
        "id": exercise.id,
        "code": exercise.code,
        "name": exercise.name,
        "source_file": exercise.source_file,
        "is_synthetic": exercise.is_synthetic,
        "classification": exercise.classification,
        "window_start": bounds["start"],
        "window_end": bounds["end"],
        "observation_count": bounds["observation_count"],
        "track_count": int(tracks),
        "stale_after_s": exercise.stale_after_s,
    }


def compile_report(db: Session, review: Review, *, include_pending: bool = False) -> dict:
    """Compile a review into a report.

    ``include_pending=True`` is the reviewer preview: it adds undecided statements to the
    body so a reviewer can see what is waiting. The signed report never sets it.
    """
    all_findings = (
        db.query(Finding)
        .filter(Finding.review_id == review.id)
        .order_by(Finding.created_at.asc())
        .all()
    )

    excluded = {"pending": 0, "rejected": 0, "needs_revision": 0}
    body: list[Finding] = []
    for f in all_findings:
        if f.reviewer_status == "approved":
            body.append(f)
        elif include_pending:
            body.append(f)
        elif f.reviewer_status in excluded:
            excluded[f.reviewer_status] += 1
        else:
            excluded["pending"] += 1

    statements: list[dict] = []
    citations_total = citations_resolved = citations_unresolved = 0
    traceable_count = 0
    reviewers: list[str] = []
    last_reviewed_at: datetime | None = None

    for f in body:
        checked = citation_rows(db, review.organization_id, f.evidence_refs or [])
        resolved = checked["resolved"]
        unresolved = checked["unresolved"]

        citations_total += len(resolved) + len(unresolved)
        citations_resolved += len(resolved)
        citations_unresolved += len(unresolved)

        traceable = _statement_traceable(f.kind, resolved, unresolved)
        if traceable:
            traceable_count += 1

        if f.reviewed_by and f.reviewed_by not in reviewers:
            reviewers.append(f.reviewed_by)
        if f.reviewed_at:
            stamp = f.reviewed_at
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            if last_reviewed_at is None or stamp > last_reviewed_at:
                last_reviewed_at = stamp

        statements.append({
            "id": f.id,
            "title": f.title,
            "description": f.description,
            "kind": f.kind,
            "confidence": f.confidence,
            "reviewer_status": f.reviewer_status,
            "reviewed_by": f.reviewed_by,
            "reviewed_at": _utc(f.reviewed_at),
            "created_by": f.created_by,
            "traceable": traceable,
            "citations": {"resolved": resolved, "unresolved": unresolved},
        })

    count = len(statements)
    exercise = None
    if review.exercise_id:
        exercise = db.query(Exercise).filter(Exercise.id == review.exercise_id).first()

    return {
        "review": {
            "id": review.id,
            "title": review.title,
            "description": review.description,
            "status": review.status,
            "classification": review.classification,
            "created_by": review.created_by,
            "created_at": review.created_at.isoformat() if review.created_at else None,
            "exercise_id": review.exercise_id,
        },
        "exercise": _exercise_context(db, exercise),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "statements": statements,
        "traceability": {
            "statements": count,
            "traceable": traceable_count,
            "untraceable": count - traceable_count,
            "share": 1.0 if count == 0 else round(traceable_count / count, 4),
            "citations_total": citations_total,
            "citations_resolved": citations_resolved,
            "citations_unresolved": citations_unresolved,
            "complete": (count - traceable_count) == 0 and citations_unresolved == 0,
        },
        "excluded": excluded,
        "signoff": {
            "reviewers": reviewers,
            "last_reviewed_at": _utc(last_reviewed_at),
        },
    }


# --------------------------------------------------------------------------- markdown

def _cell(value) -> str:
    """Escape a value for a markdown table cell."""
    if value is None:
        return "—"
    text = str(value)
    return text.replace("|", r"\|").replace("\n", " ")


def _citation_line(index: int, row: dict) -> str:
    kind = row.get("kind", "?")
    if kind == "observation":
        return (
            f"| {index} | observation | {_cell(row.get('track_ref'))} | "
            f"{_cell(row.get('observed_at'))} | {_cell(row.get('latitude'))}, "
            f"{_cell(row.get('longitude'))} | {_cell(row.get('altitude_m'))} m | "
            f"{_cell(row.get('speed_mps'))} m/s | {_cell(row.get('sensor'))} |"
        )
    if kind == "track":
        return (
            f"| {index} | track | {_cell(row.get('track_ref'))} | "
            f"{_cell(row.get('observation_count'))} fixes | — | — | — | {_cell(row.get('label'))} |"
        )
    return (
        f"| {index} | exercise | {_cell(row.get('code'))} | "
        f"{_cell(row.get('name'))} | — | — | — | {_cell(row.get('source_file'))} |"
    )


def report_markdown(report: dict) -> str:
    """Render a compiled report as a printable markdown document.

    Unresolved citations are printed under the statement that made them. A citation that
    disappears from the printed report is the exact failure this product exists to prevent.
    """
    review = report["review"]
    exercise = report.get("exercise")
    trace = report["traceability"]
    excluded = report["excluded"]
    lines: list[str] = []

    lines.append(f"# {review['title']}")
    lines.append("")
    lines.append(f"**Classification:** {review['classification']}  ")
    lines.append(f"**Review status:** {review['status']}  ")
    lines.append(f"**Review opened by:** {review['created_by'] or '—'}  ")
    lines.append(f"**Report generated:** {report['generated_at']}")
    lines.append("")

    if review.get("description"):
        lines.append(review["description"])
        lines.append("")

    if exercise:
        lines.append("## Exercise under review")
        lines.append("")
        lines.append(f"- **Code:** {exercise['code'] or '—'}")
        lines.append(f"- **Name:** {exercise['name']}")
        lines.append(f"- **Source file:** {exercise['source_file'] or '—'}")
        lines.append(f"- **Recorded window:** {exercise['window_start'] or '—'} to "
                     f"{exercise['window_end'] or '—'}")
        lines.append(f"- **Observations:** {exercise['observation_count']}")
        lines.append(f"- **Tracks:** {exercise['track_count']}")
        if exercise.get("is_synthetic"):
            lines.append("- **Data:** synthetic exercise recording")
        lines.append("")

    lines.append("## Traceability")
    lines.append("")
    lines.append(
        f"Traceability: {trace['traceable']} of {trace['statements']} statements resolve to "
        f"stored rows ({round(trace['share'] * 100)}%)."
    )
    lines.append("")
    lines.append(
        f"Citations: {trace['citations_resolved']} of {trace['citations_total']} resolve; "
        f"{trace['citations_unresolved']} do not."
    )
    lines.append("")
    if trace["complete"]:
        lines.append("Every statement in this report is traceable to a stored row.")
    else:
        lines.append(
            f"**{trace['untraceable']} statement(s) are not traceable.** They are marked "
            "below. This report is not complete."
        )
    lines.append("")
    total_excluded = sum(excluded.values())
    if total_excluded:
        parts = [f"{v} {k.replace('_', ' ')}" for k, v in excluded.items() if v]
        lines.append(
            f"{total_excluded} finding(s) in this review are not in the report body: "
            + ", ".join(parts) + "."
        )
        lines.append("")

    if not report["statements"]:
        lines.append("## Statements")
        lines.append("")
        lines.append("No approved statements. This review has nothing to report yet.")
        lines.append("")

    for number, statement in enumerate(report["statements"], start=1):
        flag = "" if statement["traceable"] else "  ⚠ NOT TRACEABLE"
        lines.append(f"## {number}. {statement['title']}{flag}")
        lines.append("")
        lines.append(f"**Kind:** {statement['kind']}  ")
        lines.append(f"**Confidence:** {statement['confidence']}  ")
        lines.append(f"**Reviewer status:** {statement['reviewer_status']}  ")
        lines.append(f"**Reviewed by:** {statement['reviewed_by'] or '—'}"
                     f"{(' on ' + statement['reviewed_at']) if statement['reviewed_at'] else ''}")
        lines.append("")
        if statement.get("description"):
            lines.append(statement["description"])
            lines.append("")

        resolved = statement["citations"]["resolved"]
        unresolved = statement["citations"]["unresolved"]

        if resolved:
            lines.append("| # | cites | reference | observed at | position | altitude | speed | sensor |")
            lines.append("|---|-------|-----------|-------------|----------|----------|-------|--------|")
            for index, row in enumerate(resolved, start=1):
                lines.append(_citation_line(index, row))
            lines.append("")

        if unresolved:
            lines.append(f"**Unresolved citations ({len(unresolved)}):**")
            lines.append("")
            for row in unresolved:
                ref = row.get("ref") or {}
                lines.append(f"- `{ref.get('kind', '?')}:{ref.get('id', '?')}` — {row.get('reason', 'no reason given')}")
            lines.append("")

    reviewers = report["signoff"]["reviewers"]
    lines.append("---")
    lines.append("")
    lines.append("## Sign-off")
    lines.append("")
    if reviewers:
        lines.append("Reviewed by: " + ", ".join(reviewers))
        if report["signoff"]["last_reviewed_at"]:
            lines.append("")
            lines.append(f"Last decision recorded: {report['signoff']['last_reviewed_at']}")
    else:
        lines.append("No reviewer decision has been recorded against any statement.")
    lines.append("")
    lines.append(
        "Replay in VEGA reconstructs recorded observations at a chosen instant. This report "
        "describes what the recording contains; it makes no claim about intent and offers no "
        "engagement recommendation."
    )
    lines.append("")
    return "\n".join(lines)
