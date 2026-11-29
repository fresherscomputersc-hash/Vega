"""PS-1 §13: TTP mapping and AD process compatibility."""
from app.services.ttp import TTP_CATALOGUE, map_exercise

from .test_classification import _import


def test_catalogue_is_inspectable(client, analyst):
    r = client.get("/api/v1/ttps", headers=analyst)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["count"] == len(TTP_CATALOGUE)
    assert body["ad_process"] == ["detect", "identify", "prioritise", "respond", "review"]
    ids = {t["id"] for t in body["catalogue"]}
    assert ids == set(TTP_CATALOGUE)
    for item in body["catalogue"]:
        assert item["signals"]
        assert item["playbook"]


def test_exercise_mapping_needs_classification_and_is_explainable(client, analyst):
    sid = _import(client, analyst, code="EX-TEST-TTP").json()["exercise_id"]
    client.post(f"/api/v1/exercises/{sid}/classify", headers=analyst)
    r = client.get(f"/api/v1/exercises/{sid}/ttp", headers=analyst)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["method"] == "ttp_map_v1"
    assert body["track_count"] == 3
    assert "no automated action" in body["boundary"].lower()
    for row in body["mappings"]:
        assert row["priority"] >= 1
        for mapping in row["mappings"]:
            assert mapping["id"] in TTP_CATALOGUE
            assert mapping["ad_phase"]
            assert mapping["human_authorisation_required"] is True
            assert "evidence_observation_ids" in mapping


def test_mapping_reflects_ballistic_and_low_level_signatures(client, analyst):
    sid = _import(client, analyst, code="EX-TEST-TTP-SIG").json()["exercise_id"]
    client.post(f"/api/v1/exercises/{sid}/classify", headers=analyst)
    body = client.get(f"/api/v1/exercises/{sid}/ttp", headers=analyst).json()
    by_ref = {row["track_ref"]: row for row in body["mappings"]}
    # T3 in the shared fixture is a very fast, high, climbing track.
    assert any(m["id"] == "TTP-05" for m in by_ref["T3"]["mappings"])
    # T2 is slow and low.
    assert any(m["id"] == "TTP-04" for m in by_ref["T2"]["mappings"]) or \
        any(m["id"] in ("TTP-01", "TTP-07") for m in by_ref["T2"]["mappings"])


def test_mapping_is_deterministic(client, analyst):
    sid = _import(client, analyst, code="EX-TEST-TTP-DET").json()["exercise_id"]
    client.post(f"/api/v1/exercises/{sid}/classify", headers=analyst)
    a = client.get(f"/api/v1/exercises/{sid}/ttp", headers=analyst).json()
    b = client.get(f"/api/v1/exercises/{sid}/ttp", headers=analyst).json()
    assert a["mappings"] == b["mappings"]


def test_tenant_isolation_on_mapping(client, analyst, other_tenant):
    sid = _import(client, analyst, code="EX-TEST-TTP-TENANT").json()["exercise_id"]
    assert client.get(f"/api/v1/exercises/{sid}/ttp", headers=other_tenant).status_code == 404
