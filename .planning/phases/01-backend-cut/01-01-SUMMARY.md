---
phase: 01-backend-cut
plan: 01
status: complete
completed: 2026-11-27
---

# 01-01 SUMMARY — data layer cut

## What changed

`models.py` now declares exactly eight tables: `organizations`, `users`, `audit_events`,
`exercises`, `tracks`, `observations`, `reviews`, `findings`. Verified by importing
`Base.metadata.tables` and printing the sorted set.

Renames that carry meaning rather than churn:
- `Scenario` → `Exercise` (`scenarios` → `exercises`)
- `Case` → `Review` (`cases` → `reviews`)
- `Track.scenario_id` → `Track.exercise_id`, `Finding.case_id` → `Finding.review_id`
- `Review` gained `exercise_id` so a review names the recording it reviews

Deleted: `Dataset`, `Connector`, `ConnectorJob`, `Document`, `Entity`, `Relationship`,
`Notification`, `AIConversation`. Also removed the `Organization.datasets` and
`Organization.entities` relationships — they pointed at deleted tables and would raise at
mapper configuration.

`Finding` gained `reviewed_by` and `reviewed_at`, because a reviewer decision that is not
attributed is not a review.

`schemas.py` reduced to auth, org, review and finding payloads. All entity/dataset/AI/impact
schemas removed.

`services/` reduced to a single module. `scenarios.py` became `exercises.py`, with every
public function renamed (`ingest_exercise`, `replay_state`, `exercise_summary`,
`exercise_timeline`, `track_timeline`, `exercise_bounds`) and a new `citation_rows` used by
the report.

## Why

Dead models are the mechanism by which a refocus becomes an add-on. A table nothing serves
is still a table someone has to migrate, secure and explain.

## Verification

- `sorted(Base.metadata.tables)` → the eight names above
- `backend/app/services/` contains only `exercises.py` and `__init__.py`

## Note for later plans

`citation_rows` resolves `observation`, `track` and `exercise` citations and returns both
`resolved` and `unresolved`. It filters by `organization_id` on every branch, so a citation
from another tenant cannot resolve. This is the function the report relies on.
