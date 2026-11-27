---
phase: 02-traceable-report
plan: 02
status: complete
completed: 2026-11-27
---

# 02-02 SUMMARY — the reviewed report

## What changed

`backend/app/services/report.py`, with two public functions:

- `compile_report(db, review, include_pending=False) -> dict`
- `report_markdown(report) -> str`

Two routes on the reviews router:

- `GET /reviews/{id}/report` — the compiled dict
- `GET /reviews/{id}/report.md` — the same compile, rendered as a printable document

Both go through one `compile_report` call, so the document can never describe a review
differently from the data.

## The definitions the module holds itself to

These are in the module docstring because they are the product's argument, not
implementation notes:

- **Statement** — one finding. Only findings. Exercise context and traceability figures are
  metadata about statements, not statements.
- **Traceable** — every citation resolves, *and* the finding cites at least one row when its
  kind asserts something. Three citations with two survivors is untraceable, not
  two-thirds traceable.
- **Computed at read time, never stored.** Rows can be deleted after approval. The figure
  exists to describe the data as it stands now, not as it stood when someone clicked
  approve. This is exactly what `test_partial_traceability_is_reported_not_hidden` proves:
  it approves a two-citation finding, deletes one row through a raw session, and asserts the
  report drops to `complete: false` with the dead citation still in the payload.

## What the report contains

```
review        the container
exercise      code, name, source file, recorded window, observation and track counts
generated_at  always present; two reads produce two reports, both true
statements[]  approved findings, each with citations.resolved and citations.unresolved
traceability  statements, traceable, untraceable, share, citation counts, complete
excluded      pending / rejected / needs_revision counts
signoff       reviewers, last_reviewed_at
```

`excluded` is not decoration. A reader must see that three statements were left out because
nobody approved them. Silently dropping them would make the report look more complete than
the review is.

## The document

Rendered markdown: classification banner, review status, exercise context, a traceability
line stating the exact share, one section per statement with a citation table of verbatim
stored fields, and a sign-off block.

Unresolved citations are printed **under the statement that made them**, in a marked block.
A citation that disappears from the printed report is the exact failure the product exists
to prevent, so it is not permitted to vanish.

The closing paragraph states the scope fence in the document itself: replay describes what
the recording contains, makes no claim about intent, offers no engagement recommendation.

## `include_pending`

The reviewer preview. Restricted to `reviewer`/`org_admin`/`platform_admin`; an analyst gets
403. An unapproved body one screenshot away from being signed is a leak, not a preview.

## Two bugs found by reading the output

1. **`reviewed_at` lost its timezone.** SQLite returns naive datetimes, so the first document
   printed `2026-11-27T09:33:18.099985` next to a `+00:00` timestamp elsewhere. Added a
   local `_utc()` in `report.py` — the same coercions the exercise service already does —
   and routed `reviewed_at` and `signoff.last_reviewed_at` through it.

2. Assumed a mangled em dash in the seed data; checked the bytes and it was a UTF-8
   continuation byte rendering badly in the PowerShell console. No change needed, and worth
   remembering so the same false alarm does not cost time twice.

## Tests

`backend/tests/test_report.py`, twelve tests:

1. Only approved statements enter the body; `excluded.pending` counts the rest.
2. A statement carries the verbatim stored row — `observed_at`, lat, lon, altitude compared
   field by field against a direct fetch.
3. Arithmetic for a fully cited report: 1/1, `share == 1.0`, `complete is True`.
4. Partial traceability after a row deletion: `untraceable == 1`, `complete is False`, dead
   citation present.
5. Another tenant gets 404 from both routes.
6. Empty review: `share == 1.0` rather than `0.0` or a division error.
7. Markdown contains the literal share sentence and the statement title, with no HTML.
8. Analyst may not preview undecided statements (403).
9. The seeded review compiles with real exercise context.
10. A review cannot close around an undecided asserting finding; an assumption does not
    block; a closed review refuses new findings.
11. An analyst cannot change status (403).

## Result

```
49 passed
```
