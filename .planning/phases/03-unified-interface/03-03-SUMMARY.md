## 03-03 — Navigation, deletion, verification

**Status:** Complete
**Requirements:** REQ-08, REQ-09

### What changed

**Deleted 20 pages and the chart layer.** `HomePage`, `DataPage`, `AskVegaPage`, `ExplorePage`,
`InvestigationsPage`, `Admin`, `Assistant`, `Catalog`, `GeoPage`, `GraphPage`, `Notifications`,
`Operations`, `Overview`, `Reports`, `SearchPage`, `Sources`, `Workspaces`, `Audit`,
`Governance`, and `components/charts.tsx`. Seven page files remain: `ReplayPage`, `ReviewsPage`,
`ReviewPage`, `ReportPage`, `AuditPage`, `AdminPage`, `Login`.

`echarts` was then removed from `package.json` and `npm install` re-run — `npm run build` was
otherwise still bundling a library nothing imported.

**`navConfig.ts`** — `PRIMARY_NAV` is three entries (Exercises `/`, Reviews `/reviews`, Audit
`/audit`). Administration is separate with `allowedRoles: ['platform_admin', 'org_admin',
'auditor']`, matching the backend gate.

**`App.tsx`** — seven routes plus `/exercises` as an alias for `/` and a catch-all. Every legacy
redirect (`/data`, `/ask`, `/explore`, `/investigations`, `/cases`, …) was deleted: a redirect to
a deleted page is a slower 404. The unused right-hand drawer state was removed from `store.ts`.

**`Topbar.tsx`** — `TopSearch` and `NotificationBell` deleted (both called endpoints that no
longer exist). The organisation `<select>` was replaced with a static tenant line: it rendered
one option with a no-op `onChange`, which claimed a capability the product lacks. The theme
toggle went with the light theme. Brand sub-line changed from "SOVEREIGN MILITARY INTELLIGENCE
PLATFORM" to "AIRSPACE EXERCISE REVIEW".

**`AuditPage.tsx`** — log table with a verify-chain button that renders both outcomes, and an
action filter built from the actions actually present in the loaded rows rather than a
hardcoded list that would drift.

**`AdminPage.tsx`** — users, roles and clearances only. No tabs, no governance panel, no health
widgets.

**`Login.tsx`** — rebuilt on the token ladder; the eleven hardcoded hex values and the
`.vega-login-*` block are gone. Four demo accounts are labelled by capability (Analyst,
Reviewer, Administrator, Second tenant) rather than by invented rank.

**`e2e/smoke.mjs`** — rewritten as the PS-1 story: sign in → replay → scrub four positions →
no false zero → TRK-C gap → record a finding from replay → reviews → reviewer approves in a
second context → report traceability → print media → authenticated `.md` export → audit chain
verify → sign out. The console-error and failed-request checks were kept unchanged.

### Verification

- `npx tsc --noEmit` — clean.
- `npm run build` — clean; no echarts in the bundle.
- `node e2e/smoke.mjs` — **39/39 checks passed**, 0 unexpected 4xx/5xx, 0 console errors.
- `python -m pytest -q` — **49 passed**.
- `grep -r "scenarios|/search|/notifications|data_admin|toggleTheme"` in `frontend/src` — no
  matches.
- `tests/test_scenarios.py` renamed to `tests/test_exercises.py` (stale vocabulary; the
  `scenarios` reference in `test_migrations.py` is deliberate — it asserts the old table is
  absent).

### Counts asserted, and why they are true

EX-ALPHA is a 405 s window with a 30 s median cadence; TRK-A reports 0–330 s, TRK-B stops after
180 s, TRK-C has a 135 s hole between 135 s and 270 s. The four scrub positions therefore yield
`1/0/2`, `3/0/0`, `2/1/0`, `1/2/0` — verified independently against the API before the browser
run, not copied from a previous pass.
