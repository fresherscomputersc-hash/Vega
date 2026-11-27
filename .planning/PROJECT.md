# VEGA — Airspace Exercise Review

## What this is

VEGA is a single-purpose application for one job: take a recorded airspace exercise,
replay it deterministically, record review findings that cite the exact stored
observation they rest on, and compile those findings into a report a reviewer can sign off.

Built for **AADC Defence Innovation Challenge 2026, Problem Statement 1 —
adversary air-threat analysis**.

## The one capability

**airspace exercise import → replay → reviewed report.**

An exercise file (one row per position report) is imported, validated and stored as
timestamped observations. The replay screen reconstructs the picture at any instant of
the recording. A review is opened against that exercise; each finding cites the stored
observation lines that support it. A reviewer approves or rejects each finding. Approved
findings compile into a report where every statement resolves to a stored row.

## What this is not

Scope fences, kept deliberately:

- **Not live operations.** Replay is after-action review of stored rows, never a feed.
- **No trajectory prediction.** The screen shows where a track was last recorded.
- **No intent assessment.** Supplied platform labels are displayed as supplied, never inferred.
- **No engagement or countermeasure recommendation.**
- **No automated classification.** A label marked `provided` came from the file.

## Design constraints

- **Replay is a pure function of stored rows plus a timestamp.** The same instant always
  yields the same frame. That is what makes a review reproducible and defensible.
- **Every statement in a report resolves to a stored observation line.** A finding with no
  citation cannot be approved.
- **Tenant scoping and the hash-chained audit log are invariants.** They survive every
  restructure; no query leaves the service unscoped.

## Two go/no-go metrics

1. **Time to a reviewed report** — import to signed-off report, measured in minutes.
2. **Source traceability** — share of report statements that resolve to a stored row. Target 100%.
