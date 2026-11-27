## 03-01 — Design system rebuild

**Status:** Complete
**Requirements:** REQ-07

### What changed

- `frontend/src/styles.css` rewritten from scratch. One token ladder
  (`--canvas #010102` → `--surface-1/2/3`), one chromatic accent (gold `#D5A13C`), one
  hairline colour and one lifted hairline.
- Light theme deleted entirely: `[data-theme="light"]`, `toggleTheme` and the topbar toggle
  are gone. A night-ops instrument has one mode, and a half-finished second mode is worse
  than none.
- Every `transition: all`, `translateY(-1px)` hover, `text-shadow` and `backdrop-filter` was
  removed. Only colour and border animate; the sole animation left is the spinner.
- `frontend/src/api.ts` cut to PS-1 types only. `Overview`, `EntityRow`, `Citation`,
  `AIResult`, `SearchHit`, `Impact*` and `inr` deleted; `data_admin` dropped from `ROLES`
  because the backend no longer accepts it.
- Added `api.text()` so the markdown report could be fetched with a bearer token instead of a
  plain `href` (which would 401).
- `frontend/src/store.ts` reduced to `toast`/`notify`. The drawer state and the theme state
  were removed with the components that used them.

### Verification

- `npx tsc --noEmit` — clean.
- `npm run build` — 90 modules, 1.42 MB js / 87.7 kB css.
- `grep` for `data-theme`, `transition: all`, `translateY`, `backdrop-filter` in `styles.css`
  — no matches.

### Note

`echarts` was removed from `package.json` in 03-03 alongside the deletion of its only consumers.
