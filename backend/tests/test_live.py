"""PS-1 §7: live operations mode over the shared analysis engine."""
import io


def _start(client, headers, code="EX-LIVE", adapter="generic"):
    r = client.post(
        "/api/v1/live/exercises",
        headers=headers,
        data={"name": "Live test", "code": code, "adapter": adapter, "stale_after_s": "30"},
    )
    assert r.status_code == 200, r.text
    return r.json()


def _batch(client, headers, sid, rows, filename="batch.csv"):
    csv = "track_ref,observed_at,latitude,longitude,altitude_m,speed_mps,heading_deg,platform_class\n"
    for row in rows:
        csv += ",".join(str(row.get(k, "")) for k in
                        ("track_ref", "observed_at", "latitude", "longitude", "altitude_m",
                         "speed_mps", "heading_deg", "platform_class")) + "\n"
    return client.post(
        f"/api/v1/live/exercises/{sid}/batch",
        headers=headers,
        files={"file": (filename, io.BytesIO(csv.encode()), "text/csv")},
    )


BATCH_1 = [
    {"track_ref": "L1", "observed_at": "2026-03-14T09:00:00Z", "latitude": "20.0", "longitude": "86.0",
     "altitude_m": "9000", "speed_mps": "600", "heading_deg": "0", "platform_class": "fighter"},
    {"track_ref": "L1", "observed_at": "2026-03-14T09:00:30Z", "latitude": "20.1", "longitude": "86.1",
     "altitude_m": "9200", "speed_mps": "610", "heading_deg": "20", "platform_class": "fighter"},
]
BATCH_2 = [
    {"track_ref": "L1", "observed_at": "2026-03-14T09:01:00Z", "latitude": "20.2", "longitude": "86.2",
     "altitude_m": "9400", "speed_mps": "620", "heading_deg": "30", "platform_class": "fighter"},
    {"track_ref": "L2", "observed_at": "2026-03-14T09:01:00Z", "latitude": "21.0", "longitude": "86.0",
     "altitude_m": "120", "speed_mps": "30", "heading_deg": "90", "platform_class": "drone"},
]


def test_start_live_creates_empty_live_exercise(client, analyst):
    body = _start(client, analyst)
    assert body["status"] == "live"
    assert body["mode"] == "live"
    assert "No external feed" in body["boundary"]
    status = client.get(f"/api/v1/live/exercises/{body['exercise_id']}", headers=analyst).json()
    assert status["observation_count"] == 0
    assert status["feed_clock"] is None


def test_batches_append_and_advance_clock(client, analyst):
    sid = _start(client, analyst, code="EX-LIVE-BATCH")["exercise_id"]
    first = _batch(client, analyst, sid, BATCH_1)
    assert first.status_code == 200, first.text
    assert first.json()["rows_accepted"] == 2
    assert first.json()["track_count"] == 1

    second = _batch(client, analyst, sid, BATCH_2)
    assert second.status_code == 200, second.text
    assert second.json()["track_count"] == 2

    status = client.get(f"/api/v1/live/exercises/{sid}", headers=analyst).json()
    assert status["observation_count"] == 4
    assert status["track_count"] == 2
    assert status["feed_clock"].startswith("2026-03-14T09:01:00")


def test_live_exercise_uses_the_shared_engine(client, analyst):
    sid = _start(client, analyst, code="EX-LIVE-ENGINE")["exercise_id"]
    _batch(client, analyst, sid, BATCH_1)
    _batch(client, analyst, sid, BATCH_2)

    assert client.get(f"/api/v1/exercises/{sid}/replay", headers=analyst).status_code == 200
    assert client.post(f"/api/v1/exercises/{sid}/classify", headers=analyst).status_code == 200
    analysis = client.get(f"/api/v1/exercises/{sid}/analysis", headers=analyst)
    assert analysis.status_code == 200, analysis.text
    assert analysis.json()["track_count"] == 2
    assert client.get(f"/api/v1/exercises/{sid}/coverage", headers=analyst).status_code == 200
    assert client.get(f"/api/v1/exercises/{sid}/ttp", headers=analyst).status_code == 200


def test_bad_rows_are_reported_not_silently_dropped(client, analyst):
    sid = _start(client, analyst, code="EX-LIVE-BAD")["exercise_id"]
    bad = [dict(BATCH_1[0]), {"track_ref": "L9", "observed_at": "nope", "latitude": "20", "longitude": "86"}]
    r = _batch(client, analyst, sid, bad)
    assert r.status_code == 200, r.text
    assert r.json()["rows_accepted"] == 1
    assert r.json()["rows_rejected"] == 1
    assert r.json()["errors"][0]["line"] == 3


def test_stop_closes_feed_and_replay_survives(client, analyst, admin):
    sid = _start(client, analyst, code="EX-LIVE-STOP")["exercise_id"]
    _batch(client, analyst, sid, BATCH_1)
    stopped = client.post(f"/api/v1/live/exercises/{sid}/stop", headers=analyst)
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "ready"
    assert _batch(client, analyst, sid, BATCH_2).status_code == 400
    assert client.get(f"/api/v1/exercises/{sid}/replay", headers=analyst).status_code == 200
    events = client.get("/api/v1/audit", headers=admin).json()
    assert any(e["action"] == "live.start" for e in events)
    assert any(e["action"] == "live.stop" for e in events)


def test_live_requires_write_role(client, reviewer):
    r = client.post("/api/v1/live/exercises", headers=reviewer,
                    data={"name": "No", "code": "EX-LIVE-NO"})
    assert r.status_code == 403


def test_other_tenant_cannot_read_live_status(client, analyst, other_tenant):
    sid = _start(client, analyst, code="EX-LIVE-TENANT")["exercise_id"]
    assert client.get(f"/api/v1/live/exercises/{sid}", headers=other_tenant).status_code == 404
