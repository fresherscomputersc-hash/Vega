# State

## Project
VEGA — airspace exercise review (AADC Defence Innovation Challenge 2026, PS-1).

## Position
All three phases complete at git commit `9e5bf1c`, working tree clean. The product is the
PS-1 capability end to end: import a recorded airspace exercise, replay it at any instant,
record findings that cite the stored observation, approve them, and compile a report that
states how much of itself resolves to stored rows.

## Decisions locked
- **Full PS-1 restructure.** Backend cut to auth / exercises / reviews / audit / admin.
- **Exportable reviewed report**, not screen-only.
- **Design: night-ops instrument, keep gold.** VEGA's amber accent survives on a near-black
  surface ladder with hairline borders — Linear's discipline, not Linear's lavender.
- **Replay stays a pure function** of stored rows plus a timestamp.
- **Traceability is computed at read time, never stored.** A partially traceable statement is
  not traceable: approval refuses if *any* citation fails to resolve.
- **Four surfaces only**: Exercises, Reviews, Audit, plus Administration for privileged roles.

## Invariants that must survive
- Tenant scoping on every query (`policy.scope_query` / explicit org filter).
- The hash-chained audit log (`deps.audit`, `verify_audit_chain`).
- `_utc()` on every datetime comparison (SQLite returns naive, Postgres aware).
- Gap detection is cadence-relative (`delta > cadence * 1.5`).
- Callback ref for map init, never a `[]` effect.
- `Badge` children joined via `React.Children.toArray(...).join('')`, never `String()`.
- Replay page keeps: `setMapHost` callback ref, 220 ms debounce + `keepPreviousData`,
  `framedFor` ref, no client-side `at` clamp.

## Verified
- `python -m pytest -q` — 49 passed.
- `npx tsc --noEmit` — clean. `npm run build` — clean, 90 modules, no echarts.
- `node e2e/smoke.mjs` — 39/39, run twice against the same DB (suite is re-runnable).
- `docs/PS1_COVERAGE.md` rewritten against this build.

## Open
- **KI-26**: the suite has not been run against PostgreSQL 17. Run with
  `GOTHAM_TEST_DB_URL=postgresql://… python -m pytest` from `backend/`, then
  `alembic upgrade head` against the same URL.
- **No frontend unit tests.** The interface is covered by typecheck, build and the 39 browser
  checks only.
- `backend/gotham.pre-cut.db.bak` is the old pre-cut database, kept as a local backup and now
  gitignored. Safe to delete.
