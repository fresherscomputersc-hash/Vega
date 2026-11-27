# PS-1 coverage: adversary air-threat analysis

**Problem Statement 1, AADC Defence Innovation Challenge 2026.**
Last reviewed: 2026-11-27, against the code in this repository and its test suite.

This document exists to answer one question honestly: *what of PS-1 does this build actually do,
and what does it not do?* Every "demonstrated" row names something you can run or read in this
repo. Nothing is marked demonstrated on the strength of intent.

---

## What was built

One capability: **airspace exercise replay and after-action review**.

An exercise file (one row per position report) is imported, validated, and stored as timestamped
observations. The replay screen reconstructs the picture at any instant of the recording and shows
each track as `reporting`, `stale`, or `not yet seen`. Findings are recorded from that same screen,
each one citing the stored observation on display, and a reviewer approves them. The approved
statements compile into a report that states, for itself, how much of itself resolves back to
stored rows.

Two constraints shape everything else:

1. **Replay is a pure function of stored rows plus a timestamp.** The same instant always produces
   the same picture, which is what makes a review reproducible and defensible after the fact.
   `test_replay_is_deterministic_for_same_instant` asserts it.
2. **A statement that cites nothing is not evidence.** A finding of kind `evidence` or `conclusion`
   cannot be approved unless every citation it makes resolves to a row that exists, in this tenant,
   at the moment of approval. `test_approval_requires_a_resolvable_citation` asserts it.

---

## Coverage against the brief

| § | Requirement | Status | What exists / what is missing |
|---|---|---|---|
| 6.1 | Automatic classification of air tracks | **Not covered** | No classifier is implemented. `platform_class` is a *supplied* label read from the exercise file and echoed with `label_source: "provided"`. A track with no label stays `unknown`. `test_supplied_label_is_never_inferred` fails if anyone later adds inference, which is the intended tripwire. |
| 6.2 | Ingest and normalise multi-source track data | **Demonstrated** | CSV and JSON import with column aliases, ISO-8601 parsing, coordinate range validation, per-row error reporting. Bad rows are returned with line number and reason, never silently dropped — `app/services/exercises.py:normalise_rows`, `test_bad_rows_are_reported_not_dropped`. Import is available on the replay screen (`POST /api/v1/exercises`, multipart). |
| 6.3 | Reconstruct the air picture at a chosen time | **Demonstrated** | `GET /api/v1/exercises/{id}/replay?at=…` returns each track's most recent observation at or before that instant, clamped to the recorded window so replay cannot run past the data. Map, scrubber and play/pause in the Exercises screen. |
| 6.3 | Show data gaps rather than hide them | **Demonstrated** | Tracks older than `stale_after_s` are flagged `stale` with `age_s`; tracks with no fix yet are `not_yet_seen`; per-track gaps are listed; the timeline endpoint returns per-track tick offsets so the coverage strip can draw missing stretches as empty. A gap is defined relative to the exercise's own median reporting cadence (an interval more than 1.5× typical), so a track reporting steadily every 30 s is never presented as having a gap. No interpolation anywhere. |
| 6.4 | Trajectory prediction | **Not covered** | Deliberately absent. Replay shows where a track *was recorded*, never where it is going. The stale-track display states the position shown is the last recorded one. |
| 6.5 | Countermeasure / engagement recommendation | **Not covered** | Deliberately absent. Out of scope for a review tool and inappropriate to fake. The compiled report says so in its own text: "it makes no claim about intent and offers no engagement recommendation." |
| 7 | Live operational feed | **Not covered** | Import is a file upload; there is no streaming connector, no radar or ADS-B interface, no live clock. Every exercise and observation is stored with `is_synthetic: true` and the interface labels the data `synthetic`. |
| 8 | Analyst review workflow with evidence | **Demonstrated** | Findings carry typed kinds (`evidence` / `assumption` / `hypothesis` / `conclusion`) and a reviewer decision (`approved` / `rejected` / `needs_revision`). The evidence gate refuses an assertion that cites nothing or cites a row that does not resolve — `test_uncited_conclusion_is_refused`, `test_approval_requires_a_resolvable_citation`. A review cannot be closed while an assertion is still undecided: `test_a_review_cannot_close_around_an_undecided_assertion`. |
| 9 | Traceability from conclusion to source record | **Demonstrated (within the exercise)** | A citation is a typed pointer — `{kind: observation\|track\|exercise, id}` — resolved at read time through `citation_rows()`, the same function the evidence gate uses. The report prints each resolved row verbatim (observed_at, position, altitude, speed, sensor) beneath the statement that cited it, and lists any unresolved citation under that statement rather than dropping it. Exercise `provenance` records rows supplied/accepted/rejected and the recording window. Each observation stores its source row in `observations.raw`. |
| 10 | Tenant isolation and classification control | **Demonstrated** | Exercise endpoints use the platform's `scope_query` (tenant + classification rank). Cross-tenant reads return 404, not 403, so existence is not disclosed — `test_cross_tenant_cannot_read_exercise`. A finding cannot cite another tenant's observation — `test_finding_cannot_cite_another_tenants_observation`. |
| 10 | Tamper-evident audit | **Demonstrated** | Imports, failed imports, replays, findings, reviewer decisions, review status changes, report reads and exports all write to the hash-chained log (`exercise.import`, `exercise.import_failed`, `exercise.replay`, `finding.create`, `finding.review`, `review.status`, `review.report`, `review.report.export`). `GET /api/v1/audit/verify` walks the chain; the Audit screen renders both outcomes. `test_import_and_replay_are_audited`, `test_audit_chain_verifies`. |
| 11 | Deployment to a service environment | **Partial** | Runs locally on SQLite and is exercised by the suite. The schema is one Alembic revision (`a1c4e7b92f30`) that creates the eight product tables; `tests/test_migrations.py` checks it creates those and nothing else, matches the models, supports the replay queries, and downgrades cleanly. PostgreSQL compatibility is inherited from the platform but has **not** been run in this pass (KI-26). No container run. |

---

## What an evaluator can do in five minutes

1. `cd backend && python -m pytest -q` — 49 tests. The PS-1 core is
   `tests/test_exercises.py` (13 tests: import, determinism, staleness, gaps, tenancy, malformed
   rows, audit) and `tests/test_report.py` (11 tests: approval gate, traceability arithmetic,
   excluded statements, markdown export, close gate).
2. Start the stack, sign in as `analyst@gotham-demo.in` (password `Gotham@2026`).
3. The seeded exercise `EX-ALPHA` is already loaded: a 405 s recording with three tracks — one that
   reports cleanly throughout, one that stops reporting at its tail, and one with a **135 s hole in
   the middle of its own track**.
4. Scrub the timeline. Watch the counts move `1/0/2` → `3/0/0` → `2/1/0` → `1/2/0`
   (reporting / stale / not yet seen). `TRK-C` goes stale *inside its own gap* rather than being
   interpolated across it.
5. Click a track to see its recorded fixes, select one, and record a finding. The citation is
   pinned to the fix on screen — `citing TRK-C · 09:04:15Z · …` — before you submit.
6. Sign in as `reviewer@gotham-demo.in`, open the review, approve the cited finding. Try approving
   the assumption: it has no citation, so the gate refuses and says why.
7. Open the report. It states `Traceability: n of n statements resolve to stored rows (100%)`, names
   the findings still pending as excluded rather than silently omitting them, and prints with its
   citation tables (`.md` export is authenticated, not a public link).

---

## Honest limitations

- **Not a live system.** Nothing here consumes a live feed, and nothing is certified for operational
  use. The brief's live-operations requirement (§7) is untouched.
- **No prediction, no classification, no engagement logic.** These are the three things a reviewer
  would most likely assume a "threat analysis" tool does. This build does none of them, and the
  interface says so rather than implying otherwise.
- **Labels are training annotations.** A supplied `platform_class` reflects what the exercise file
  said, not an assessment by this software.
- **Provenance stops at the row, not the line.** The import *report* tells you which line was
  rejected and why, but the accepted observation stores the row's fields, not its line number in
  the source file. Re-deriving a line number after the fact would mean re-reading the original
  file, which the build does not keep.
- **One recording format family.** Timestamped position reports. Track fragments from heterogeneous
  sensors would need per-source adapters that do not exist yet.
- **Single-node scale.** Tested on exercise-sized files (hundreds to low thousands of rows) with a
  200,000-row import cap and a 25 MB file cap. No streaming ingestion, no partitioning, no
  benchmark at feed scale.
- **Frontend has no unit tests.** The interface is covered by typecheck, production build and 39
  browser checks in `frontend/e2e/smoke.mjs` (the replay scrub positions, the in-gap stale state,
  the track-gap panel, finding capture, the reviewer gate, report traceability, print media, the
  authenticated markdown export and the audit chain), but there is no component-test framework in
  the frontend.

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
