"""PS-1 §6.3/§6.4: quantitative analysis, risk, trajectory, intent and priority."""
import pytest

from app import models  # noqa: F401
from app.services.analysis import predict_trajectory, quantitative_metrics, risk_assessment

from .test_classification import ROWS, _import


def test_metrics_are_measurable_and_cited(client, analyst):
    sid = _import(client, analyst, code="EX-TEST-ANALYSIS").json()["exercise_id"]
    r = client.get(f"/api/v1/exercises/{sid}/analysis?ref_lat=20.5&ref_lon=86.0", headers=analyst)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["reference_point"]["source"] == "caller_supplied"
    assert body["track_count"] == 3
    for row in body["results"]:
        assert row["metrics"]["available"]
        assert row["metrics"]["evidence_observation_ids"], "metrics must cite their observations"
        assert row["metrics"]["distance_to_reference_m"] >= 0
        assert row["metrics"]["cpa_m"] >= 0


def test_trajectory_has_uncertainty_cone_and_evidence(client, analyst):
    sid = _import(client, analyst, code="EX-TEST-TRAJ").json()["exercise_id"]
    body = client.get(f"/api/v1/exercises/{sid}/analysis?horizon_s=120", headers=analyst).json()
    for row in body["results"]:
        traj = row["trajectory"]
        assert traj["available"]
        assert traj["model"] == "linear_enu_v1"
        assert len(traj["points"]) == 6
        assert all(p["uncertainty_m"] > 0 for p in traj["points"])
        assert traj["points"][0]["uncertainty_m"] <= traj["points"][-1]["uncertainty_m"]
        assert traj["evidence_observation_ids"]


def test_risk_is_ranked_and_explainable(client, analyst):
    sid = _import(client, analyst, code="EX-TEST-RISK").json()["exercise_id"]
    client.post(f"/api/v1/exercises/{sid}/classify", headers=analyst)
    body = client.get(f"/api/v1/exercises/{sid}/analysis?ref_lat=22.0&ref_lon=86.0",
                      headers=analyst).json()
    scores = [row["risk"]["score"] for row in body["results"]]
    assert scores == sorted(scores, reverse=True), "results must be priority-ranked"
    assert [row["priority"] for row in body["results"]] == [1, 2, 3]
    for row in body["results"]:
        assert row["risk"]["method"] == "weighted_score_v1"
        assert row["risk"]["components"]


def test_intents_carry_evidence(client, analyst):
    sid = _import(client, analyst, code="EX-TEST-INTENT").json()["exercise_id"]
    client.post(f"/api/v1/exercises/{sid}/classify", headers=analyst)
    body = client.get(f"/api/v1/exercises/{sid}/analysis?ref_lat=22.0&ref_lon=86.0",
                      headers=analyst).json()
    t3 = next(r for r in body["results"] if r["track_ref"] == "T3")
    assert t3["predicted_class"] == "ballistic_missile"
    assert any(h["intent"] == "high_velocity_strike" for h in t3["intents"])
    assert all(h["evidence"] for h in t3["intents"])


def test_analysis_is_deterministic(client, analyst):
    sid = _import(client, analyst, code="EX-TEST-DET").json()["exercise_id"]
    path = f"/api/v1/exercises/{sid}/analysis?ref_lat=20.5&ref_lon=86.0"
    a = client.get(path, headers=analyst).json()
    b = client.get(path, headers=analyst).json()
    # Timestamps of assessment are not stored here; both payloads must be identical.
    assert a == b


def test_other_tenant_cannot_analyse(client, analyst, other_tenant):
    sid = _import(client, analyst, code="EX-TEST-TENANT").json()["exercise_id"]
    assert client.get(f"/api/v1/exercises/{sid}/analysis", headers=other_tenant).status_code == 404


def test_risk_levels_are_bounded():
    metrics = {"available": True, "cpa_m": 100.0, "closing": True, "mean_speed_mps": 900}
    features = {"raw": {"altitude_m": 100}}
    high = risk_assessment("ballistic_missile", 0.9, metrics, features)
    low = risk_assessment("drone", 0.2, {"available": True, "cpa_m": 90000,
                                          "closing": False, "mean_speed_mps": 20}, {})
    assert 0 <= high["score"] <= 100 and 0 <= low["score"] <= 100
    assert high["score"] > low["score"]
    assert high["level"] in ("critical", "high")
    assert low["level"] in ("low", "medium")


def test_prediction_handles_empty_and_single_fix():
    assert predict_trajectory([], 300)["available"] is False

    class O:
        id = "one"
        latitude = 20.0
        longitude = 86.0
        observed_at = None
        heading_deg = None

    p = predict_trajectory([O()], 300)
    assert p["available"] is True
    assert p["speed_mps"] == 0
