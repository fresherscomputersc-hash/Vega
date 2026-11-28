"""PS-1 §6.2 / §7: threat-manifestation scenario library and training mode."""
import pytest

from app import models  # noqa: F401
from app.services.scenarios import SCENARIOS, generate_scenario


def test_library_lists_all_archetypes(client, analyst):
    r = client.get("/api/v1/scenarios", headers=analyst)
    assert r.status_code == 200, r.text
    body = r.json()
    names = {s["archetype"] for s in body["scenarios"]}
    assert names == set(SCENARIOS)
    assert body["count"] == len(SCENARIOS)


def test_preview_is_deterministic_and_synthetic(client, analyst):
    path = "/api/v1/scenarios/preview?archetype=swarm_saturation&steps=4"
    a = client.post(path, headers=analyst).json()
    b = client.post(path, headers=analyst).json()
    assert a == b
    assert a["is_synthetic"] is True
    assert a["track_count"] == 12
    assert a["observation_count"] == 48


def test_all_archetypes_generate_valid_rows(client, analyst):
    for archetype in SCENARIOS:
        r = client.post(f"/api/v1/scenarios/preview?archetype={archetype}&steps=5", headers=analyst)
        assert r.status_code == 200, (archetype, r.text)
        body = r.json()
        assert body["observation_count"] > 0
        for row in body["rows"]:
            assert -90 <= row["latitude"] <= 90
            assert -180 <= row["longitude"] <= 180
            assert row["speed_mps"] > 0
            assert row["altitude_m"] >= 0


def test_unknown_archetype_is_refused(client, analyst):
    r = client.post("/api/v1/scenarios/preview?archetype=not_a_scenario", headers=analyst)
    assert r.status_code == 400


def test_materialise_creates_a_normal_exercise(client, analyst, admin):
    r = client.post(
        "/api/v1/scenarios/materialise?archetype=multi_axis&steps=6&name=Training%20multi-axis",
        headers=analyst,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    sid = body["exercise_id"]
    assert body["archetype"] == "multi_axis"
    assert body["tracks"] == 3
    assert body["rows_accepted"] == 18

    # The scenario is a normal exercise: replay, classification, analysis and audit work.
    assert client.get(f"/api/v1/exercises/{sid}/replay", headers=analyst).status_code == 200
    assert client.post(f"/api/v1/exercises/{sid}/classify", headers=analyst).status_code == 200
    assert client.get(f"/api/v1/exercises/{sid}/analysis", headers=analyst).status_code == 200
    events = client.get("/api/v1/audit", headers=admin).json()
    assert any(e["action"] == "scenario.materialise" for e in events)


def test_materialise_requires_write_role(client, reviewer):
    r = client.post("/api/v1/scenarios/materialise?archetype=single_axis", headers=reviewer)
    assert r.status_code == 403


def test_scenario_library_is_pure():
    """Generating a scenario must not touch the database."""
    a = generate_scenario("steep_ballistic", steps=3)
    b = generate_scenario("steep_ballistic", steps=3)
    assert a == b
    assert a["rows"][-1]["altitude_m"] < a["rows"][0]["altitude_m"]
