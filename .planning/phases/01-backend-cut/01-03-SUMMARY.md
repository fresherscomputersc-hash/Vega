---
phase: 01-backend-cut
plan: 03
status: complete
completed: 2026-11-27
---

# 01-03 SUMMARY — seed, migration chain, test suite

## Seed

`seed.py` rebuilt. It creates two tenants, four working accounts (plus four call-sign aliases
so existing logins keep working), one exercise and one review.

The exercise is unchanged in substance from the previous seed, because the gap semantics were
already correct and are asserted by tests. `EX-ALPHA` still has:
- **TRK-A** 12 fixes at 30 s, steady, `max_gap_s == 0.0`
- **TRK-B** 5 fixes, then silence for the tail of the recording
- **TRK-C** 8 fixes at 45 s cadence with indices 2 and 3 skipped, producing a genuine
  135 s internal gap
- window 405 s, 23 observations, `stale_after_s` 45

Removed: every entity, dataset, document, relationship, connector and notification.

New: `_seed_review` creates "EX-ALPHA review — coastal approach" with two findings —
one `evidence` finding citing three real TRK-C observation ids, and one `assumption` titled
"TRK-B silence at the tail may be a sensor handover" with no citation. The second exists on
purpose: it shows a reviewer what a statement without evidence looks like, and the approval
gate refuses it.

## Migration chain

Collapsed. The previous eight revisions built entity resolution, connectors, spatial and
trigram indexes. Rather than layer a destructive migration on a schema nobody should deploy,
the chain now starts at `a1c4e7b92f30_initial_schema.py` and creates exactly the eight tables.

The composite `ix_observations_track_observed_at` index is created explicitly with columns in
the order `(track_id, observed_at)`. Replay depends on it, and a test asserts the exact name
and order.

Verified round trip on a throwaway SQLite file:
```
upgrade head  → 8 tables + alembic_version
downgrade base → only alembic_version
upgrade head  → clean again
```

## Tests

Deleted, because each exercised a removed endpoint: `test_abac_and_resolution.py`,
`test_data_and_graph.py`, `test_impact.py`, `test_infra.py`. Also deleted the load scripts
(`bench.py`, `bench_scale.py`, `eval_ai.py`, `scale.py`) — they targeted `/entities`, `/search`,
`/geo` and `/ai`.

`test_scenarios.py` retargeted to `/api/v1/exercises` and the `exercise` payload key. All
twelve behavioural tests kept.

`test_security.py` rewritten as twelve PS-1 tests of the three properties a reviewer is asked
to trust:
1. Every product endpoint requires a token; an invalid token is 401.
2. A finding cannot cite another tenant's observation (400, "could not be resolved").
3. An uncited conclusion is refused; an unknown citation kind is refused.
4. Approval of an `evidence` finding whose citations no longer resolve is refused.
5. A bare string citation is canonicalised to `{"kind": "observation", "id": ...}`.
6. The seeded review's cited finding resolves.

`test_migrations.py` extended with `test_migration_creates_nothing_else` and
`test_migration_downgrades_cleanly`. The first asserts the removed tables are absent — a
schema-level guard that the old product has actually gone.

## Result

```
38 passed
```

## Correction made mid-plan

`exercise_summary` originally reused the loop variable `t` for both the track and the
timestamp list (`times = [_utc(t) for t in times]`), shadowing the track object. Renamed the
inner variable to `x`. It happened to work because the track was not read after that line,
but it was a latent bug.
