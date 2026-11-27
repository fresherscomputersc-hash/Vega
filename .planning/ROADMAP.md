# Roadmap: VEGA — Airspace Exercise Review

## Overview

Three phases take the existing multi-purpose platform down to one capability and rebuild
it as a unified PS-1 product: cut the backend to the exercise-review spine, make findings
cite stored observations so a report is traceable, then rebuild the interface as four
PS-1 surfaces on one design system.

## Phases

- [x] **Phase 1: Backend cut** - Reduce the API to auth, exercises, reviews, audit, admin; reseed for PS-1
- [x] **Phase 2: Traceable findings and report** - Findings cite track/observation rows; compile a reviewed report
- [x] **Phase 3: Unified interface** - Four PS-1 pages on one design system, replacing 22 pages

## Phase Details

### Phase 1: Backend cut
**Goal**: The backend serves only what PS-1 needs, and no dead surface remains.
**Depends on**: Nothing (first phase)
**Requirements**: [REQ-01, REQ-02, REQ-03]
**Success Criteria** (what must be TRUE):
  1. The running API exposes only auth, exercises, reviews, audit and administration routes
  2. No module imports a deleted model, service or router; the app starts clean
  3. A fresh database built by `alembic upgrade head` plus seed contains only PS-1 tables and PS-1 demo data
**Plans**: 3 plans

Plans:
- [x] 01-01: Prune models, services and schemas to the PS-1 spine
- [x] 01-02: Reduce routers and app wiring; add the slim audit router
- [x] 01-03: Reseed for PS-1 and retarget the test suite

### Phase 2: Traceable findings and report
**Goal**: Every report statement resolves to a stored observation line.
**Depends on**: Phase 1
**Requirements**: [REQ-04, REQ-05, REQ-06]
**Success Criteria** (what must be TRUE):
  1. A finding can cite an observation, a track or the exercise, and the API rejects a citation from another tenant
  2. A reviewer can approve or reject a finding; only approved findings enter a report
  3. The report endpoint returns each finding together with the verbatim stored rows it cites, and states the share of statements that resolve
**Plans**: 2 plans

Plans:
- [x] 02-01: Citation schema and evidence gate
- [x] 02-02: Report compilation endpoint

### Phase 3: Unified interface
**Goal**: One application with four PS-1 surfaces, on one design system, with no leftover pages.
**Depends on**: Phase 2
**Requirements**: [REQ-07, REQ-08, REQ-09]
**Success Criteria** (what must be TRUE):
  1. Navigation offers only Exercises, Reviews and Audit (plus Administration for privileged roles)
  2. A finding is recorded from the replay screen without leaving it
  3. A reviewed report can be exported and prints with its citations
  4. `tsc --noEmit` and `npm run build` pass and the smoke suite passes against the live app
**Plans**: 3 plans

Plans:
- [x] 03-01: Design system rebuild on the near-black surface ladder
- [x] 03-02: Replay, Reviews and Report pages
- [x] 03-03: Audit page, nav rewrite, deletion of unused pages, verification

## Progress

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. Backend cut | 3/3 | Complete | 2026-11-27 |
| 2. Traceable findings and report | 2/2 | Complete | 2026-11-27 |
| 3. Unified interface | 3/3 | Complete | 2026-11-27 |
