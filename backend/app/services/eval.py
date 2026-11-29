"""Versioned reliability and regression harness (PS-1 §9).

The brief asks for high *reliability and consistency* in classification,
prioritisation and analysis. This module makes that measurable rather than asserted:

* a **versioned regression corpus** of feature vectors with the class each should
  produce, so a change to the scorer that shifts a decision is caught;
* **determinism checks** — the same input scored twice must produce byte-identical
  output;
* **consistency checks** on the prioritisation score — proximity must raise risk,
  class weight must order risk, and the level bands must be monotone.

Everything is computed in-process from the same pure functions the API uses
(``score_signatures`` and ``risk_assessment``), so the report cannot drift from the
live engine. The corpus version is part of every response; adding or re-labelling a
case must bump ``CORPUS_VERSION`` so a stored report is reproducible.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .analysis import risk_assessment
from .classification import FEATURE_RANGES, _norm, score_signatures

CORPUS_VERSION = "corpus_v1"
METHODS = {
    "classification": "rule_signature_v1",
    "risk": "weighted_score_v1",
    "analysis": "analysis_v1",
}

# Each case is a raw feature vector and the class the scorer should select. Values are
# chosen to sit inside the documented signature for the class (see classification.py).
CORPUS: list[dict] = [
    {
        "id": "fighter-fast-high-turning",
        "expected": "fighter",
        "raw": {"speed_mps": 620, "altitude_m": 16000, "turn_rate_dps": 18,
                "acceleration_mps2": 8},
        "note": "Fast, high, manoeuvring air-superiority profile.",
    },
    {
        "id": "uav-slow-medium",
        "expected": "uav",
        "raw": {"speed_mps": 180, "altitude_m": 9000, "turn_rate_dps": 10,
                "acceleration_mps2": 2},
        "note": "Slow, medium-altitude uncrewed profile.",
    },
    {
        "id": "ucav-medium-fast",
        "expected": "ucav",
        "raw": {"speed_mps": 450, "altitude_m": 12000, "turn_rate_dps": 20,
                "acceleration_mps2": 5},
        "note": "Faster uncrewed combat profile.",
    },
    {
        "id": "cruise-missile-low-fast",
        "expected": "cruise_missile",
        "raw": {"speed_mps": 450, "altitude_m": 100, "turn_rate_dps": 5,
                "acceleration_mps2": 1},
        "note": "Low, fast, near-constant heading ingress.",
    },
    {
        "id": "ballistic-fast-climbing",
        "expected": "ballistic_missile",
        "raw": {"speed_mps": 900, "altitude_m": 25000, "turn_rate_dps": 2,
                "acceleration_mps2": 30, "altitude_change_mps": 200},
        "note": "Very fast, very high, climbing ballistic profile.",
    },
    {
        "id": "drone-slow-low",
        "expected": "drone",
        "raw": {"speed_mps": 40, "altitude_m": 120, "turn_rate_dps": 12,
                "acceleration_mps2": 1},
        "note": "Slow, low, small platform.",
    },
    {
        # Swarm is a density signal, not a kinematic one: the scorer is expected to
        # surface it in the ranking rather than always rank it first. We assert that.
        "id": "swarm-high-reporting-density",
        "expected": None,
        "expect_in_ranking": "swarm",
        "raw": {"speed_mps": 150, "altitude_m": 4500, "reports_per_min": 10},
        "note": "High reporting density; swarm must appear in the ranking.",
    },
]


def _normalise(raw: dict) -> dict:
    return {
        key: round(_norm(key, value), 4)
        for key, value in raw.items()
        if key in FEATURE_RANGES and value is not None
    }


def _classify_raw(raw: dict) -> dict:
    """Score a raw feature vector exactly as the classifier does."""
    features = {"raw": dict(raw), "normalised": _normalise(raw)}
    scores = score_signatures(features)
    ranking = sorted(scores.items(), key=lambda kv: kv[1]["score"], reverse=True)
    predicted = ranking[0][0] if ranking and ranking[0][1]["score"] > 0 else "unknown"
    confidence = ranking[0][1]["score"] if predicted != "unknown" else 0.0
    runner_up = ranking[1] if len(ranking) > 1 else None
    margin = round(confidence - runner_up[1]["score"], 4) if runner_up else round(confidence, 4)
    return {
        "predicted_class": predicted,
        "confidence": round(confidence, 4),
        "margin": margin,
        "ranking": [{"class": c, **v} for c, v in ranking],
    }


def _risk(metrics: dict, features: dict, predicted_class: str = "ballistic_missile",
          confidence: float = 0.9) -> dict:
    return risk_assessment(predicted_class, confidence, metrics, features)


def _metrics(cpa_m: float, closing: bool, speed: float) -> dict:
    return {
        "available": True,
        "cpa_m": cpa_m,
        "closing": closing,
        "mean_speed_mps": speed,
        "distance_to_reference_m": max(cpa_m, 1000.0),
    }


def reliability_report() -> dict:
    """Run the corpus and consistency suite and return a pass/fail report."""
    cases: list[dict] = []
    correct = 0
    labelled = 0
    deterministic = True

    for item in CORPUS:
        first = _classify_raw(item["raw"])
        second = _classify_raw(item["raw"])
        stable = first == second
        deterministic = deterministic and stable

        in_ranking = None
        if item.get("expect_in_ranking"):
            classes = [r["class"] for r in first["ranking"]]
            in_ranking = item["expect_in_ranking"] in classes

        if item["expected"] is not None:
            labelled += 1
            ok = first["predicted_class"] == item["expected"]
            correct += 1 if ok else 0
        else:
            ok = bool(in_ranking)

        cases.append({
            "id": item["id"],
            "note": item["note"],
            "expected": item["expected"],
            "expect_in_ranking": item.get("expect_in_ranking"),
            "predicted_class": first["predicted_class"],
            "confidence": first["confidence"],
            "margin": first["margin"],
            "in_ranking": in_ranking,
            "passed": ok,
            "deterministic": stable,
            "ranking": first["ranking"],
        })

    accuracy = round(correct / labelled, 4) if labelled else 0.0

    # ---- prioritisation consistency -------------------------------------------
    features = {"raw": {"altitude_m": 25000}}
    near = _risk(_metrics(2000, True, 900), features)
    far = _risk(_metrics(48000, True, 900), features)
    not_closing = _risk(_metrics(2000, False, 900), features)
    drone_near = _risk(_metrics(2000, True, 900), features, predicted_class="drone",
                       confidence=0.9)
    low_threat = _risk(_metrics(49000, False, 40), features, predicted_class="drone")
    repeat = _risk(_metrics(2000, True, 900), features)

    proximity_monotonic = near["score"] > far["score"]
    closing_raises_risk = near["score"] > not_closing["score"]
    class_weight_orders = near["score"] > drone_near["score"]
    level_bands_ordered = (
        near["score"] > far["score"] > low_threat["score"]
        and near["level"] in ("critical", "high")
        and low_threat["level"] == "low"
    )
    risk_deterministic = near == repeat

    checks = [
        {"check": "risk rises as CPA closes", "passed": proximity_monotonic},
        {"check": "a closing track scores above a non-closing one", "passed": closing_raises_risk},
        {"check": "a ballistic class outranks a drone at equal geometry", "passed": class_weight_orders},
        {"check": "risk level bands are monotone from near to far to low", "passed": level_bands_ordered},
        {"check": "risk scoring is deterministic", "passed": risk_deterministic},
    ]

    all_cases_passed = all(c["passed"] for c in cases)
    all_checks_passed = all(c["passed"] for c in checks)
    status = "pass" if (all_cases_passed and all_checks_passed and deterministic) else "fail"

    return {
        "corpus_version": CORPUS_VERSION,
        "methods": dict(METHODS),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "classification": {
            "total_cases": len(cases),
            "labelled_cases": labelled,
            "correct": correct,
            "accuracy": accuracy,
            "cases": cases,
        },
        "prioritisation": {
            "checks": checks,
            "near_score": near["score"],
            "far_score": far["score"],
            "low_score": low_threat["score"],
            "near_level": near["level"],
            "far_level": far["level"],
            "low_level": low_threat["level"],
        },
        "determinism": {
            "classification_stable": deterministic,
            "risk_stable": risk_deterministic,
        },
        "status": status,
        "boundary": (
            "Regression harness over an open synthetic corpus. Accuracy measures agreement "
            "with the documented rule signatures, not field performance; it is not a "
            "calibrated model evaluation against real labelled tracks."
        ),
    }
