---
phase: 01-backend-cut
plan: 02
status: complete
completed: 2026-11-27
---

# 01-02 SUMMARY — router layer cut

## What changed

Six routers registered in `main.py`: `auth`, `orgs`, `exercises`, `reviews`, `audit`, `admin`.

The OpenAPI surface is now exactly:

```
/api/v1/auth/{login,logout,me,register}
/api/v1/exercises
/api/v1/exercises/{id}
/api/v1/exercises/{id}/replay
/api/v1/exercises/{id}/timeline
/api/v1/exercises/{id}/tracks
/api/v1/exercises/{id}/tracks/{track_id}
/api/v1/reviews
/api/v1/reviews/{id}
/api/v1/reviews/{id}/findings
/api/v1/reviews/{id}/findings/{fid}/review
/api/v1/audit
/api/v1/audit/verify
/api/v1/admin/users
/api/v1/admin/users/{id}/role
/api/v1/admin/users/{id}/clearance
/api/v1/admin/clearances
/api/v1/organizations
/api/v1/organizations/{id}
/api/v1/health
```

Deleted: `ai.py`, `datasets.py`, `entities.py`, `geo.py`, `search.py`, `ops.py`, `access.py`,
plus the old `scenarios.py` and `cases.py`.

`audit.py` is new and deliberately separate: the event list moved out of `ops.py`, chain
verification out of `access.py`. Both are about the same thing — the record of who did what —
so they belong together.

`admin.py` stripped to people and clearance. No connectors, no jobs, no AI usage, no system
health: none of those exist in this product.

## The evidence gate, rewritten

The old gate (`cases.py:56`) enforced `evidence_refs` as in-tenant **Entity** IDs, which meant
PS-1 findings could only cite a generic entity — the add-on seam in one line of code.

The new gate in `reviews.py` accepts `{kind, id}` citations where kind is one of
`observation`, `track`, `exercise`. It:
- normalises bare string ids to `{"kind": "observation", "id": ...}` so old clients still work
- rejects an unknown kind with 400
- resolves every citation through `citation_rows`, which filters on the review's
  `organization_id`, so a citation from another tenant returns 400 with the reason
- refuses to approve an `evidence`/`conclusion` finding whose citations no longer resolve

That last rule is what makes "every statement resolves to a stored row" true at the moment it
matters — approval — rather than only at creation.

## Verification

- `sorted(app.openapi()['paths'])` returns only the list above
- `backend/app/routers/` contains `__init__.py`, `admin.py`, `audit.py`, `auth.py`,
  `exercises.py`, `orgs.py`, `reviews.py`

## Deliberate keep

`auth.py` and `orgs.py` are unchanged in substance. Login, JWT and the tenant record are
prerequisites for scoping and for the audit chain, not features of a removed capability.
