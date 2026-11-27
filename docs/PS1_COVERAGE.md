# PS-1 coverage: adversary air-threat analysis

**Problem Statement 1, AADC Defence Innovation Challenge 2026.**
Last reviewed: 2026-11-27, against the code in this repository and its test suite.

This document exists to answer one question honestly: *what of PS-1 does this build actually do,
and what does it not do?* Every "demonstrated" row names something you can run or read in this repo.
Nothing is marked demonstrated on the strength of intent.

---

## What was built

One capability: **airspace exercise replay and after-action review**.

An exercise file (one row per position report) is imported, validated, and stored as timestamped
observations. The replay screen reconstructs the picture at any instant of the recording and shows
each track as `reporting`, `stale`, or `not yet seen`. Findings can then be recorded against the
existing reviewed-case workflow, with the exercise as the evidence reference.

The design constraint that shapes everything else: **replay is a pure function of stored rows plus a
timestamp.** The same instant always produces the same picture, which is what makes a review
reproducible and defensible after the fact. A test asserts this byte-for-byte
(`test_replay_is_deterministic_for_same_instant`).

---

## Coverage against the brief

| § | Requirement | Status | What exists / what is missing |
|---|---|---|---|
| 6.1 | Automatic classification of air tracks | **Not covered** | No classifier is implemented. `platform_class` is a *supplied* label read from the exercise file and echoed with `label_source: "provided"`. A track with no label stays `unknown`. `test_supplied_label_is_never_inferred` fails if anyone later adds inference, which is the intended tripwire. |
| 6.2 | Ingest and normalise multi-source track data | **Demonstrated** | CSV and JSON import with column aliases, ISO-8601 parsing, coordinate range validation, per-row error reporting. Bad rows are returned with line number and reason, never silently dropped. See `app/services/scenarios.py` and `test_bad_rows_are_reported_not_dropped`. |
| 6.3 | Reconstruct the air picture at a chosen time | **Demonstrated** | `GET /scenarios/{id}/replay?at=…` returns each track's most recent observation at or before that instant. Clamped to the recorded window so replay cannot run past the data. Map + scrubber + play/pause in `/replay`. |
| 6.3 | Show data gaps rather than hide them | **Demonstrated** | Tracks older than `stale_after_s` are flagged `stale` with `age_s`; tracks with no fix yet are `not_yet_seen`; per-track gaps are listed; the coverage strip draws missing stretches as empty. A gap is defined relative to the exercise's own median reporting cadence (an interval more than 1.5× typical), so a track reporting steadily every 30s is never presented as having a gap. No interpolation anywhere. |
| 6.4 | Trajectory prediction | **Not covered** | Deliberately absent. Replay shows where a track *was recorded*, never where it is going. The stale-track banner states the position shown is the last recorded one. |
| 6.5 | Countermeasure / engagement recommendation | **Not covered** | Deliberately absent. Out of scope for a review tool and inappropriate to fake. |
| 7 | Live operational feed | **Not covered** | Import is a file upload; there is no streaming connector, no radar or ADS-B interface, no live clock. Every scenario is marked `is_synthetic: true`. |
| 8 | Analyst review workflow with evidence | **Demonstrated** | Findings attach to the existing case workflow with typed kinds (evidence/assumption/hypothesis/conclusion) and reviewer approve/reject. Evidence-ref enforcement already existed and is reused, not duplicated. |
| 9 | Traceability from conclusion to source record | **Demonstrated (within the exercise)** | Every observation stores its source file, line number, and raw row in `observations.raw`; scenario provenance records rows supplied/accepted/rejected and the recording window. |
| 10 | Tenant isolation and classification control | **Demonstrated** | Scenario endpoints use the platform's `scope_query` (tenant + classification rank). Cross-tenant reads return 404, not 403, so existence is not disclosed — `test_cross_tenant_cannot_read_scenario`. |
| 10 | Tamper-evident audit | **Demonstrated** | Imports, failed imports and replays write to the existing hash-chained audit log — `test_import_and_replay_are_audited`, verifiable via `GET /audit/verify`. |
| 11 | Deployment to a service environment | **Partial** | Runs locally on SQLite and is exercised by the suite. The scenario tables now have an Alembic revision (`3f6c2a9d81b4`) that creates them, verified by running `alembic upgrade head` and by `tests/test_migrations.py`. PostgreSQL compatibility is inherited from the platform but has **not** been run in this pass (KI-26). No container run. |

---

## What an evaluator can do in five minutes

1. `cd backend && python -m pytest tests/test_scenarios.py -q` — 13 tests covering import,
   determinism, staleness, gaps, tenancy, malformed rows and audit.
2. Start the API and console, sign in as `analyst@gotham-demo.in`, open **Replay**.
3. The seeded exercise `EX-ALPHA` is already there: three tracks, one that stops reporting
   mid-exercise, one that misses fixes *in the middle of its own track* (see the 135s irregular
   interval on `TRK-C`), and one with no supplied label.
4. Scrub the timeline. Watch `TRK-B` turn `stale`, and `TRK-C` appear only after it first reports.
5. Import `docs/samples/exercise_alpha.csv` or `exercise_bravo.json` to see the import report,
   including any rejected rows.
6. Open **Investigations** and record a finding citing the exercise.

---

## Honest limitations

- **Not a live system.** Nothing here consumes a live feed, and nothing is certified for operational
  use. The brief's live-operations requirement (§7) is untouched.
- **No prediction, no classification, no engagement logic.** These are the three things a reviewer
  would most likely assume a "threat analysis" tool does. This build does none of them, and the
  interface says so rather than implying otherwise.
- **Labels are training annotations.** A supplied `platform_class` reflects what the exercise file
  said, not an assessment by this software.
- **One recording format family.** Timestamped position reports. Track fragments from heterogeneous
  sensors would need per-source adapters that do not exist yet.
- **Single-node scale.** Tested on exercise-sized files (hundreds to low thousands of rows) with a
  200,000-row import cap. No streaming ingestion, no partitioning, no benchmark at feed scale.
- **Frontend has no component tests.** The replay screen is covered by typecheck, production build
  and 24 browser checks in `frontend/e2e/smoke.mjs` (which now exercise the replay scrubber, the
  in-gap stale state and the track-gap panel), but there is no unit test framework in the frontend.

---

## Why this scope, for a startup

The commercial claim is narrow and checkable: *an airspace incident review that produces a defensible
report faster than a spreadsheet and a phone call.* Two go/no-go metrics decide whether that claim
holds with a design partner:

1. **Time to a reviewed report** — from exercise file to a signed-off finding.
2. **Source traceability** — can every statement in that report be traced to a stored row?

Both are measurable in this build today. Trajectory prediction and automated threat classification
are separate products with separate evidence requirements, and claiming them without a validated
model would be the fastest way to lose the first customer's trust.
