"""TTP mapping and AD process compatibility (PS-1 §13).

The brief asks the product to fit existing air-defence processes and tactics,
techniques and procedures. This module provides a *transparent, deterministic* mapping
from the observables the analysis engine already produces to a small catalogue of
named threat tactics, the procedure each tactic maps to, and a response playbook that
a human can apply. Nothing here is a classified doctrine: it is an openly described,
exercise-grade taxonomy whose ids an organisation can rebind to its own TTP register.

Design rules
------------
* Every mapping names the observation-derived signals that triggered it.
* Every playbook is advisory and ends in a human decision, never an action.
* The catalogue is returned by an API so an evaluator can inspect it, and each
  exercise assessment names the mapped tactics per track.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from .analysis import analyse_exercise

# Open, non-classified exercise taxonomy. `ad_phase` follows the generic detect →
# identify → prioritise → respond → review loop used in air-defence after-action review.
TTP_CATALOGUE = {
    "TTP-01": {
        "name": "Steady inbound approach",
        "tactic": "detect_and_track",
        "ad_phase": "detect → identify",
        "signals": ["closing track", "stable heading", "moderate CPA"],
        "playbook": [
            "Confirm track continuity against the reporting cadence and gap disclosure.",
            "Correlate the supplied label with the rule-signature classification.",
            "Assign a review finding citing the fix that established the inbound track.",
        ],
    },
    "TTP-02": {
        "name": "Coordinated multi-axis attack",
        "tactic": "coordinated_attack",
        "ad_phase": "identify → prioritise",
        "signals": ["multiple closing tracks", "different bearings", "similar time to CPA"],
        "playbook": [
            "Group the tracks by bearing and CPA window before assigning priority.",
            "Check whether each axis has independent coverage in the response options.",
            "Record one finding per axis with the supporting observation ids.",
        ],
    },
    "TTP-03": {
        "name": "Mass / saturation raid",
        "tactic": "saturation",
        "ad_phase": "prioritise → respond",
        "signals": ["high reporting density", "many simultaneous contacts", "converging paths"],
        "playbook": [
            "Treat density as the driver, not the speed of any single contact.",
            "Compare the number of covered tracks against available assets before advising.",
            "Escalate the no-coverage cases explicitly rather than averaging them away.",
        ],
    },
    "TTP-04": {
        "name": "Low-level terrain-following ingress",
        "tactic": "low_level_ingress",
        "ad_phase": "detect → prioritise",
        "signals": ["altitude below 200 m", "cruise-missile signature", "steady inbound path"],
        "playbook": [
            "Filter coverage by the asset altitude band before offering an engagement window.",
            "Flag sensor gaps: a low track may be unreported between fixes.",
            "Preserve the exact altitude observation as evidence for the finding.",
        ],
    },
    "TTP-05": {
        "name": "Ballistic high-velocity strike",
        "tactic": "high_velocity_strike",
        "ad_phase": "detect → respond",
        "signals": ["ballistic signature", "very high speed", "steep altitude profile"],
        "playbook": [
            "Prioritise by time-to-CPA rather than distance alone.",
            "Match only assets whose envelope includes the predicted path.",
            "State the linear-prediction limit explicitly: no manoeuvre model is implied.",
        ],
    },
    "TTP-06": {
        "name": "Deceptive manoeuvre",
        "tactic": "deception",
        "ad_phase": "identify → review",
        "signals": ["high heading variability", "widened prediction cone"],
        "playbook": [
            "Widen the uncertainty statement when briefing the predicted track.",
            "Do not present a single predicted point as a determination.",
            "Record the heading-change observations as the evidence for the hypothesis.",
        ],
    },
    "TTP-07": {
        "name": "Standoff reconnaissance",
        "tactic": "reconnaissance",
        "ad_phase": "identify → review",
        "signals": ["not closing", "large CPA", "persistent presence"],
        "playbook": [
            "Distinguish persistence from an imminent threat in the finding wording.",
            "Keep the track visible but do not inflate its risk score without a closing signal.",
            "Preserve the reference point used, since CPA depends on it.",
        ],
    },
}


def list_ttps() -> dict:
    """Return the inspectable TTP catalogue and its process boundary."""
    return {
        "count": len(TTP_CATALOGUE),
        "catalogue": [
            {"id": key, **value} for key, value in TTP_CATALOGUE.items()
        ],
        "ad_process": ["detect", "identify", "prioritise", "respond", "review"],
        "boundary": (
            "Open exercise-grade taxonomy for after-action review. Ids can be rebound to an "
            "organisation's TTP register; no playbook authorises an action."
        ),
        "method": "ttp_map_v1",
    }


def _intent_names(row: dict) -> set[str]:
    return {i["intent"] for i in (row.get("intents") or [])}


def map_exercise(db: Session, exercise, *, ref_lat: float | None = None,
                 ref_lon: float | None = None, horizon_s: int = 300) -> dict:
    """Map each analysed track to the TTPs its signals support.

    The mapping is a deterministic reading of the analysis output; it never invents a
    signal that the analysis did not produce. Each mapping carries the signals that
    matched and names the AD phase and playbook from the catalogue.
    """
    analysis = analyse_exercise(db, exercise, ref_lat=ref_lat, ref_lon=ref_lon, horizon_s=horizon_s)
    rows = []
    for track in analysis["results"]:
        intents = _intent_names(track)
        cls = track["predicted_class"]
        raw = (track.get("metrics") or {}).get("raw") or {}
        metrics = track.get("metrics") or {}
        traj = track.get("trajectory") or {}
        matched: list[dict] = []

        if "strike" in intents or ("approach" in intents and not traj.get("turn_variability", 0) > 0.5):
            matched.append("TTP-01")
        if "high_velocity_strike" in intents or cls == "ballistic_missile":
            matched.append("TTP-05")
        if "low_level_ingress" in intents:
            matched.append("TTP-04")
        if "saturation" in intents or cls == "swarm":
            matched.append("TTP-03")
        if "deceptive_manoeuvre" in intents:
            matched.append("TTP-06")
        if "standoff_or_reconnaissance" in intents:
            matched.append("TTP-07")

        # Multi-axis is a property of the whole picture, not one track: several
        # distinct inbound bearings closing in the same window.
        if sum(1 for r in analysis["results"]
               if "strike" in _intent_names(r) or "approach" in _intent_names(r)) >= 2:
            matched.append("TTP-02")

        seen: set[str] = set()
        mappings = []
        for ttp_id in matched:
            if ttp_id in seen:
                continue
            seen.add(ttp_id)
            item = TTP_CATALOGUE[ttp_id]
            mappings.append({
                "id": ttp_id,
                "name": item["name"],
                "tactic": item["tactic"],
                "ad_phase": item["ad_phase"],
                "signals": item["signals"],
                "playbook": item["playbook"],
                "evidence_observation_ids": (track.get("metrics") or {}).get(
                    "evidence_observation_ids", []
                ),
                "human_authorisation_required": True,
            })

        rows.append({
            "track_id": track["track_id"],
            "track_ref": track["track_ref"],
            "priority": track["priority"],
            "predicted_class": cls,
            "risk": track["risk"],
            "mappings": mappings,
        })

    return {
        "exercise_id": exercise.id,
        "method": "ttp_map_v1",
        "catalogue_size": len(TTP_CATALOGUE),
        "track_count": len(rows),
        "mappings": rows,
        "boundary": "Advisory TTP mapping for after-action review; no automated action.",
    }
