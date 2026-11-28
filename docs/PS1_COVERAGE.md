# PS-1 coverage: adversary air-threat analysis

**Problem Statement 1, AADC Defence Innovation Challenge 2026.**
Last reviewed: 2026-11-29, against the code in this repository and its test suite.

This document answers one question honestly: *what of PS-1 does this build actually do, and what does it not do?* The requirement numbers below match the problem statement as supplied (§6.1–6.5, §7–13). "Demonstrated" means something you can run or read in this repo; nothing is marked demonstrated on the strength of intent.

---

## What was built

One shipped capability: **airspace exercise import → replay → reviewed, traceable report**.

An exercise file (one row per position report) is imported, validated and stored as timestamped observations. The replay screen reconstructs the picture at any instant and shows each track as `reporting`, `stale`, or `not yet seen`. Findings cite the stored observation they rest on; a reviewer approves them; approved statements compile into a report that states how much of itself resolves back to stored rows.

Two invariants shape everything else:

1. **Replay is a pure function of stored rows plus a timestamp.** The same instant always produces the same picture (`test_replay_is_deterministic_for_same_instant`).
2. **A statement that cites nothing is not evidence.** An `evidence` or `conclusion` finding cannot be approved unless every citation resolves to a row that exists, in this tenant, at approval time (`test_approval_requires_a_resolvable_citation`).

---

## Coverage against the supplied problem statement

| § | Requirement (as supplied) | Status | What exists / what is missing |
|---|---|---|---|
| **6.1** | Multi-target automated **visualisation and classification** of fighters, UAVs/UCAVs, CMs, BMs, drones, swarms, from intel data input | **Partial — rule-based classification shipped** | Replay renders multiple tracks on a MapLibre canvas with reporting/stale/not-yet-seen states. A new explicit classify operation (`POST /exercises/{id}/classify`) extracts speed, altitude, turn rate, acceleration, climb rate and reporting density, scores all seven target classes, and stores an explainable assessment with confidence, ranking and cited observation ids (`classifications` table, audited as `exercise.classify`). Import still never infers — supplied labels remain supplied. Baseline scorer is rule-based (`rule_signature_v1`), not a trained model; no learned model eval yet and swarm detection relies on reporting density only. |
| **6.2** | Clear visualisation of **threat manifestation with various scenarios** | **Not covered** | One scrubber over one recording. No scenario library (multi-axis, saturation, terrain-following CM, steep BM, decoy), no animated threat-development view, no manifestation encoding. |
| **6.3** | Structured **qualitative and quantitative analysis** | **Not covered** | Findings are typed free text with a confidence field; the report computes only a traceability percentage. No risk levels, behaviour-pattern catalogue, CPA/time-to-impact metrics or quantitative threat scores. |
| **6.4** | **Intent and priority assessment with predictive trajectory modelling** | **Not covered** | Explicitly absent and stated in the UI: replay shows where a track was recorded, never where it is going. No state estimation, prediction cone, intent hypothesis or priority ranking. |
| **6.5** | **Decision-ready responses** to counter threats | **Not covered** | Explicitly absent and stated in the report: "it makes no claim about intent and offers no engagement recommendation." |
| **7** | Continuous near-real-time analysis; **live operations and training modes** | **Not covered** | Import is file upload only; there is no streaming connector, no radar/ADS-B interface, no live clock. All data is synthetic (`is_synthetic: true`). |
| **8** | **Custom formats for ingestion of all enemy vectors** | **Partial** | CSV and JSON import with column aliases, ISO-8601 parsing, coordinate validation, per-row error reporting with line numbers (`app/services/exercises.py:normalise_rows`). One format family only: timestamped position reports. No radar/UAV/missile/swarm adapters or schema registry. |
| **9** | High **reliability and consistency** in classification, prioritisation and analysis | **Partial** | Deterministic replay and the evidence gate give consistency to saved reviews. Classification is deterministic and its features/scores are pinned by tests (`test_features_and_scores_are_deterministic`), but there is no calibrated model evaluation harness and no prioritisation yet. |
| **10** | Effective visualisation of air threat manifestation for dynamic situational understanding | **Partial** | Map, scrubber, state counts, per-track coverage strip and gap disclosure. It is exercise playback, not threat manifestation. |
| **11** | Visualisation of **air defence coverage, assets and engagement zones** | **Not covered** | No AD asset or coverage-zone model, API or map layer exists. |
| **12** | **Auditability and traceability** of assessments and recommendations | **Strong (within the exercise)** | Typed citations resolve at read time via `citation_rows()`; the report prints resolved rows verbatim and computes its traceability share. Hash-chained audit covers imports, replays, findings, decisions, report reads/exports. `GET /audit/verify` walks the chain. Tenant + clearance scoping at the query layer; cross-tenant reads return 404. |
| **13** | Compatibility with existing **AD processes and TTPs** | **Not covered** | Generic review workflow; no TTP taxonomy or AD process mapping. |

**Summary:** 1 area strong (§12), 4 partial (§6.1 classification + visualisation, §8, §9, §10), 7 not covered. §6.1 classification is now a shipped, explainable baseline; the remaining core §6 capabilities (§6.2–6.5) are not delivered.

---

## What an evaluator can do in five minutes

1. `cd backend && python -m pytest -q` — 57 tests; PS-1 spine is `test_exercises.py`, `test_report.py` and `test_classification.py`.
2. Start the stack, sign in as `analyst@gotham-demo.in` (`Gotham@2026`).
3. `EX-ALPHA` is preloaded: 405 s, 30 s cadence, three tracks — one clean, one with a silent tail, one with a 135 s mid-track hole.
4. Scrub: counts move `1/0/2` → `3/0/0` → `2/1/0` → `1/2/0`. `TRK-C` goes stale *inside its own gap*; nothing is interpolated.
5. Click a track, select a fix, record a finding — the citation is pinned to the fix on screen.
6. Sign in as `reviewer@gotham-demo.in`, approve the cited finding; try approving the uncited assumption — the gate refuses and says why.
7. Open the report: it states `Traceability: n of n statements resolve to stored rows (100%)`, names excluded pending findings, prints with citation tables. `.md` export is authenticated.

---

## Honest limitations

- **Not a live system.** No feed connector; the brief's live-operations requirement (§7) is untouched.
- **No prediction, no intent, no engagement logic.** Replay shows where a track was recorded, never where it is going; the report offers no engagement recommendation.
- **Classification is a rule-based baseline.** It is explainable and deterministic, not a trained or calibrated model. It does not detect coordinated swarms from formation/coordination behaviour, only from reporting density. `platform_class` on a track is still the supplied file label; inference lives in the separate `classifications` table.
- **Provenance stops at the row, not the line.** Accepted observations store row fields, not the source line number; re-deriving it would require keeping the original file.
- **One recording format family.** Timestamped position reports; heterogeneous sensor fragments need adapters that do not exist yet.
- **Single-node scale.** Exercise-sized files (hundreds to low thousands of rows), 200,000-row / 25 MB caps; no streaming ingestion, partitioning or feed-scale benchmark.
- **Frontend has no unit tests.** Covered by typecheck, production build and 39 browser checks in `frontend/e2e/smoke.mjs`, no component-test framework.
- **No PostgreSQL run** (KI-26), **Docker Compose never executed** (KI-14).

---

## Roadmap to close the gap

The shipped spine — deterministic replay, citation gating, reviewed reports, tenant scoping, hash-chained audit — is the substrate. Planned, in dependency order:

1. **§6.1** Feature extraction + classification engine with confidence and explanation; change the tripwire test to assert provenance rather than forbid inference.
2. **§6.2** Threat-manifestation scenario library and encoded air picture.
3. **§6.3** Quantitative metrics + qualitative behaviour patterns + risk scoring.
4. **§6.4** State estimation, trajectory prediction, intent hypotheses, priority ranking.
5. **§6.5 / §11** Response options + AD coverage/assets/engagement zones.
6. **§7 / §8 / §13** Live adapter, training mode, per-vector format adapters, TTP mapping.
7. **§9 / §13** Reliability eval harness, PostgreSQL verification, deployment hardening (OIDC/SAML, usable MFA, immutable audit export).

Both go/no-go metrics remain measurable today: **time to a reviewed report** and **source traceability** (target 100%). The analysis capabilities above are new products with their own evidence requirements; claiming them without validated models would cost the first customer's trust.
