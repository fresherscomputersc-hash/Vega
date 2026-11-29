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
| **6.2** | Clear visualisation of **threat manifestation with various scenarios** | **Partial — scenario library shipped** | `GET /scenarios` lists six archetypes (single-axis, multi-axis, swarm saturation, terrain-following CM, steep BM, deceptive). `POST /scenarios/preview` generates deterministic synthetic rows; `POST /scenarios/materialise` imports them as a normal exercise through the existing ingest path, so replay, classification, analysis, findings and review all operate on the same manifestation. The UI exposes library, preview and training-exercise creation. No dedicated scenario comparison view or multi-scenario overlay yet. |
| **6.3** | Structured **qualitative and quantitative analysis** | **Partial — quantitative engine shipped** | `GET /exercises/{id}/analysis` computes distance to reference point, closest point of approach (CPA), time-to-CPA, closing flag, altitude/speed envelopes, and a composite weighted risk score (0–100) with inspectable components and level. Findings remain typed free text; no behaviour-pattern catalogue or report integration of risk yet. |
| **6.4** | **Intent and priority assessment with predictive trajectory modelling** | **Partial — baseline shipped** | The same endpoint returns linear ENU trajectory extrapolation with a growing uncertainty cone (`model: linear_enu_v1`), rule-derived intent hypotheses with supporting evidence, and tracks ranked by risk/intent/confidence. No manoeuvre model, no learned intent classifier, no AD-asset-based engagement windows yet. |
| **6.5** | **Decision-ready responses** to counter threats | **Partial — advisory planner shipped** | `GET /exercises/{id}/responses` ranks one option per priority track, matched to available AD assets and predicted engagement windows, with expected effectiveness and rationale. Each option names its cited observations and requires human authorisation; the API auditable and states "no assignment, firing, guidance or automated action". Rule-based matching only; no asset optimisation or TTP-specific playbooks yet. |
| **7** | Continuous near-real-time analysis; **live operations and training modes** | **Partial — training + push-driven live shipped** | Scenario materialisation gives a repeatable training mode. `POST /live/exercises` opens an empty live exercise; `POST /live/exercises/{id}/batch` appends observation batches through the §8 adapters, advancing a caller-supplied feed clock, and the shared replay/classify/analyse/coverage/TTP engine runs on the accumulated rows. `POST /live/exercises/{id}/stop` closes the feed. This is synthetic and push-driven: no socket, no external radar/ADS-B integration and no background thread, and every response states that boundary. |
| **8** | **Custom formats for ingestion of all enemy vectors** | **Partial — schema registry shipped** | CSV and JSON import with column aliases, ISO-8601 parsing, coordinate validation and per-row errors. `GET /adapters` exposes a six-entry registry: `generic`, `radar` (lat/lon or range+bearing), `adsb`, `uav_telemetry`, `missile_warning` and `swarm_report`. Each adapter normalises into the canonical observation model with source line numbers preserved, and the UI exposes a source-vector selector. Adapters never infer a class. No live streaming sources or automatic source detection yet. |
| **9** | High **reliability and consistency** in classification, prioritisation and analysis | **Partial — measured harness shipped** | `GET /eval/reliability` runs a versioned regression corpus (`corpus_v1`, seven cases covering all seven classes, with swarm asserted through the ranking) through the live scorer and reports per-case outcome, accuracy and margin. It also proves determinism (same input scored twice is identical) and prioritisation consistency (risk rises as CPA closes, closing outranks non-closing, ballistic outranks drone at equal geometry, level bands are monotone). Every report names its corpus version and method versions. Accuracy measures agreement with the documented rule signatures, not field performance; there is still no calibrated evaluation against real labelled tracks. |
| **10** | Effective visualisation of air threat manifestation for dynamic situational understanding | **Partial** | Map, scrubber, state counts, per-track coverage strip and gap disclosure, plus classification, analysis, prediction, coverage and response overlays. Scenario archetypes generate synthetic manifestations; no dedicated multi-scenario comparison view yet. |
| **11** | Visualisation of **air defence coverage, assets and engagement zones** | **Partial — shipped** | `ad_assets` table, asset registration API, and `GET /coverage` compute per-asset radius/altitude envelope and which predicted tracks enter it with time windows. The replay map draws coverage circles and a decision panel shows the resulting options. Two synthetic assets are seeded. No terrain masking, real order-of-battle import or 3D altitude envelope yet. |
| **12** | **Auditability and traceability** of assessments and recommendations | **Strong (within the exercise)** | Typed citations resolve at read time via `citation_rows()`; the report prints resolved rows verbatim and computes its traceability share. Hash-chained audit covers imports, replays, findings, decisions, report reads/exports. `GET /audit/verify` walks the chain. Tenant + clearance scoping at the query layer; cross-tenant reads return 404. |
| **13** | Compatibility with existing **AD processes and TTPs** | **Partial — open TTP mapping shipped** | `GET /ttps` exposes a seven-entry, open exercise-grade catalogue with named tactics, AD process phases (detect → identify → prioritise → respond → review) and human-authorised playbooks. `GET /exercises/{id}/ttp` maps each analysed track to the tactics its signals support, with evidence ids. Ids can be rebound to an organisation's own TTP register. No classified doctrine, no bidirectional import of an external TTP register, and no formal process conformance certification. |

**Summary:** 1 area strong (§12), 12 partial (§6.1–6.5, §7–11, §13). Every core §6 capability, the ingestion adapters, an open TTP mapping and a measured reliability harness now have shipped, deterministic, explainable baselines. Remaining: a real live feed connector (§7 full) and hardening/deployment gaps in KI. All prediction, response and playbook logic is advisory; no automated action.

---

## What an evaluator can do in five minutes

1. `cd backend && python -m pytest -q` — 110 tests; PS-1 spine is `test_exercises.py`, `test_report.py`, `test_classification.py`, `test_analysis.py`, `test_scenarios.py`, `test_defence.py`, `test_adapters.py`, `test_ttp.py`, `test_live.py` and `test_eval.py`. Concurrent audit appends are covered in `test_security.py`.
2. Start the stack, sign in as `analyst@gotham-demo.in` (`Gotham@2026`).
3. `EX-ALPHA` is preloaded: 405 s, 30 s cadence, three tracks — one clean, one with a silent tail, one with a 135 s mid-track hole.
4. Scrub: counts move `1/0/2` → `3/0/0` → `2/1/0` → `1/2/0`. `TRK-C` goes stale *inside its own gap*; nothing is interpolated.
5. Click a track, select a fix, record a finding — the citation is pinned to the fix on screen.
6. Sign in as `reviewer@gotham-demo.in`, approve the cited finding; try approving the uncited assumption — the gate refuses and says why.
7. Open the report: it states `Traceability: n of n statements resolve to stored rows (100%)`, names excluded pending findings, prints with citation tables. `.md` export is authenticated.

---

## Honest limitations

- **Live mode is push-driven and synthetic.** A live exercise accepts caller-supplied batches over HTTP; there is no socket, external sensor connector, background poller or wall-clock feed. The boundary is stated in every response.
- **Prediction and response are rule-based baselines.** Prediction extrapolates recent velocity with a widening uncertainty cone; it does not model a deliberate turn. Intent hypotheses are rule-derived readings of observable behaviour, not a trained classifier. Response options are advisory matching against asset envelopes, not an optimised allocation or TTP playbook.
- **Classification is a rule-based baseline.** It is explainable and deterministic, not a trained or calibrated model. It does not detect coordinated swarms from formation/coordination behaviour, only from reporting density. `platform_class` on a track is still the supplied file label; inference lives in the separate `classifications` table.
- **Provenance stops at the row, not the line.** Accepted observations store row fields, not the source line number; re-deriving it would require keeping the original file.
- **Import is still file-based.** Adapters normalise six source shapes, but selection is manual and there is no auto-detection or streaming source; see §7.
- **Single-node scale.** Exercise-sized files (hundreds to low thousands of rows), 200,000-row / 25 MB caps; no streaming ingestion, partitioning or feed-scale benchmark.
- **Frontend has no unit tests.** Covered by typecheck, production build and 39 browser checks in `frontend/e2e/smoke.mjs`, no component-test framework.
- **No PostgreSQL run** (KI-26), **Docker Compose never executed** (KI-14).

---

## Roadmap to close the gap

The shipped spine — deterministic replay, citation gating, reviewed reports, tenant scoping, hash-chained audit — plus rule-based baselines for every §6 capability is the substrate. Planned, in dependency order:

1. **§8** Auto-detection of source shape and additional adapters beyond the six shipped.
2. **§7** Real feed connector (socket/sensor) over the adapter layer, replacing the synthetic push-driven clock.
3. **§13** Rebind TTP ids to an organisation's own register and import/export playbooks; formal process conformance.
4. **§9** A calibrated evaluation against real labelled tracks; the shipped harness measures agreement with the rule signatures only.
5. **Hardening** PostgreSQL verification (KI-26), Docker Compose execution (KI-14), OIDC/SAML (KI-01), usable MFA (KI-27), token revocation (KI-05) and immutable audit export.

Both go/no-go metrics remain measurable today: **time to a reviewed report** and **source traceability** (target 100%). The analysis capabilities above are new products with their own evidence requirements; claiming them without validated models would cost the first customer's trust.
