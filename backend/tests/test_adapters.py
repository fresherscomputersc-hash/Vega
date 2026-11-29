"""PS-1 §8: per-vector format adapters and the ingestion schema registry."""
import json

from app.services.adapters import ADAPTERS, adapt_rows, list_adapters

from .test_classification import ROWS


def _upload(client, headers, code, adapter, records, ext="json"):
    if ext == "json":
        raw = json.dumps({"observations": records}).encode()
        filename = "vector.json"
    else:
        import csv, io
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(records[0].keys()))
        writer.writeheader()
        writer.writerows(records)
        raw = buf.getvalue().encode()
        filename = "vector.csv"
    return client.post(
        "/api/v1/exercises",
        headers=headers,
        data={"name": f"{adapter} vector", "code": code, "stale_after_s": "30",
              "adapter": adapter},
        files={"file": (filename, raw, "text/csv" if ext == "csv" else "application/json")},
    )


def test_registry_lists_all_vectors(client, analyst):
    r = client.get("/api/v1/adapters", headers=analyst)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["count"] == 6
    ids = {a["id"] for a in body["adapters"]}
    assert ids == set(ADAPTERS)
    assert "They never infer a platform class" in body["boundary"] or "never infer" in body["boundary"]


def test_radar_range_bearing_adapts_to_lat_lon():
    rows = [{
        "plot_id": "R1", "timestamp": "2026-03-14T09:00:00Z",
        "range_km": 50, "bearing_deg": 180, "sensor_lat": 20.0, "sensor_lon": 86.0,
        "threat_type": "fighter", "altitude_m": 9000, "speed_mps": 250,
    }]
    canonical, errors = adapt_rows("radar", rows)
    assert not errors
    assert canonical[0]["track_ref"] == "R1"
    assert canonical[0]["latitude"] < 20.0
    assert abs(canonical[0]["longitude"] - 86.0) < 0.01
    assert canonical[0]["platform_class"] == "fighter"


def test_adsb_and_uav_and_missile_shapes_normalise():
    cases = [
        ("adsb", {"icao24": "abc123", "seen_at": "2026-03-14T09:00:00Z",
                  "lat": "20.1", "lon": "86.1", "baro_altitude": "8000",
                  "velocity": "230", "true_heading": "180", "category": "fighter"}),
        ("uav_telemetry", {"vehicle_id": "U1", "ts": "2026-03-14T09:00:00Z",
                           "telemetry": {"lat": 20.2, "lon": 86.2, "alt": 120,
                                         "speed": 35, "heading": 180},
                           "vehicle_type": "drone"}),
        ("missile_warning", {"warning_id": "BM1", "detected_at": "2026-03-14T09:00:00Z",
                             "impact_lat": 20.3, "impact_lon": 86.3,
                             "velocity_mps": 900, "threat_type": "ballistic_missile"}),
    ]
    for adapter, row in cases:
        canonical, errors = adapt_rows(adapter, [row])
        assert not errors, (adapter, errors)
        out = canonical[0]
        assert out["latitude"] and out["longitude"]
        assert out["observed_at"] == "2026-03-14T09:00:00Z"
        assert out["platform_class"] != "unknown", adapter


def test_swarm_report_expands_members():
    row = {
        "group_id": "SWARM-A", "threat_type": "swarm",
        "members": [
            {"member_id": "S1", "ts": "2026-03-14T09:00:00Z", "lat": 20.1, "lon": 86.1,
             "speed": 30, "heading": 180},
            {"member_id": "S2", "ts": "2026-03-14T09:00:00Z", "lat": 20.2, "lon": 86.2,
             "speed": 32, "heading": 181},
        ],
    }
    canonical, errors = adapt_rows("swarm_report", [row])
    assert not errors
    assert len(canonical) == 2
    assert {r["track_ref"] for r in canonical} == {"S1", "S2"}
    assert all(r["platform_class"] == "swarm" for r in canonical)


def test_adapter_errors_carry_source_line():
    canonical, errors = adapt_rows("adsb", [
        {"icao24": "ok", "seen_at": "2026-03-14T09:00:00Z", "lat": 20, "lon": 86},
        {"icao24": "bad", "seen_at": "2026-03-14T09:00:00Z", "lat": "x", "lon": 86},
    ])
    assert len(canonical) == 1
    assert errors and errors[0]["line"] == 3
    assert "latitude" not in errors[0]["reason"].lower() or errors[0]["reason"]


def test_import_with_adapter_creates_a_normal_exercise(client, analyst):
    records = [
        {"icao24": "A1", "seen_at": "2026-03-14T09:00:00Z", "lat": 20.10, "lon": 86.00,
         "baro_altitude": 9000, "velocity": 250, "true_heading": 180, "category": "fighter"},
        {"icao24": "A1", "seen_at": "2026-03-14T09:00:30Z", "lat": 20.11, "lon": 86.01,
         "baro_altitude": 9000, "velocity": 250, "true_heading": 180, "category": "fighter"},
        {"icao24": "A2", "seen_at": "2026-03-14T09:00:00Z", "lat": 20.20, "lon": 86.10,
         "baro_altitude": 100, "velocity": 35, "true_heading": 180, "category": "drone"},
    ]
    r = _upload(client, analyst, "EX-ADS-B", "adsb", records)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["adapter"] == "adsb"
    assert body["tracks"] == 2
    assert body["rows_accepted"] == 3
    sid = body["exercise_id"]
    assert client.get(f"/api/v1/exercises/{sid}/replay", headers=analyst).status_code == 200
    assert client.post(f"/api/v1/exercises/{sid}/classify", headers=analyst).status_code == 200


def test_unknown_adapter_is_refused(client, analyst):
    r = _upload(client, analyst, "EX-BAD-ADAPTER", "not_an_adapter",
                [{"track_ref": "T1", "observed_at": "2026-03-14T09:00:00Z",
                  "latitude": "20", "longitude": "86"}])
    assert r.status_code == 400


def test_generic_import_is_unchanged(client, analyst):
    r = _upload(client, analyst, "EX-GENERIC", "generic", ROWS, ext="csv")
    assert r.status_code == 200, r.text
    assert r.json()["adapter"] == "generic"
    assert r.json()["tracks"] == len({row["track_ref"] for row in ROWS})
