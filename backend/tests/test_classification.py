"""PS-1 §6.1: automated threat classification.

These tests pin the boundary that matters most: import still never infers a label,
but an explicit classify operation derives a class from recorded features, stores
it as an inferred assessment with evidence, and is audited.
"""
import pytest

from app import models  # noqa: F401 — register tables on Base.metadata
from app.services.classification import extract_features, score_signatures

ROWS = [
    # T1: fast, high, manoeuvring — fighter signature
    {"track_ref": "T1", "observed_at": "2026-03-14T09:00:00Z", "latitude": "20.0", "longitude": "86.0",
     "altitude_m": "9000", "speed_mps": "600", "heading_deg": "0", "platform_class": "fixed_wing"},
    {"track_ref": "T1", "observed_at": "2026-03-14T09:00:30Z", "latitude": "20.1", "longitude": "86.1",
     "altitude_m": "9200", "speed_mps": "610", "heading_deg": "20", "platform_class": "fixed_wing"},
    # T2: slow, low, steady — drone/UAV signature, no supplied label
    {"track_ref": "T2", "observed_at": "2026-03-14T09:00:00Z", "latitude": "21.0", "longitude": "86.0",
     "altitude_m": "120", "speed_mps": "30", "heading_deg": "90"},
    {"track_ref": "T2", "observed_at": "2026-03-14T09:00:30Z", "latitude": "21.01", "longitude": "86.01",
     "altitude_m": "125", "speed_mps": "32", "heading_deg": "90"},
    # T3: very fast, very high, climbing steeply — ballistic signature
    {"track_ref": "T3", "observed_at": "2026-03-14T09:00:00Z", "latitude": "22.0", "longitude": "86.0",
     "altitude_m": "20000", "speed_mps": "950", "heading_deg": "180"},
    {"track_ref": "T3", "observed_at": "2026-03-14T09:00:30Z", "latitude": "22.1", "longitude": "86.0",
     "altitude_m": "23000", "speed_mps": "980", "heading_deg": "180"},
]


def _import(client, analyst, code="EX-TEST-CLASSIFY"):
    import io
    csv = "track_ref,observed_at,latitude,longitude,altitude_m,speed_mps,heading_deg,platform_class\n"
    for r in ROWS:
        csv += ",".join(str(r.get(k, "")) for k in
                        ("track_ref", "observed_at", "latitude", "longitude", "altitude_m",
                         "speed_mps", "heading_deg", "platform_class")) + "\n"
    return client.post(
        "/api/v1/exercises",
        data={"name": "Classify test", "code": code},
        files={"file": ("tracks.csv", io.BytesIO(csv.encode()), "text/csv")},
        headers=analyst,
    )


def test_import_still_never_infers(client, analyst):
    """The import boundary is unchanged: no label becomes inferred at upload."""
    sid = _import(client, analyst).json()["exercise_id"]
    tracks = client.get(f"/api/v1/exercises/{sid}/tracks", headers=analyst).json()
    t2 = next(t for t in tracks if t["track_ref"] == "T2")
    assert t2["platform_class"] == "unknown"
    assert t2["label_source"] == "unknown"


def test_classification_is_explicit_and_audited(client, analyst, admin):
    sid = _import(client, analyst).json()["exercise_id"]
    r = client.post(f"/api/v1/exercises/{sid}/classify", headers=analyst)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["track_count"] == 3
    assert body["method"] == "rule_signature_v1"
    assert all("features" in x and "ranking" in x for x in body["results"])

    events = client.get("/api/v1/audit", headers=admin).json()
    assert any(e["action"] == "exercise.classify" for e in events)


def test_supplied_label_is_not_overwritten(client, analyst):
    """Inference is stored separately; a supplied label stays supplied in the track."""
    sid = _import(client, analyst).json()["exercise_id"]
    client.post(f"/api/v1/exercises/{sid}/classify", headers=analyst)
    tracks = {t["track_ref"]: t for t in
              client.get(f"/api/v1/exercises/{sid}/tracks", headers=analyst).json()}
    assert tracks["T1"]["platform_class"] == "fixed_wing"
    assert tracks["T1"]["label_source"] == "provided"


def test_stored_classifications_carry_evidence_and_ranking(client, analyst):
    sid = _import(client, analyst).json()["exercise_id"]
    client.post(f"/api/v1/exercises/{sid}/classify", headers=analyst)
    rows = client.get(f"/api/v1/exercises/{sid}/classifications", headers=analyst).json()
    assert len(rows) == 3
    for row in rows:
        assert row["predicted_class"] in ("fighter", "uav", "ucav", "cruise_missile",
                                          "ballistic_missile", "drone", "swarm", "unknown")
        assert 0.0 <= row["confidence"] <= 1.0
        assert row["ranking"], "every assessment must expose its full ranking"
        assert row["evidence_observation_ids"], "every assessment must cite its observations"


def test_fast_high_climbing_track_scores_ballistic(client, analyst):
    sid = _import(client, analyst).json()["exercise_id"]
    result = client.post(f"/api/v1/exercises/{sid}/classify", headers=analyst).json()
    t3 = next(x for x in result["results"] if x["track_ref"] == "T3")
    assert t3["predicted_class"] == "ballistic_missile"
    assert t3["confidence"] > 0.7


def test_preview_does_not_store(client, analyst):
    sid = _import(client, analyst).json()["exercise_id"]
    tracks = client.get(f"/api/v1/exercises/{sid}/tracks", headers=analyst).json()
    tid = next(t for t in tracks if t["track_ref"] == "T2")["id"]
    r = client.get(f"/api/v1/exercises/{sid}/tracks/{tid}/classify", headers=analyst)
    assert r.status_code == 200, r.text
    assert r.json()["predicted_class"] in ("drone", "uav")
    stored = client.get(f"/api/v1/exercises/{sid}/classifications", headers=analyst).json()
    assert stored == [], "preview must not persist an assessment"


def test_other_tenant_cannot_classify(client, analyst, other_tenant):
    sid = _import(client, analyst).json()["exercise_id"]
    r = client.post(f"/api/v1/exercises/{sid}/classify", headers=other_tenant)
    assert r.status_code == 404


def test_features_and_scores_are_deterministic():
    """The same observations always produce the same features and ranking."""
    from datetime import datetime, timezone

    class O:
        def __init__(self, t, sp, alt, hd):
            self.observed_at = datetime.fromisoformat(t).replace(tzinfo=timezone.utc)
            self.speed_mps, self.altitude_m, self.heading_deg = sp, alt, hd
            self.id = t

    obs = [O("2026-01-01T00:00:00", 600, 9000, 0), O("2026-01-01T00:00:30", 610, 9100, 20)]
    a = extract_features(obs, 30)
    b = extract_features(obs, 30)
    assert a == b
    assert score_signatures(a) == score_signatures(b)
    assert a["observation_ids"] == ["2026-01-01T00:00:00", "2026-01-01T00:00:30"]
