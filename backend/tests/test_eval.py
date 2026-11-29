"""PS-1 §9: reliability and regression harness."""
from app.services.eval import CORPUS, CORPUS_VERSION, METHODS, reliability_report


def test_report_passes_and_names_its_versions(client, analyst):
    r = client.get("/api/v1/eval/reliability", headers=analyst)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "pass"
    assert body["corpus_version"] == CORPUS_VERSION
    assert body["methods"] == METHODS
    assert body["classification"]["accuracy"] == 1.0
    assert body["classification"]["correct"] == body["classification"]["labelled_cases"]


def test_every_corpus_case_is_covered_and_labelled(client, analyst):
    body = client.get("/api/v1/eval/reliability", headers=analyst).json()
    ids = {c["id"] for c in body["classification"]["cases"]}
    assert ids == {c["id"] for c in CORPUS}
    # Every well-separated kinematic class has a labelled case.
    expected = {c["expected"] for c in CORPUS if c["expected"]}
    assert expected == {
        "fighter", "uav", "ucav", "cruise_missile", "ballistic_missile", "drone",
    }
    # Swarm is a density signal and is asserted through the ranking.
    swarm = next(c for c in CORPUS if c.get("expect_in_ranking") == "swarm")
    row = next(c for c in body["classification"]["cases"] if c["id"] == swarm["id"])
    assert row["in_ranking"] is True
    assert row["passed"] is True


def test_determinism_and_consistency_checks_pass(client, analyst):
    body = client.get("/api/v1/eval/reliability", headers=analyst).json()
    assert body["determinism"] == {"classification_stable": True, "risk_stable": True}
    for check in body["prioritisation"]["checks"]:
        assert check["passed"], check["check"]
    assert body["prioritisation"]["near_score"] > body["prioritisation"]["far_score"]


def test_report_is_reproducible_across_calls(client, analyst):
    first = client.get("/api/v1/eval/reliability", headers=analyst).json()
    second = client.get("/api/v1/eval/reliability", headers=analyst).json()
    # generated_at differs, everything that measures the model must not.
    first.pop("generated_at")
    second.pop("generated_at")
    assert first == second


def test_report_requires_authentication(client):
    assert client.get("/api/v1/eval/reliability").status_code == 401


def test_report_states_its_boundary(client, analyst):
    body = client.get("/api/v1/eval/reliability", headers=analyst).json()
    assert "not a calibrated model evaluation" in body["boundary"].lower()
