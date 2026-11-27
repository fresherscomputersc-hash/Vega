# VEGA

**Airspace exercise review.** Import a recorded airspace exercise, replay it at any instant,
record findings that cite the stored observation they rest on, and compile a reviewed report
that states how much of itself resolves to stored rows.

Built for **AADC Defence Innovation Challenge 2026, Problem Statement 1** (adversary air-threat
analysis). What PS-1 asks for versus what this build actually does is set out row by row in
[`docs/PS1_COVERAGE.md`](docs/PS1_COVERAGE.md).

> **Demonstration build.** Every record in the running system is **synthetic** and labelled as
> such. No classified, personal or operational data is present. Not certified for operational
> use — see `docs/KNOWN_ISSUES.md` and `docs/SECURITY.md`.

---

## What it does, and what it refuses to do

One capability, end to end:

1. **Import** a recorded exercise — a CSV or JSON file, one row per position report.
2. **Replay** it at any instant of the recording. Each track shows as `reporting`, `stale` or
   `not yet seen`. Gaps are drawn, not interpolated across.
3. **Record a finding** from the replay screen itself, citing the observation on display.
4. **Review** it — a reviewer approves, rejects or returns it. An assertion that cites nothing,
   or cites a row that no longer resolves, cannot be approved.
5. **Compile a report** of the approved statements, each printed with the stored rows it cites,
   and a traceability figure computed at read time.

Deliberately absent, and stated as such in the interface and the report: **no trajectory
prediction, no automated threat classification, no intent assessment, no engagement
recommendation.** Supplied labels are echoed with `label_source: "provided"`; nothing is
inferred. A test fails if anyone later adds inference.

---

## Quick start

```bash
# terminal 1 — API on :8000
cd backend
pip install -r requirements.txt
python -m alembic upgrade head          # creates the 8 product tables
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# seeds EX-ALPHA automatically on first start

# terminal 2 — console on :5173
cd frontend
npm install
npm run dev
```

For a single process serving both, build the frontend and use the API alone:

```bash
cd frontend && npm run build && cd ../backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

API docs at `/api/docs`.

Demo sign-in (synthetic data, shared password `Gotham@2026`):

| Email | Role | Capability |
|---|---|---|
| `analyst@gotham-demo.in` | Analyst | Import, replay, record findings |
| `reviewer@gotham-demo.in` | Reviewer | Approve / reject / return findings |
| `admin@gotham-demo.in` | Platform Administrator | Roles, clearances, audit |
| `disaster@gotham-demo.in` | Analyst, second tenant | Tenant isolation, by example |

---

## Verify it yourself

```bash
cd backend
python -m pytest -q                     # 49 passed
# same suite against PostgreSQL 17:
GOTHAM_TEST_DB_URL="postgresql+psycopg://user:pass@127.0.0.1:5432/vega_test" python -m pytest -q

cd ../frontend
npm run typecheck                       # tsc --noEmit
npm run build
node e2e/smoke.mjs                      # 39/39 browser checks against the running stack
```

Measured in this environment: **49 backend tests, 39/39 browser checks**, run twice against the
same database to confirm the suite is re-runnable. The PostgreSQL run is outstanding — see
KI-26 in [`docs/KNOWN_ISSUES.md`](docs/KNOWN_ISSUES.md); it is stated as a gap rather than
carried forward as if it had been done.

### What the seeded exercise demonstrates

`EX-ALPHA` is a 405 s recording with a 30 s reporting cadence and three tracks:

- `TRK-A` reports cleanly from 0–330 s.
- `TRK-B` stops reporting after 180 s — a silent tail.
- `TRK-C` has a **135 s hole in the middle of its own track** (135 s → 270 s), so it goes stale
  *inside its own gap* rather than being interpolated across it.

Scrubbing the timeline therefore yields, in order: `1/0/2` → `3/0/0` → `2/1/0` → `1/2/0`
(reporting / stale / not yet seen).

---

## Layout

```
backend/
  app/
    main.py          app factory, static hosting
    models.py        8 tables: organizations, users, audit_events,
                     exercises, tracks, observations, reviews, findings
    deps.py          auth, RBAC, tenant guards, hash-chained audit writer
    policy.py        tenant + classification scoping
    routers/         auth, orgs, exercises, reviews, audit, admin
    services/        exercises.py (ingest, replay, gaps, citations)
                     report.py    (compile_report, report_markdown)
    seed.py          synthetic EX-ALPHA demonstration data
  migrations/        one Alembic revision: a1c4e7b92f30
  tests/             49 tests
frontend/
  src/
    pages/           7: ReplayPage, ReviewsPage, ReviewPage, ReportPage,
                     AuditPage, AdminPage, Login
    navigation/      3 primary surfaces + gated Administration
    components/      design system, icons
    styles.css       the whole token ladder
  e2e/smoke.mjs      39-check browser suite
docs/                coverage, security, architecture, testing, known issues
```

---

## Design

One mode: a near-black canvas with a four-step surface ladder, hairline borders, and a single
accent (gold `#D5A13C`) used sparingly. No light theme, no gradients, no glow. Colour is
reserved for meaning — a state, a warning, a refusal.

## Boundaries

This build performs after-action review of recorded airspace exercises. It does **not**
implement targeting, strike planning, weapon guidance, covert tracking, interception, or
automated consequential decisions. It replays what was recorded, and it refuses to record an
assertion without a resolving citation.
