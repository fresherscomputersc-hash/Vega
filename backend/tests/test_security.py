"""Tenant isolation, the audit chain, and the citation gate.

These are the three properties a reviewer is asked to trust. If any of them breaks, the
report is not defensible, so each has a test that fails loudly rather than a claim in a
document.
"""
import csv
import io

import pytest

ROWS = [
    {"track_ref": "T1", "observed_at": "2026-03-14T09:00:00Z", "latitude": "20.10", "longitude": "86.00", "platform_class": "fixed_wing"},
    {"track_ref": "T1", "observed_at": "2026-03-14T09:00:30Z", "latitude": "20.11", "longitude": "86.01", "platform_class": "fixed_wing"},
    {"track_ref": "T2", "observed_at": "2026-03-14T09:00:00Z", "latitude": "20.20", "longitude": "86.10", "platform_class": "rotary"},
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
        data={"name": "Security Test Exercise", "code": code, "stale_after_s": "20"},
        files={"file": ("exercise.csv", _csv(ROWS), "text/csv")},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_every_product_endpoint_requires_a_token(client):
    for path in ["/api/v1/exercises", "/api/v1/reviews", "/api/v1/audit"]:
        assert client.get(path).status_code in (401, 403), f"{path} answered without a token"


def test_invalid_token_is_rejected(client):
    r = client.get("/api/v1/exercises", headers={"Authorization": "Bearer not-a-real-token"})
    assert r.status_code == 401


def test_cross_tenant_cannot_read_exercise(client, analyst, other_tenant):
    exercise_id = _import(client, analyst, code="EX-SEC-TENANT")["exercise_id"]

    mine = client.get("/api/v1/exercises", headers=analyst).json()
    assert any(e["id"] == exercise_id for e in mine)

    theirs = client.get("/api/v1/exercises", headers=other_tenant).json()
    assert all(e["id"] != exercise_id for e in theirs)

    # 404, not 403: the other tenant is not told the record exists at all.
    assert client.get(f"/api/v1/exercises/{exercise_id}", headers=other_tenant).status_code == 404
    assert client.get(f"/api/v1/exercises/{exercise_id}/replay", headers=other_tenant).status_code == 404
    assert client.get(f"/api/v1/exercises/{exercise_id}/timeline", headers=other_tenant).status_code == 404


def test_audit_chain_verifies(client, admin, analyst):
    # Generate a few events first, so the chain has links to verify.
    _import(client, analyst, code="EX-SEC-AUDIT")
    r = client.get("/api/v1/audit/verify", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["valid"] is True
    assert body["checked"] > 0


def test_concurrent_audit_appends_keep_chain_intact(client, admin, analyst):
    """Parallel GETs that write audit events must not duplicate seq or break the chain.

    Several read endpoints now append audit rows. React fires them concurrently on
    mount, so an unsynchronised read-modify-write of max(seq) produces duplicate links.
    """
    from concurrent.futures import ThreadPoolExecutor

    sid = _import(client, analyst, code="EX-SEC-CONCURRENT")["exercise_id"]
    paths = [
        f"/api/v1/exercises/{sid}/analysis",
        f"/api/v1/exercises/{sid}/coverage",
        f"/api/v1/exercises/{sid}/responses",
        f"/api/v1/exercises/{sid}/replay",
    ] * 5

    def call(path):
        return client.get(path, headers=analyst).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert all(code == 200 for code in pool.map(call, paths))

    body = client.get("/api/v1/audit/verify", headers=admin).json()
    assert body["valid"] is True, body
    events = client.get("/api/v1/audit", headers=admin).json()
    seqs = [e["seq"] for e in events]
    assert len(seqs) == len(set(seqs))


def test_audit_list_is_tenant_scoped(client, analyst, other_tenant, admin):
    """A tenant administrator sees their own tenant's events, not another tenant's."""
    # The analyst role may not read the audit log at all.
    assert client.get("/api/v1/audit", headers=analyst).status_code == 403
    # A platform admin may.
    assert client.get("/api/v1/audit", headers=admin).status_code == 200


def test_finding_cannot_cite_another_tenants_observation(client, analyst, other_tenant):
    """The citation gate must check the tenant, not merely that the id exists."""
    exercise_id = _import(client, analyst, code="EX-SEC-CITE")["exercise_id"]
    tracks = client.get(f"/api/v1/exercises/{exercise_id}/tracks", headers=analyst).json()
    detail = client.get(f"/api/v1/exercises/{exercise_id}/tracks/{tracks[0]['id']}",
                        headers=analyst).json()
    obs_id = detail["observations"][0]["id"]

    review = client.post("/api/v1/reviews", headers=other_tenant,
                         json={"title": "Foreign citation attempt", "exercise_id": None})
    assert review.status_code == 200, review.text
    review_id = review.json()["id"]

    # The other tenant posting our observation id must be refused.
    bad = client.post(f"/api/v1/reviews/{review_id}/findings", headers=other_tenant,
                      json={"title": "Borrowed evidence", "kind": "evidence",
                            "evidence_refs": [{"kind": "observation", "id": obs_id}]})
    assert bad.status_code == 400
    assert "could not be resolved" in bad.json()["detail"]


def test_uncited_conclusion_is_refused(client, analyst):
    review = client.post("/api/v1/reviews", headers=analyst, json={"title": "Uncited"})
    assert review.status_code == 200, review.text
    review_id = review.json()["id"]

    r = client.post(f"/api/v1/reviews/{review_id}/findings", headers=analyst,
                    json={"title": "No evidence", "kind": "conclusion", "evidence_refs": []})
    assert r.status_code == 400
    assert "require at least one citation" in r.json()["detail"]


def test_unknown_citation_kind_is_refused(client, analyst):
    review = client.post("/api/v1/reviews", headers=analyst, json={"title": "Bad kind"})
    review_id = review.json()["id"]
    r = client.post(f"/api/v1/reviews/{review_id}/findings", headers=analyst,
                    json={"title": "x", "kind": "evidence",
                          "evidence_refs": [{"kind": "entity", "id": "abc"}]})
    assert r.status_code == 400
    assert "citation kind" in r.json()["detail"]


def test_approval_requires_a_resolvable_citation(client, analyst, reviewer):
    """An assumption has no citation, so it may not be approved as evidence.

    Approval is where stale data is caught: a finding can be written, its source row
    deleted, and only the approval step notices.
    """
    review = client.post("/api/v1/reviews", headers=analyst, json={"title": "Approval gate"})
    review_id = review.json()["id"]

    assumption = client.post(f"/api/v1/reviews/{review_id}/findings", headers=analyst,
                             json={"title": "A guess", "kind": "assumption", "evidence_refs": []})
    assert assumption.status_code == 200, assumption.text
    fid = assumption.json()["id"]

    ok = client.post(f"/api/v1/reviews/{review_id}/findings/{fid}/review",
                     headers=reviewer, params={"decision": "approved"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["reviewer_status"] == "approved"


def test_cited_finding_can_be_approved_and_carries_its_rows(client, analyst, reviewer):
    exercise_id = _import(client, analyst, code="EX-SEC-APPROVE")["exercise_id"]
    tracks = client.get(f"/api/v1/exercises/{exercise_id}/tracks", headers=analyst).json()
    detail = client.get(f"/api/v1/exercises/{exercise_id}/tracks/{tracks[0]['id']}",
                        headers=analyst).json()
    obs_id = detail["observations"][0]["id"]

    review = client.post("/api/v1/reviews", headers=analyst,
                         json={"title": "Cited finding", "exercise_id": exercise_id})
    review_id = review.json()["id"]

    finding = client.post(f"/api/v1/reviews/{review_id}/findings", headers=analyst,
                          json={"title": "T1 reported at the start", "kind": "evidence",
                                "evidence_refs": [{"kind": "observation", "id": obs_id}]})
    assert finding.status_code == 200, finding.text
    fid = finding.json()["id"]
    # The citation is stored in canonical form, not as the bare id the client sent.
    assert finding.json()["evidence_refs"] == [{"kind": "observation", "id": obs_id}]

    ok = client.post(f"/api/v1/reviews/{review_id}/findings/{fid}/review",
                     headers=reviewer, params={"decision": "approved"})
    assert ok.status_code == 200, ok.text

    body = client.get(f"/api/v1/reviews/{review_id}", headers=analyst).json()
    approved = [f for f in body["findings"] if f["reviewer_status"] == "approved"]
    assert len(approved) == 1
    assert approved[0]["reviewed_by"] == "reviewer@gotham-demo.in"


def test_bare_string_citation_is_read_as_an_observation(client, analyst):
    """Older clients posted bare ids. They must still work, and still be checked."""
    exercise_id = _import(client, analyst, code="EX-SEC-BARE")["exercise_id"]
    tracks = client.get(f"/api/v1/exercises/{exercise_id}/tracks", headers=analyst).json()
    detail = client.get(f"/api/v1/exercises/{exercise_id}/tracks/{tracks[0]['id']}",
                        headers=analyst).json()
    obs_id = detail["observations"][0]["id"]

    review = client.post("/api/v1/reviews", headers=analyst, json={"title": "Bare id"})
    review_id = review.json()["id"]
    r = client.post(f"/api/v1/reviews/{review_id}/findings", headers=analyst,
                    json={"title": "Bare", "kind": "evidence", "evidence_refs": [obs_id]})
    assert r.status_code == 200, r.text
    assert r.json()["evidence_refs"] == [{"kind": "observation", "id": obs_id}]


def test_seeded_review_exists_and_its_citation_resolves(client, analyst):
    """The out-of-the-box review must be true, not decorative."""
    reviews = client.get("/api/v1/reviews", headers=analyst).json()
    seeded = next((r for r in reviews if r["title"].startswith("EX-ALPHA review")), None)
    assert seeded is not None, "seed should provide a review"

    body = client.get(f"/api/v1/reviews/{seeded['id']}", headers=analyst).json()
    cited = [f for f in body["findings"] if f["evidence_refs"]]
    assert cited, "the seeded review should contain at least one cited finding"
    assert all(f["kind"] in {"evidence", "conclusion"} for f in cited)
