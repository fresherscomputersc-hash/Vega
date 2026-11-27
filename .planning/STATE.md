# State

## Project
VEGA — airspace exercise review (AADC Defence Innovation Challenge 2026, PS-1).

## Position
Starting Phase 1. The repository is at git commit `3519a9c`, working tree clean, with a
213 MB filesystem backup outside the repo. `.planning/` created by this refocus.

## Decisions locked
- **Full PS-1 restructure.** Backend cut to auth / exercises / reviews / audit / admin.
- **Exportable reviewed report**, not screen-only.
- **Design: night-ops instrument, keep gold.** VEGA's amber accent survives on a near-black
  surface ladder with hairline borders — Linear's discipline, not Linear's lavender.
- **Replay stays a pure function** of stored rows plus a timestamp.

## Invariants that must survive
- Tenant scoping on every query (`policy.scope_query` / explicit org filter).
- The hash-chained audit log (`deps.audit`, `verify_audit_chain`).
- `_utc()` on every datetime comparison (SQLite returns naive, Postgres aware).
- Gap detection is cadence-relative (`delta > cadence * 1.5`).
- Callback ref for map init, never a `[]` effect.

## Open
- Phase 1 not started at the time this file was written.
