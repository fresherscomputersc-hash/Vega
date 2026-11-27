"""Problem Statement 1 — airspace exercise replay: import, replay, gaps, tenancy, audit.

These tests pin the behaviour the capability claims to have, and equally the
behaviour it deliberately does NOT have (no prediction, no automated
classification). If someone later adds inference, ``test_supplied_label_is_never_inferred``
will fail, which is the intended tripwire.
"""
import csv
import io

import pytest

STALE_AFTER_S = 20

# One row per observation. T1 reports every 30s; T2 stops after 60s (a recorded
# gap); T3 does not appear until 60s (so it is "not yet seen" earlier in the replay).
ROWS = [
    {"track_ref": "T1", "observed_at": "2026-03-14T09:00:00Z", "latitude": "20.10", "longitude": "86.00", "platform_class": "fixed_wing"},
    {"track_ref": "T2", "observed_at": "2026-03-14T09:00:00Z", "latitude": "20.20", "longitude": "86.10", "platform_class": "rotary"},
    {"track_ref": "T1", "observed_at": "2026-03-14T09:00:30Z", "latitude": "20.11", "longitude": "86.01", "platform_class": "fixed_wing"},
    {"track_ref": "T1", "observed_at": "2026-03-14T09:01:00Z", "latitude": "20.12", "longitude": "86.02", "platform_class": "fixed_wing"},
    {"track_ref": "T2", "observed_at": "2026-03-14T09:01:00Z", "latitude": "20.21", "longitude": "86.11", "platform_class": "rotary"},
    {"track_ref": "T3", "observed_at": "2026-03-14T09:01:00Z", "latitude": "19.90", "longitude": "85.90"},
    {"track_ref": "T1", "observed_at": "2026-03-14T09:01:30Z", "latitude": "20.13", "longitude": "86.03", "platform_class": "fixed_wing"},
]


def _csv(rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode()


def _import(client, headers, *, code, rows=None, name="Exercise Replay Test"):
    return client.post(
        "/api/v1/exercises",
        headers=headers,
        data={"name": name, "code": code, "stale_after_s": str(STALE_AFTER_S)},
        files={"file": ("exercise.csv", _csv(rows or ROWS), "text/csv")},
    )


def _replay(client, headers, exercise_id, at=None):
    params = {"at": at} if at else None
    return client.get(f"/api/v1/exercises/{exercise_id}/replay", headers=headers, params=params)


def test_import_reports_counts_and_provenance(client, analyst):
    r = _import(client, analyst, code="EX-TEST-IMPORT")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["rows_accepted"] == len(ROWS)
    assert body["rows_rejected"] == 0
    assert body["tracks"] == 3
    assert body["window_start"].startswith("2026-03-14T09:00:00")
    assert body["window_end"].startswith("2026-03-14T09:01:30")

    summary = client.get(f"/api/v1/exercises/{body['exercise_id']}", headers=analyst).json()
    assert summary["track_count"] == 3
    # Two tracks carry a supplied class; T3 does not.
    assert summary["labelled_track_count"] == 2
    assert summary["unlabelled_track_count"] == 1
    assert summary["bounds"]["observation_count"] == len(ROWS)
    assert summary["exercise"]["provenance"]["rows_supplied"] == len(ROWS)


def test_replay_is_deterministic_for_same_instant(client, analyst):
    sid = _import(client, analyst, code="EX-TEST-DETERMINISM").json()["exercise_id"]
    at = "2026-03-14T09:00:45Z"
    first = _replay(client, analyst, sid, at)
    second = _replay(client, analyst, sid, at)
    assert first.status_code == second.status_code == 200
    # Same rows + same instant must produce a byte-identical picture: that is what
    # makes an after-action review reproducible.
    assert first.json() == second.json()
    assert first.json()["at"].startswith("2026-03-14T09:00:45")


def test_replay_flags_stale_and_not_yet_seen(client, analyst):
    sid = _import(client, analyst, code="EX-TEST-STATE").json()["exercise_id"]

    # At the start only T1 and T2 exist; T3 has not reported yet.
    early = _replay(client, analyst, sid, "2026-03-14T09:00:00Z").json()
    states = {t["track_ref"]: t["state"] for t in early["tracks"]}
    assert states == {"T1": "visible", "T2": "visible", "T3": "not_yet_seen"}
    assert early["counts"] == {"visible": 2, "stale": 0, "not_yet_seen": 1}

    # At 09:00:45 T2's last fix is 45s old (threshold 20s) -> stale, not interpolated.
    mid = _replay(client, analyst, sid, "2026-03-14T09:00:45Z").json()
    states = {t["track_ref"]: t["state"] for t in mid["tracks"]}
    assert states["T2"] == "stale"
    t2 = next(t for t in mid["tracks"] if t["track_ref"] == "T2")
    assert t2["age_s"] == pytest.approx(45.0, abs=0.5)
    # The stale track still reports its last known position, with its age attached.
    assert t2["latitude"] == pytest.approx(20.20)
    assert mid["counts"]["stale"] == 1


def test_track_timeline_reports_recorded_gap(client, analyst):
    """A regular reporting cadence must not be reported as a gap."""
    sid = _import(client, analyst, code="EX-TEST-GAP").json()["exercise_id"]
    tracks = client.get(f"/api/v1/exercises/{sid}/tracks", headers=analyst).json()

    t1 = next(t for t in tracks if t["track_ref"] == "T1")
    steady = client.get(f"/api/v1/exercises/{sid}/tracks/{t1['id']}", headers=analyst).json()
    assert steady["observation_count"] == 4
    assert steady["typical_interval_s"] == pytest.approx(30.0, abs=0.5)
    # T1 never misses a beat, so there is nothing to flag.
    assert steady["gaps"] == []

    t2 = next(t for t in tracks if t["track_ref"] == "T2")
    detail = client.get(f"/api/v1/exercises/{sid}/tracks/{t2['id']}", headers=analyst).json()
    assert detail["observation_count"] == 2
    assert len(detail["gaps"]) == 1
    assert detail["gaps"][0]["gap_s"] == pytest.approx(60.0, abs=0.5)


def test_supplied_label_is_never_inferred(client, analyst):
    """A track with no supplied class must stay 'unknown'. Replay is not a classifier."""
    sid = _import(client, analyst, code="EX-TEST-LABEL").json()["exercise_id"]
    tracks = client.get(f"/api/v1/exercises/{sid}/tracks", headers=analyst).json()
    t3 = next(t for t in tracks if t["track_ref"] == "T3")
    assert t3["platform_class"] == "unknown"
    assert t3["label_source"] == "unknown"

    t1 = next(t for t in tracks if t["track_ref"] == "T1")
    assert t1["platform_class"] == "fixed_wing"
    # The class is echoed from the file, and the source says so.
    assert t1["label_source"] == "provided"


def test_bad_rows_are_reported_not_dropped(client, analyst):
    rows = [
        ROWS[0],
        {"track_ref": "T9", "observed_at": "not-a-time", "latitude": "20.0", "longitude": "86.0"},
        {"track_ref": "T8", "observed_at": "2026-03-14T09:00:00Z", "latitude": "999", "longitude": "86.0"},
        {"track_ref": "", "observed_at": "2026-03-14T09:00:00Z", "latitude": "20.0", "longitude": "86.0"},
        ROWS[1],
    ]
    r = _import(client, analyst, code="EX-TEST-BADROWS", rows=rows)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["rows_accepted"] == 2
    assert body["rows_rejected"] == 3
    assert body["error_count"] == 3
    # Every rejection names its line and reason — nothing is silently discarded.
    reasons = " ".join(e["reason"] for e in body["errors"])
    assert "ISO-8601" in reasons
    assert "latitude out of range" in reasons
    assert "track_ref is required" in reasons


def test_unusable_file_is_rejected_cleanly(client, analyst):
    rows = [{"track_ref": "", "observed_at": "nope", "latitude": "x", "longitude": "y"}]
    r = _import(client, analyst, code="EX-TEST-UNUSABLE", rows=rows)
    assert r.status_code == 400
    assert "No usable rows" in r.json()["detail"]

    bad = client.post(
        "/api/v1/exercises", headers=analyst,
        data={"name": "x", "code": "EX-TEST-FORMAT"},
        files={"file": ("notes.txt", b"not an exercise file", "text/plain")},
    )
    assert bad.status_code == 400
    assert "Unsupported format" in bad.json()["detail"]


def test_replay_rejects_invalid_timestamp(client, analyst):
    sid = _import(client, analyst, code="EX-TEST-BADTIME").json()["exercise_id"]
    r = _replay(client, analyst, sid, "yesterday")
    assert r.status_code == 400
    assert "ISO-8601" in r.json()["detail"]


def test_cross_tenant_cannot_read_exercise(client, analyst, other_tenant):
    sid = _import(client, analyst, code="EX-TEST-TENANT").json()["exercise_id"]

    mine = client.get("/api/v1/exercises", headers=analyst).json()
    assert any(s["id"] == sid for s in mine)

    theirs = client.get("/api/v1/exercises", headers=other_tenant).json()
    assert all(s["id"] != sid for s in theirs)

    # 404, not 403: the other tenant is not told the record exists at all.
    assert client.get(f"/api/v1/exercises/{sid}", headers=other_tenant).status_code == 404
    assert _replay(client, other_tenant, sid).status_code == 404
    assert client.get(f"/api/v1/exercises/{sid}/tracks", headers=other_tenant).status_code == 404


def test_import_and_replay_are_audited(client, analyst, admin):
    sid = _import(client, analyst, code="EX-TEST-AUDIT").json()["exercise_id"]
    _replay(client, analyst, sid, "2026-03-14T09:00:30Z")

    imports = client.get("/api/v1/audit", headers=admin,
                         params={"action": "exercise.import", "limit": 200}).json()
    assert any(e["resource"] == sid for e in imports)

    replays = client.get("/api/v1/audit", headers=admin,
                         params={"action": "exercise.replay", "limit": 200}).json()
    assert any(e["resource"] == sid for e in replays)


def test_timeline_exposes_coverage_offsets(client, analyst):
    """The coverage strip needs per-track offsets, and gaps must be visible as absences."""
    sid = _import(client, analyst, code="EX-TEST-TIMELINE").json()["exercise_id"]
    r = client.get(f"/api/v1/exercises/{sid}/timeline", headers=analyst)
    assert r.status_code == 200
    body = r.json()
    assert body["duration_s"] == pytest.approx(90.0, abs=0.5)
    assert len(body["tracks"]) == 3

    by_ref = {t["track_ref"]: t for t in body["tracks"]}
    # T1 reports at 0, 30, 60, 90 seconds into the window.
    assert by_ref["T1"]["offsets_s"] == pytest.approx([0.0, 30.0, 60.0, 90.0], abs=0.5)
    # T1 keeps a steady cadence, so its regular 30s intervals are not "gaps".
    assert by_ref["T1"]["max_gap_s"] == 0.0
    # T2 stops reporting after 30s, so the tail of the recording is its irregular interval.
    assert by_ref["T2"]["observation_count"] == 2
    assert by_ref["T2"]["max_gap_s"] == pytest.approx(60.0, abs=0.5)
    # T3 appears only at 60s, which the strip shows as an empty leading stretch.
    assert by_ref["T3"]["offsets_s"] == pytest.approx([60.0], abs=0.5)


def test_seeded_exercise_is_available_for_demo(client, analyst):
    """The out-of-the-box demo must not depend on an evaluator preparing a file first."""
    rows = client.get("/api/v1/exercises", headers=analyst).json()
    seeded = next((s for s in rows if s["code"] == "EX-ALPHA"), None)
    assert seeded is not None, "seed should provide a synthetic exercise"
    assert seeded["is_synthetic"] is True
    assert seeded["track_count"] >= 3

    state = _replay(client, analyst, seeded["id"]).json()
    assert state["counts"]["visible"] + state["counts"]["stale"] + state["counts"]["not_yet_seen"] == seeded["track_count"]


def test_seeded_exercise_demonstrates_an_internal_gap(client, analyst):
    """The demo must show missing data out of the box, not only on an imported file.

    TRK-C skips fixes in the middle of its own track, so the replay has a genuine
    internal gap to display. Without this the only missing data in the demo would be
    a track that stops reporting, which a reviewer might read as "it left".
    """
    rows = client.get("/api/v1/exercises", headers=analyst).json()
    seeded = next(s for s in rows if s["code"] == "EX-ALPHA")
    timeline = client.get(f"/api/v1/exercises/{seeded['id']}/timeline", headers=analyst).json()
    by_ref = {t["track_ref"]: t for t in timeline["tracks"]}

    # Steady tracks show no irregular intervals at all.
    assert by_ref["TRK-A"]["max_gap_s"] == 0.0

    # TRK-C's gap sits between two of its own fixes, not at the end of the recording.
    trk_c = by_ref["TRK-C"]
    assert trk_c["max_gap_s"] > 0
    detail = client.get(
        f"/api/v1/exercises/{seeded['id']}/tracks/{trk_c['track_id']}", headers=analyst
    ).json()
    gap = detail["gaps"][0]
    assert gap["gap_s"] == pytest.approx(trk_c["max_gap_s"], abs=0.5)
    # A mid-track gap means fixes exist after it.
    assert gap["to"] < detail["observations"][-1]["observed_at"]
