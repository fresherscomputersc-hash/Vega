# VEGA

**Adversary air-threat analysis for air defence.**
Multi-target visualisation and classification, threat-manifestation scenarios, structured qualitative and quantitative analysis, intent and priority assessment with predictive trajectory modelling, and decision-ready responses.

Built for **AADC Defence Innovation Challenge 2026 — Problem Statement 1**.

> **Read this before the demo.** VEGA is being built toward the full PS-1 capability set in phases. This README is the live status board: every capability is marked **Shipped**, **In build**, or **Planned**, and "Run today" states exactly what you can execute from a fresh clone. Do not present a Planned row as a working feature. The target product is described in full; the current build is stated honestly.

---

## Status at a glance — 29 Nov 2026

| Layer | PS-1 § | Status |
|---|---|---|
| Custom-format ingestion & normalisation (CSV/JSON, aliases, per-row errors) | 8 | ✅ **Shipped** |
| Per-vector adapters (radar, ADS-B, UAV telemetry, missile warning, swarm) | 8 | ✅ **Shipped (6-adapter registry)** |
| Deterministic multi-target replay with gap disclosure (no interpolation) | 6.1 (visualisation) | ✅ **Shipped** |
| Findings, evidence gate, reviewer workflow, traceable report | 12 | ✅ **Shipped** |
| Tenant + clearance scoping, hash-chained tamper-evident audit | 12 | ✅ **Shipped** |
| Automated classification: fighter / UAV / UCAV / CM / BM / drone / swarm | 6.1 | ✅ **Shipped (rule-based baseline)** |
| Threat-manifestation scenarios (multi-axis, saturation, terrain-following, steep BM) | 6.2 | ✅ **Shipped (6 archetypes, training mode)** |
| Structured qualitative + quantitative analysis and risk scoring | 6.3 | ✅ **Shipped (quantitative baseline)** |
| Intent assessment, priority ranking, trajectory prediction | 6.4 | ✅ **Shipped (rule/linear baseline)** |
| Decision-ready response options matched to available assets | 6.5 | ✅ **Shipped (advisory baseline)** |
| AD coverage, assets and engagement-zone visualisation | 11 | ✅ **Shipped (2D envelope)** |
| Training mode via scenario generation | 7 | ✅ **Shipped** |
| Live operations mode (push-driven synthetic batches) | 7 | ✅ **Shipped (no external feed)** |
| Reliability/regression eval harness for classification & analysis | 9 | ✅ **Shipped (corpus_v1)** |
| Open TTP mapping & AD process playbooks | 13 | ✅ **Shipped (open catalogue)** |
| Identity federation (OIDC/SAML), usable MFA, hardened deployment | 13 | 📋 **Planned** |

**What runs today:** import → replay → **classify tracks from recorded features** → **analyse risk, intent, priority and predicted tracks** → record a cited finding → reviewer approves → compile a report whose statements resolve to stored rows. Classification, risk and prediction are explicit, audited, deterministic rule-based baselines; trained models and manoeuvre-aware prediction are still planned. Everything else above is the specified target, not a claim of working code.

Legend: ✅ **Shipped** = in the repo, tested, runnable · 🚧 **In build** = code exists, not yet verified · 📋 **Planned** = specified, not implemented.

---

## The capability we are building toward

PS-1 asks for a software solution that enables continuous, near-real-time analysis and visualisation of adversary aerial threats. The complete target, mapped to the brief, is:

### 6.1 Multi-target automated visualisation and classification
Track every supplied vehicle in a common air picture and determine what it is. Target classes: **manned fighters**, **UAVs/UCAVs**, **cruise missiles** (terrain-following, low altitude), **ballistic missiles** (high velocity, steep trajectory), **drones**, and **coordinated swarms**. Classification must be derived from observed features — speed, altitude, heading change, acceleration, trajectory shape, formation/coordination — with a confidence score and an explanation, never a blind echo of a supplied label. Inference is stored with `label_source: "inferred"`; supplied labels are stored with `label_source: "provided"` and are never presented as a system determination.

### 6.2 Threat manifestation across scenarios
Visualise how a threat develops over time and space, not just where a point was recorded. Target scenario library: single-axis approach, multi-axis coordinated attack, swarm saturation, low-level terrain-following cruise-missile ingress, steep ballistic descent, and deceptive manoeuvre. Each scenario renders as an animated, scrubbable air picture with threat type, velocity, altitude band and formation structure encoded visually.

### 6.3 Structured qualitative and quantitative analysis
Every track carries both a qualitative assessment (behaviour pattern, observed tactics, confidence) and quantitative measures (velocity, acceleration, turn rate, altitude profile, closest point of approach, time to impact, timescale to defended area). Findings are typed (`evidence`, `assumption`, `hypothesis`, `conclusion`) and reviewed. Risk levels are computed from measurable features rather than asserted.

### 6.4 Intent and priority assessment with predictive trajectory modelling
Infer likely intent hypotheses (reconnaissance, strike, suppression, decoy, saturation) with the observations that support each one, and rank tracks by threat priority under dynamic conditions. Predict future positions and engagement windows using state estimation and extrapolation, with uncertainty shown explicitly — a cone, not a single false-precision line.

### 6.5 Decision-ready responses
For each prioritised threat, present response options matched to available air-defence assets: engagement window, recommended interceptor or countermeasure type, expected effectiveness, and the evidence behind the recommendation. The system advises; a human authorises. No automated consequential action.

### 7 Live operations and training modes
Two modes over one engine: **live** consumes a streaming feed; **training** replays recorded exercises and generates scenario variants for rehearsal.

### 8 Custom formats for all enemy vectors
An ingestion layer with per-source adapters and a schema registry, so radar tracks, ADS-B, UAV telemetry, missile warning and swarm reports can be normalised into one observation model. Malformed rows are reported with line number and reason, never silently dropped.

### 9 / 10 / 11 / 12 / 13 Supporting requirements
High reliability and consistency through deterministic processing and a measured regression harness (§9); effective threat visualisation for dynamic situational understanding (§10); visualisation of AD coverage, assets and engagement zones (§11); auditability and traceability of every assessment and recommendation (§12); and compatibility with existing AD processes and TTPs (§13).

---

## Architecture of the target product

```
  ingestion            analysis engine              visualisation
  ─────────            ───────────────              ─────────────
  CSV / JSON    →   normalise → classify      →   air picture (map)
  radar / ADS-B →   state estimate → predict   →   scenario playback
  telemetry     →   intent + priority          →   AD coverage & zones
  swarm reports →   response options           →   decision panel
                          │
                          ↓
              evidence gate → review → traceable report
                          │
                          ↓
              hash-chained audit / tenant + clearance scope
```

The spine already shipped — deterministic replay, evidence gating, review, traceable report, tenant scoping and audit — is the substrate the analysis engine plugs into. Every future assessment will cite the stored observations it rests on, so a recommendation can be traced back to a row.

---

## Run today (shipped capability)

### Start the API and console

```bash
# terminal 1 — API on :8000
cd backend
pip install -r requirements.txt
python -m alembic upgrade head
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# seeds EX-ALPHA automatically on first start

# terminal 2 — console on :5173
cd frontend
npm install
npm run dev
```

Single process: `cd frontend && npm run build && cd ../backend && python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`. API docs at `/api/docs`.

Demo sign-in (synthetic data, shared password `Gotham@2026`):

| Email | Role | Capability |
| --- | --- | --- |
| `analyst@gotham-demo.in` | Analyst | Import, replay, record findings |
| `reviewer@gotham-demo.in` | Reviewer | Approve / reject / return findings |
| `admin@gotham-demo.in` | Platform Administrator | Roles, clearances, audit |
| `disaster@gotham-demo.in` | Analyst, second tenant | Tenant isolation, by example |

### Verify

```bash
cd backend && python -m pytest -q          # 110 passed (SQLite)
cd ../frontend && npm run typecheck && npm run build && node e2e/smoke.mjs   # 39/39 browser checks
```

The seeded `EX-ALPHA` exercise is a 405 s recording with three tracks: one reporting cleanly, one with a silent tail, and one with a 135 s hole in the middle of its own track. Scrubbing yields `1/0/2` → `3/0/0` → `2/1/0` → `1/2/0` (reporting / stale / not yet seen). A finding cannot be approved unless every citation resolves to a stored row; the compiled report prints those rows and computes its own traceability figure.

---

## Roadmap to full PS-1

| Step | Deliverable | Status |
|---|---|---|
| 0 | Exercise ingestion, deterministic replay, cited findings, reviewed report, audit | ✅ Done |
| 1 | Feature extraction + classification engine (§6.1) with confidence and explanation | ✅ Rule baseline done; trained/calibrated model next |
| 2 | Threat-manifestation scenario library and encoded air picture (§6.2, §10) | ✅ Scenario library done; comparison view next |
| 3 | Quantitative metrics + risk scoring (§6.3) | ✅ Baseline done; behaviour-pattern catalogue next |
| 4 | Trajectory prediction, intent hypotheses and priority (§6.4) | ✅ Baseline done; manoeuvre-aware model next |
| 5 | Response options + AD coverage/assets/engagement zones (§6.5, §11) | ✅ Baseline done; optimisation and 3D envelopes next |
| 6 | Training mode (§7) | ✅ Done |
| 7 | Push-driven live mode (§7) | ✅ Done (synthetic, no external feed) |
| 7a | Per-vector format adapters (§8) | ✅ Done (6 adapters) |
| 8 | TTP mapping and AD process compatibility (§13) | ✅ Done (open catalogue) |
| 9 | PostgreSQL verification, deployment hardening, calibrated model evaluation (§9, §13) | 📋 Planned |

Detailed per-requirement status: [`docs/PS1_COVERAGE.md`](docs/PS1_COVERAGE.md). Open engineering issues: [`docs/KNOWN_ISSUES.md`](docs/KNOWN_ISSUES.md). Security model: [`docs/SECURITY.md`](docs/SECURITY.md).

---

## Data, safety and boundaries

- **Demonstration build.** Every record in the running system is synthetic and labelled as such. No classified, personal or operational data is present. Not certified for operational use.
- **No automated consequential action.** The target product advises; it never selects or engages a target without human authorisation. It does not implement weapon guidance, covert tracking or strike planning.
- **Explainability.** Supplied labels stay supplied. Every inferred assessment will carry features, confidence and a citation trail back to stored observations.
- **Traceability is non-negotiable.** The evidence gate and hash-chained audit survive every phase of the build.

---

## Layout

```
backend/
  app/
    main.py          app factory, static hosting
    models.py        product tables (exercises, tracks, observations, reviews, findings, audit…)
    deps.py          auth, RBAC, tenant guards, hash-chained audit writer
    policy.py        tenant + classification scoping
    routers/         auth, orgs, exercises, reviews, audit, admin
    services/        exercises.py (ingest, replay, gaps, citations)
                     report.py    (compile_report, report_markdown)
    seed.py          synthetic EX-ALPHA demonstration data
  migrations/        Alembic revision a1c4e7b92f30
  tests/             backend suite
frontend/
  src/pages/         Replay, Reviews, Review, Report, Audit, Admin, Login
  src/components/    design system, icons
  e2e/smoke.mjs      browser checks
docs/                coverage, security, testing, known issues
```

## Design

Near-black canvas, four-step surface ladder, hairline borders, one gold accent (`#D5A13C`) used sparingly. No gradients, no glow. Colour is reserved for meaning — state, warning, refusal.
