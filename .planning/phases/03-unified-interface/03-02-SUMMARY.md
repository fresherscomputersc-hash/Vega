## 03-02 — Replay, Reviews and Report

**Status:** Complete
**Requirements:** REQ-07, REQ-08

### What changed

**`ReplayPage.tsx`** — retargeted from `/scenarios` to `/exercises` throughout (`/exercises/{id}`,
`/timeline`, `/replay`, `/tracks/{tid}`), and the query keys renamed with it. The four
behaviours that exist because each one fixed a real bug were kept and annotated in place:

1. `setMapHost` as a callback ref — a `[]`-dependency effect runs while the container is still
   null and leaves a blank map.
2. 220 ms debounce plus `keepPreviousData` — without them the counts flash a false zero.
3. `framedFor` ref — frames the map once per exercise instead of fighting the user's pan.
4. No client-side clamp on `at` — clamping is the backend's job, and a second clamp would
   disagree with it.

Finding capture was added in-screen. The detail card lists the track's recorded fixes, one is
selected (defaulting to the latest fix at or before the replay instant), and the selected fix
is shown as a pinned line — `citing TRK-C · 09:04:15Z · 20.31, 86.42` — before submit. The
POST sends `evidence_refs: [{kind: 'observation', id: selectedObsId}]`. A 400 from the gate
renders inline and stays; it is never toasted away. `assumption` and `hypothesis` submit with
no citation and say so on screen.

**`ReviewsPage.tsx`** — table of reviews with the exercise code resolved in one fetch rather
than showing a uuid.

**`ReviewPage.tsx`** — per-finding statement, kind chip, citation references (`kind:shortId`
with the full id in `title`), and reviewer decision controls gated by `CAN_REVIEW`. The
evidence gate's refusal is held in state and rendered verbatim in a `banner warn`; it is not
paraphrased into "could not update". Closing is explained before it is attempted.

**`ReportPage.tsx`** — the deliverable, as a `.report-doc` document: metadata, exercise context,
traceability stated in the backend's own wording, excluded findings named, one section per
statement with its citation table, and unresolved citations printed **under the statement that
made them**. `complete: false` renders as a normal state with a `NOT TRACEABLE` marker rather
than an error. `.md` downloads via `api.text()` → Blob.

### Verification

- `npx tsc --noEmit` — clean.
- Seeded review compiles: `Traceability: 1 of 1 statements resolve to stored rows (100%)` after
  the evidence finding is approved, with 2 pending findings named as excluded.
- Print media hides `.sidebar` (`display: none`), asserted in the smoke suite.

### Defect found and fixed

`Badge` used `String(children)`. For `<Badge>{n} reporting</Badge>` React passes an array, and
`String([1, ' reporting'])` is `"1, reporting"` — the comma leaked into every count chip in the
product (`"3, tracks"`, `"0, stale"`). Fixed by joining `React.Children.toArray(...)` with no
separator. This was caught by the smoke suite's count assertions, not by the typecheck.
