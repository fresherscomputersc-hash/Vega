"""PS-1 §6.5 / §11: AD coverage, engagement windows and decision-ready responses."""
import pytest

from app import models  # noqa: F401

from .test_classification import _import


def test_seeded_exercise_has_synthetic_assets(client, analyst):
    exercises = client.get("/api/v1/exercises", headers=analyst).json()
    ex = next(e for e in exercises if e.get("code") == "EX-ALPHA")
    assets = client.get(f"/api/v1/exercises/{ex['id']}/assets", headers=analyst).json()
    assert len(assets) >= 2
    assert all(a["is_synthetic"] for a in assets)


def test_coverage_lists_assets_and_windows(client, analyst):
    exercises = client.get("/api/v1/exercises", headers=analyst).json()
    ex = next(e for e in exercises if e.get("code") == "EX-ALPHA")
    client.post(f"/api/v1/exercises/{ex['id']}/classify", headers=analyst)
    r = client.get(f"/api/v1/exercises/{ex['id']}/coverage", headers=analyst)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["asset_count"] >= 2
    assert body["method"] == "coverage_v1"
    for asset in body["assets"]:
        assert asset["engagement_radius_m"] > 0
        assert asset["altitude_band_m"][0] <= asset["altitude_band_m"][1]
        for covered in asset["covered_tracks"]:
            assert covered["windows"]
            assert all(w["distance_m"] <= asset["engagement_radius_m"] for w in covered["windows"])


def test_responses_are_ranked_and_advisory(client, analyst):
    exercises = client.get("/api/v1/exercises", headers=analyst).json()
    ex = next(e for e in exercises if e.get("code") == "EX-ALPHA")
    client.post(f"/api/v1/exercises/{ex['id']}/classify", headers=analyst)
    r = client.get(f"/api/v1/exercises/{ex['id']}/responses", headers=analyst)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["option_count"] == 3
    assert "No assignment, firing, guidance or automated action" in body["boundary"]
    priorities = [o["priority"] for o in body["options"]]
    assert priorities == sorted(priorities)
    for option in body["options"]:
        assert option["human_authorisation_required"] is True
        assert option["recommendation"]["status"] in ("respond", "no_coverage")
        assert option["recommendation"]["rationale"]


def test_add_asset_and_reflect_in_coverage(client, analyst):
    sid = _import(client, analyst, code="EX-TEST-DEFENCE").json()["exercise_id"]
    r = client.post(
        f"/api/v1/exercises/{sid}/assets?ref=TEST-SAM&asset_type=sam"
        "&latitude=20.5&longitude=86.0&engagement_radius_m=100000",
        headers=analyst,
    )
    assert r.status_code == 200, r.text
    assets = client.get(f"/api/v1/exercises/{sid}/assets", headers=analyst).json()
    assert any(a["ref"] == "TEST-SAM" for a in assets)
    coverage = client.get(f"/api/v1/exercises/{sid}/coverage", headers=analyst).json()
    assert any(a["ref"] == "TEST-SAM" for a in coverage["assets"])


def test_duplicate_asset_is_refused(client, analyst):
    sid = _import(client, analyst, code="EX-TEST-DUPASSET").json()["exercise_id"]
    path = (f"/api/v1/exercises/{sid}/assets?ref=SAME&latitude=20&longitude=86")
    assert client.post(path, headers=analyst).status_code == 200
    assert client.post(path, headers=analyst).status_code == 409


def test_add_asset_requires_write_role(client, reviewer):
    exercises = client.get("/api/v1/exercises", headers=reviewer).json()
    ex = exercises[0]
    r = client.post(
        f"/api/v1/exercises/{ex['id']}/assets?ref=NOPE&latitude=20&longitude=86",
        headers=reviewer,
    )
    assert r.status_code == 403


def test_other_tenant_cannot_read_coverage(client, analyst, other_tenant):
    sid = _import(client, analyst, code="EX-TEST-TENANT-DEF").json()["exercise_id"]
    assert client.get(f"/api/v1/exercises/{sid}/coverage", headers=other_tenant).status_code == 404
