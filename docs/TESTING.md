# Testing

## Current run — 2026-11-27

| Command | Result |
|---|---|
| `cd backend && python -m pytest -q` | **49 passed** (SQLite) |
| `cd frontend && npx tsc --noEmit` | clean |
| `cd frontend && npm run build` | clean — 90 modules, no `echarts` in the bundle |
| `cd frontend && node e2e/smoke.mjs` | **39/39 checks**, 0 console errors, 0 unexpected 4xx/5xx |

The browser suite was run **twice against the same database** to prove it is re-runnable. Findings
are append-only, so a naive suite would try to approve a finding a previous run had already
decided; each run now writes a statement tagged with its own run id and approves that one.

**Not re-run: the PostgreSQL leg.** No Postgres instance was available in this environment, so the
49-test figure is SQLite only. Recorded as KI-26 rather than carried forward as if it had been
done.

---

## 1. Backend suite — 49 tests

### `tests/test_exercises.py` — 13 tests

The PS-1 core: import, replay, gaps, tenancy, audit.

| Test | What it pins |
|---|---|
| `test_import_reports_counts_and_provenance` | Rows supplied / accepted / rejected, track count and window are returned, not guessed |
| `test_replay_is_deterministic_for_same_instant` | The same instant produces a byte-identical picture — the property the whole review rests on |
| `test_replay_flags_stale_and_not_yet_seen` | Tracks past `stale_after_s` are `stale`; tracks with no fix yet are `not_yet_seen` |
| `test_track_timeline_reports_recorded_gap` | A recorded hole is reported as a gap, not interpolated across |
| `test_supplied_label_is_never_inferred` | `platform_class` is echoed as supplied; a missing label stays `unknown`. Fails if inference is ever added |
| `test_bad_rows_are_reported_not_dropped` | Malformed rows come back with line number and reason |
| `test_unusable_file_is_rejected_cleanly` | A wholly unusable file is a 400, not a 500 |
| `test_replay_rejects_invalid_timestamp` | Non-ISO `at` is refused |
| `test_cross_tenant_cannot_read_exercise` | 404, not 403 — existence is not disclosed |
| `test_import_and_replay_are_audited` | Both write to the hash-chained log |
| `test_timeline_exposes_coverage_offsets` | Per-track tick offsets, for drawing holes |
| `test_seeded_exercise_is_available_for_demo` | `EX-ALPHA` exists after seed |
| `test_seeded_exercise_demonstrates_an_internal_gap` | The seeded 135 s hole is really there |

### `tests/test_report.py` — 11 tests

The evidence gate and the report.

| Test | What it pins |
|---|---|
| `test_only_approved_statements_enter_the_report` | Pending and rejected findings stay out |
| `test_statement_carries_the_verbatim_stored_row` | The cited row's fields are printed, not summarised |
| `test_traceability_arithmetic_for_a_fully_cited_report` | n of n, 100% |
| `test_partial_traceability_is_reported_not_hidden` | A partially resolving statement is *untraceable*, and the report says so |
| `test_another_tenant_gets_404_from_the_report` | Tenant scoping reaches the report |
| `test_empty_review_reports_a_full_share_not_a_zero` | An empty review is not a 0% failure |
| `test_markdown_carries_the_share_and_the_statement` | The `.md` export carries the same figures |
| `test_analyst_may_not_preview_undecided_statements` | Undecided statements are not leaked to a non-reviewer |
| `test_seeded_review_compiles` | The seeded review compiles end to end |
| `test_a_review_cannot_close_around_an_undecided_assertion` | The close gate |
| `test_analyst_cannot_change_review_status` | Role gate on the status transition |

### `tests/test_security.py` — 12 tests

| Test | What it pins |
|---|---|
| `test_every_product_endpoint_requires_a_token` | No anonymous access |
| `test_invalid_token_is_rejected` | Forged tokens refused |
| `test_cross_tenant_cannot_read_exercise` | Tenant isolation |
| `test_audit_chain_verifies` | The hash chain validates |
| `test_concurrent_audit_appends_keep_chain_intact` | Parallel audited GETs cannot duplicate seq or break the chain |
| `test_audit_list_is_tenant_scoped` | The audit log is scoped too |
| `test_finding_cannot_cite_another_tenants_observation` | A citation cannot reach across tenants |
| `test_uncited_conclusion_is_refused` | An assertion with no citation is refused |
| `test_unknown_citation_kind_is_refused` | Only `exercise` / `observation` / `track` |
| `test_approval_requires_a_resolvable_citation` | Approval refuses a citation that does not resolve |
| `test_cited_finding_can_be_approved_and_carries_its_rows` | The happy path returns the rows |
| `test_bare_string_citation_is_read_as_an_observation` | Legacy string citations still mean an observation |
| `test_seeded_review_exists_and_its_citation_resolves` | The seed is internally consistent |

### `tests/test_migrations.py` — 5 tests

Runs the real `alembic upgrade head` against a throwaway database.

| Test | What it pins |
|---|---|
| `test_migration_creates_the_product_tables` | The eight tables exist |
| `test_migration_creates_nothing_else` | The removed capabilities' tables are **absent** — a table no endpoint serves is the clearest evidence the product is still the old one |
| `test_migrated_schema_matches_the_models` | A model column with no migration fails here |
| `test_replay_queries_run_on_a_migrated_database` | The replay query works on the migrated schema, not just the `create_all` one |
| `test_migration_downgrades_cleanly` | Round-trip |

### `tests/test_route_matrix.py` — 1 parametrised test

Every parameterless GET in the OpenAPI schema is called with an analyst identity and must return
non-5xx. Generated from the schema, so a newly registered endpoint is covered the moment it exists.

---

## 2. Test design

- **Fixtures**: `conftest.py` points `DATABASE_URL` at a temp directory per session, builds the
  schema, seeds it, and exposes role-based tokens (analyst, reviewer, admin, other-tenant analyst).
- **Isolation**: tests never touch the development database.
- **Negative-first**: most assertions are about refusal — 401/403/404/400 — because the product's
  value is bounded by what it refuses to do. An uncited assertion, a cross-tenant citation and a
  close around an undecided finding are all asserted as refusals.

---

## 3. Browser end-to-end — 39 checks

`frontend/e2e/smoke.mjs` (Playwright + headless Chromium) drives the real application against a
running stack and rehearses the one story the product tells:

```
sign in → replay → scrub four positions → no false zero → TRK-C gap →
record a finding from replay → reviews → reviewer approves in a second context →
report traceability → print media → authenticated .md export → audit chain verify → sign out
```

```bash
cd frontend && node e2e/smoke.mjs      # 39/39
```

Assertions are on DOM text and counts, never on pixels.

**Counts asserted against seeded ground truth.** `EX-ALPHA` is a 405 s window with a 30 s median
cadence; `TRK-A` reports 0–330 s, `TRK-B` stops after 180 s, `TRK-C` has a 135 s hole between
135 s and 270 s. The four scrub positions therefore yield `1/0/2`, `3/0/0`, `2/1/0`, `1/2/0`.
These were verified independently against the API before the browser run, not copied from a
previous pass.

**Two checks found real defects, which is why they stay:**

1. *Console-error and failed-request checks* found a MapLibre worker 404 — a blank map with no
   other symptom.
2. *The count assertions* found that `Badge` rendered `"1, reporting"`: `String()` on React's
   children array inserts commas. Every count chip in the product was wrong, and the typecheck
   could not see it.

Screenshots from the run are written to `frontend/e2e/screenshots/`. A 401/403 from a
role-restricted surface is expected product behaviour and is classified as such, not suppressed.

---

## 4. Not yet covered (honest gaps)

- **PostgreSQL.** The suite has not been re-run against Postgres since the schema was rewritten.
  Command is ready: `GOTHAM_TEST_DB_URL="postgresql+psycopg://…" python -m pytest -q` — KI-26.
- **Frontend unit/component tests.** No component-test framework is installed. The interface is
  covered by typecheck, production build and 39 browser checks only.
- **Concurrency and load.** Single-client only; no benchmark at feed scale.
- **Accessibility audit** with assistive technology.
- **Fault injection** on the database.

---

## 5. Reproducing

```bash
cd backend
python -m alembic upgrade head            # 8 tables
python -m pytest -q                       # 49 passed

cd ../frontend
npm run typecheck
npm run build
node e2e/smoke.mjs                        # requires the API on :8000
```
