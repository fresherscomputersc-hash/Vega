"""Classification scoping: which records a user's clearance lets them see.

Model
-----
Every exercise and review carries a classification; every user carries a clearance. A record is
visible only when

    clearance_rank(user) >= classification_rank(record)

*and* the record belongs to the user's organization (platform admins except the tenant rule only —
they do NOT bypass classification).

This is the only access-control layer the product has beyond role checks. Field-level redaction,
purpose-gated access and per-record `assert_can_read` were removed with the capabilities that used
them: nothing in an exercise recording is a marked personal field, and a redaction layer with no
callers is a claim rather than a control.
"""
from __future__ import annotations

CLASSIFICATION_RANK = {"INTERNAL": 1, "RESTRICTED": 2, "PROTECTED": 3}
DEFAULT_CLEARANCE = "INTERNAL"


def rank(classification: str | None) -> int:
    return CLASSIFICATION_RANK.get((classification or "INTERNAL").upper(), 1)


def clearance_of(user) -> int:
    return rank(getattr(user, "clearance", DEFAULT_CLEARANCE))


def scope_query(query, model, user):
    """Apply tenant and classification filtering to a SQLAlchemy query.

    A model with no `classification` column inherits visibility from the parent record, which is
    scoped at its own endpoint.
    """
    if getattr(user, "role", None) != "platform_admin":
        query = query.filter(model.organization_id == user.organization_id)
    column = getattr(model, "classification", None)
    if column is None:
        return query
    allowed = [c for c, r in CLASSIFICATION_RANK.items() if r <= clearance_of(user)]
    return query.filter(column.in_(allowed))
