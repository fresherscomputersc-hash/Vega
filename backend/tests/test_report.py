"""The report's central claim: every statement resolves to a stored row.

If these tests pass, "source traceability" is a measured property. If they fail, it is a
sentence on a slide. Each test therefore pins one number a reviewer would check rather than
one implementation detail.
"""
import csv
import io

import pytest

ROWS = [
    {"track_ref": "T1", "observed_at": "2026-03-14T09:00:00Z", "latitude": "20.10",
     "longitude": "86.00", "platform_class": "fixed_wing", "altitude_m": "900", "speed_mps": "210"},
    {"track_ref": "T1", "observed_at": "2026-03-14T09:00:30Z", "latitude": "20.11",
     "longitude": "86.01", "platform_class": "fixed_wing", "altitude_m": "940", "speed_mps": "208"},
    {"track_ref": "T2", "observed_at": "2026-03-14T09:00:00Z", "latitude": "20.20",
     "longitude": "86.10", "platform_class": "rotary", "altitude_m": "300", "speed_mps": "80"},
]


def _csv(rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode()


def _import(client, headers, code):
    r = client.post(
        "/api/v1/exercises",
        headers=headers,
        data={"name": "Report Test Exercise", "code": code, "stale_after_s": "20"},
        files={"file": ("exercise.csv", _csv(ROWS), "text/csv")},
    )
    assert r.status_code == 200, r.text
    return r.json()["exercise_id"]


def _observations(client, headers, exercise_id):
    tracks = client.get(f"/api/v1/exercises/{exercise_id}/tracks", headers=headers).json()
    out = []
    for track in tracks:
        detail = client.get(
            f"/api/v1/exercises/{exercise_id}/tracks/{track['id']}", headers=headers
        ).json()
        out.extend(detail["observations"])
    return out


def _approve(client, reviewer, review_id, finding_id):
    r = client.post(f"/api/v1/reviews/{review_id}/findings/{finding_id}/review",
                    headers=reviewer, params={"decision": "approved"})
    assert r.status_code == 200, r.text
    return r.json()


def test_only_approved_statements_enter_the_report(client, analyst, reviewer):
    exercise_id = _import(client, analyst, code="EX-REP-APPROVED")
    obs = _observations(client, analyst, exercise_id)

    review_id = client.post("/api/v1/reviews", headers=analyst,
                            json={"title": "Two findings", "exercise_id": exercise_id}).json()["id"]

    approved = client.post(f"/api/v1/reviews/{review_id}/findings", headers=analyst,
                           json={"title": "T1 reported twice", "kind": "evidence",
                                 "evidence_refs": [{"kind": "observation", "id": obs[0]["id"]}]}
                           ).json()
    client.post(f"/api/v1/reviews/{review_id}/findings", headers=analyst,
                json={"title": "T2 appeared once", "kind": "evidence",
                      "evidence_refs": [{"kind": "observation", "id": obs[-1]["id"]}]})
    _approve(client, reviewer, review_id, approved["id"])

    report = client.get(f"/api/v1/reviews/{review_id}/report", headers=analyst).json()
    assert len(report["statements"]) == 1
    assert report["statements"][0]["id"] == approved["id"]
    assert report["excluded"]["pending"] == 1


def test_statement_carries_the_verbatim_stored_row(client, analyst, reviewer):
    exercise_id = _import(client, analyst, code="EX-REP-VERBATIM")
    obs = _observations(client, analyst, exercise_id)
    first = obs[0]

    review_id = client.post("/api/v1/reviews", headers=analyst,
                            json={"title": "Verbatim", "exercise_id": exercise_id}).json()["id"]
    finding = client.post(f"/api/v1/reviews/{review_id}/findings", headers=analyst,
                          json={"title": "A fix exists", "kind": "evidence",
                                "evidence_refs": [{"kind": "observation", "id": first["id"]}]}
                          ).json()
    _approve(client, reviewer, review_id, finding["id"])

    report = client.get(f"/api/v1/reviews/{review_id}/report", headers=analyst).json()
    row = report["statements"][0]["citations"]["resolved"][0]
    assert row["id"] == first["id"]
    assert row["observed_at"] == first["observed_at"]
    assert row["latitude"] == first["latitude"]
    assert row["longitude"] == first["longitude"]
    assert row["altitude_m"] == first["altitude_m"]


def test_traceability_arithmetic_for_a_fully_cited_report(client, analyst, reviewer):
    exercise_id = _import(client, analyst, code="EX-REP-FULL")
    obs = _observations(client, analyst, exercise_id)
    review_id = client.post("/api/v1/reviews", headers=analyst,
                            json={"title": "Full", "exercise_id": exercise_id}).json()["id"]
    finding = client.post(f"/api/v1/reviews/{review_id}/findings", headers=analyst,
                          json={"title": "Cited", "kind": "evidence",
                                "evidence_refs": [{"kind": "observation", "id": obs[0]["id"]}]}
                          ).json()
    _approve(client, reviewer, review_id, finding["id"])

    trace = client.get(f"/api/v1/reviews/{review_id}/report", headers=analyst).json()["traceability"]
    assert trace["statements"] == 1
    assert trace["traceable"] == 1
    assert trace["untraceable"] == 0
    assert trace["share"] == 1.0
    assert trace["complete"] is True


def test_partial_traceability_is_reported_not_hidden(client, analyst, reviewer):
    """Approve a finding, then delete one of its rows. The report must say so.

    This is the case the whole design exists for: approval is a decision about a moment, and
    the data can move underneath it.
    """
    exercise_id = _import(client, analyst, code="EX-REP-PARTIAL")
    obs = _observations(client, analyst, exercise_id)
    assert len(obs) >= 2
    keep, drop = obs[0], obs[1]

    review_id = client.post("/api/v1/reviews", headers=analyst,
                            json={"title": "Partial", "exercise_id": exercise_id}).json()["id"]
    finding = client.post(f"/api/v1/reviews/{review_id}/findings", headers=analyst,
                          json={"title": "Two fixes", "kind": "evidence",
                                "evidence_refs": [
                                    {"kind": "observation", "id": keep["id"]},
                                    {"kind": "observation", "id": drop["id"]},
                                ]}).json()
    _approve(client, reviewer, review_id, finding["id"])

    # Remove one cited row behind the API's back, as a data retention job would.
    from app.db import SessionLocal
    from app.models import Observation
    session = SessionLocal()
    try:
        session.query(Observation).filter(Observation.id == drop["id"]).delete()
        session.commit()
    finally:
        session.close()

    report = client.get(f"/api/v1/reviews/{review_id}/report", headers=analyst).json()
    trace = report["traceability"]
    assert trace["statements"] == 1
    assert trace["traceable"] == 0
    assert trace["untraceable"] == 1
    assert trace["complete"] is False
    assert trace["citations_unresolved"] == 1

    statement = report["statements"][0]
    assert statement["traceable"] is False
    assert statement["citations"]["unresolved"], "the dead citation must survive into the payload"
    assert statement["citations"]["unresolved"][0]["ref"]["id"] == drop["id"]


def test_another_tenant_gets_404_from_the_report(client, analyst, other_tenant):
    review_id = client.post("/api/v1/reviews", headers=analyst,
                            json={"title": "Private review"}).json()["id"]
    assert client.get(f"/api/v1/reviews/{review_id}/report", headers=other_tenant).status_code == 404
    assert client.get(f"/api/v1/reviews/{review_id}/report.md", headers=other_tenant).status_code == 404


def test_empty_review_reports_a_full_share_not_a_zero(client, analyst):
    review_id = client.post("/api/v1/reviews", headers=analyst,
                            json={"title": "Nothing yet"}).json()["id"]
    report = client.get(f"/api/v1/reviews/{review_id}/report", headers=analyst).json()
    assert report["statements"] == []
    assert report["traceability"]["statements"] == 0
    assert report["traceability"]["share"] == 1.0
    assert report["traceability"]["complete"] is True


def test_markdown_carries_the_share_and_the_statement(client, analyst, reviewer):
    exercise_id = _import(client, analyst, code="EX-REP-MD")
    obs = _observations(client, analyst, exercise_id)
    review_id = client.post("/api/v1/reviews", headers=analyst,
                            json={"title": "Printable review", "exercise_id": exercise_id}).json()["id"]
    finding = client.post(f"/api/v1/reviews/{review_id}/findings", headers=analyst,
                          json={"title": "A distinctive statement title", "kind": "evidence",
                                "evidence_refs": [{"kind": "observation", "id": obs[0]["id"]}]}
                          ).json()
    _approve(client, reviewer, review_id, finding["id"])

    r = client.get(f"/api/v1/reviews/{review_id}/report.md", headers=analyst)
    assert r.status_code == 200, r.text
    assert "text/markdown" in r.headers["content-type"]
    body = r.text
    assert "Traceability: 1 of 1 statements resolve to stored rows (100%)" in body
    assert "A distinctive statement title" in body
    assert "<html" not in body.lower()


def test_analyst_may_not_preview_undecided_statements(client, analyst):
    review_id = client.post("/api/v1/reviews", headers=analyst,
                            json={"title": "Preview gate"}).json()["id"]
    r = client.get(f"/api/v1/reviews/{review_id}/report",
                   headers=analyst, params={"include_pending": "true"})
    assert r.status_code == 403


def test_seeded_review_compiles(client, analyst, reviewer):
    """The out-of-the-box review must produce a real report, not an empty shell."""
    reviews = client.get("/api/v1/reviews", headers=analyst).json()
    seeded = next((r for r in reviews if r["title"].startswith("EX-ALPHA review")), None)
    assert seeded is not None

    body = client.get(f"/api/v1/reviews/{seeded['id']}", headers=analyst).json()
    cited = [f for f in body["findings"] if f["evidence_refs"]]
    assert cited, "the seeded review should contain a cited finding"

    _approve(client, reviewer, seeded["id"], cited[0]["id"])

    report = client.get(f"/api/v1/reviews/{seeded['id']}/report", headers=analyst).json()
    assert report["exercise"] is not None
    assert report["exercise"]["observation_count"] > 0
    assert report["traceability"]["statements"] >= 1
    assert report["traceability"]["citations_resolved"] >= 1


def test_a_review_cannot_close_around_an_undecided_assertion(client, analyst, reviewer):
    """Closing is the moment a report becomes signable. An undecided assertion blocks it."""
    exercise_id = _import(client, analyst, code="EX-REP-CLOSE")
    obs = _observations(client, analyst, exercise_id)
    review_id = client.post("/api/v1/reviews", headers=analyst,
                            json={"title": "Close gate", "exercise_id": exercise_id}).json()["id"]

    finding = client.post(f"/api/v1/reviews/{review_id}/findings", headers=analyst,
                          json={"title": "Undecided assertion", "kind": "evidence",
                                "evidence_refs": [{"kind": "observation", "id": obs[0]["id"]}]}
                          ).json()

    blocked = client.post(f"/api/v1/reviews/{review_id}/status", headers=reviewer,
                          params={"status": "closed"})
    assert blocked.status_code == 400
    assert "not approved" in blocked.json()["detail"]

    # An assumption does not assert anything, so it does not hold the review open.
    assumption = client.post(f"/api/v1/reviews/{review_id}/findings", headers=analyst,
                             json={"title": "A guess", "kind": "assumption", "evidence_refs": []}
                             ).json()
    client.post(f"/api/v1/reviews/{review_id}/findings/{assumption['id']}/review",
                headers=reviewer, params={"decision": "rejected"})

    _approve(client, reviewer, review_id, finding["id"])
    ok = client.post(f"/api/v1/reviews/{review_id}/status", headers=reviewer,
                     params={"status": "closed"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "closed"

    # A closed review accepts no new findings: the report has been signed.
    late = client.post(f"/api/v1/reviews/{review_id}/findings", headers=analyst,
                       json={"title": "Too late", "kind": "evidence",
                             "evidence_refs": [{"kind": "observation", "id": obs[0]["id"]}]})
    assert late.status_code == 400
    assert "closed" in late.json()["detail"]


def test_analyst_cannot_change_review_status(client, analyst):
    review_id = client.post("/api/v1/reviews", headers=analyst,
                            json={"title": "Status permissions"}).json()["id"]
    r = client.post(f"/api/v1/reviews/{review_id}/status", headers=analyst,
                    params={"status": "in_review"})
    assert r.status_code == 403
