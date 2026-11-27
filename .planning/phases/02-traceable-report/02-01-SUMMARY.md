---
phase: 02-traceable-report
plan: 01
status: complete
completed: 2026-11-27
---

# 02-01 SUMMARY — typed citations and the tightened gate

## What changed

`CitationRef` in `schemas.py` is now the single definition of what a citation is:

```python
CitationKind = Literal["observation", "track", "exercise"]

class CitationRef(BaseModel):
    kind: CitationKind
    id: str
```

`FindingCreate.evidence_refs` stays an untyped `list` on purpose. The router must answer
**400** with a readable message for an unknown kind, and pydantic answers 422 before the
router runs. So `_normalise_refs` constructs `CitationRef(**ref)` inside a `try` and
converts `ValidationError` into 400 with the message
`citation kind must be one of ['exercise', 'observation', 'track']`. One definition, one
error path, and `test_unknown_citation_kind_is_refused` still passes.

`FindingOut` gained `reviewed_by` and `reviewed_at`, so a decision is attributable in the
payload a client already fetches.

## The approval rule, tightened

Before: approval was refused if `not checked["resolved"]` — i.e. if *nothing* resolved.
A finding citing three rows where two had been deleted would still be approved.

After: approval is refused if `checked["unresolved"]` — if *any* citation fails. The
message says why: "A partially traceable statement is not traceable." The empty case is
still handled separately, because a hand-edited row could reach it.

This matters because the report's headline number is a share of statements, and a share
computed over statements that are half-resolved would overstate the product's one claim.

## Review status

New `POST /reviews/{id}/status`, roles `reviewer`/`org_admin`/`platform_admin`.

Closing is refused while any `evidence` or `conclusion` finding is not `approved`. The
error names the count: "N asserting finding(s) are not approved." An `assumption` or
`hypothesis` does not hold the review open, because it does not assert anything.

A closed review refuses new findings (`add_finding` returns 400). The report has been
signed; adding to it afterwards would invalidate the signature without any record that it
happened.

Nothing auto-approves. The transition moves the container, never the findings.

## Review list

`GET /reviews?exercise_id=...` filters. This is what lets the replay screen ask "is there a
review of this exercise?" in one request rather than fetching every review in the tenant.

## Verification

- `python -m pytest tests -q` → 47 passed at this point
- `GET /reviews/{id}/status?status=closed` with a pending evidence finding → 400
- same call after approval → 200, `status: closed`
- analyst calling it → 403
