"""Structural findings over HTTP: scan, list, triage and suppress, for the caller's tenant and permissions only."""
from tests.conftest import auth

OPERATOR, ANALYST, RIVAL = auth("demo-freight-operator"), auth("demo-freight-analyst"), auth("demo-rival-operator")
BASE = "/v1/findings/structural"


def test_a_scan_stores_findings_once_and_they_can_be_triaged(api):
    scan = api.post(f"{BASE}/scans", json={"baseline_valid_at": "2026-01-01T09:00:00Z"}, headers=OPERATOR)
    assert scan.status_code == 201, scan.text
    body = scan.json()
    assert body["tenant"] == "demo-freight" and body["baseline_valid_at"] < body["valid_at"] and body["graph_before"] != body["graph_after"]
    assert body["findings"] and all(f["authorizes_change"] is False and f["is_root_cause"] is False for f in body["findings"])
    assert "ownership_change" in {f["detector"] for f in body["findings"]}                        # the demo's owner change at 10:35
    assert body["stored"]["new"] == len(body["findings"]) and body["baseline_sufficient"] is False
    assert any("not a root cause" in line for line in body["limitations"])
    again = api.post(f"{BASE}/scans", json={"baseline_valid_at": "2026-01-01T09:00:00Z"}, headers=OPERATOR).json()
    assert again["stored"]["new"] == 0 and again["stored"]["repeated"] == len(body["findings"])
    dry = api.post(f"{BASE}/scans", json={"baseline_valid_at": "2026-01-01T09:00:00Z", "store": False}, headers=OPERATOR).json()
    assert dry["stored"] is None
    listed = api.get(BASE, headers=OPERATOR).json()
    assert listed["total"] == len(body["findings"]) and all(i["occurrences"] == 2 for i in listed["items"])
    owner = next(i for i in listed["items"] if i["detector"] == "ownership_change")
    assert api.post(f"{BASE}/{owner['finding_id']}/triage", json={"state": "dismissed"}, headers=OPERATOR).status_code == 409        # no reason given
    done = api.post(f"{BASE}/{owner['finding_id']}/triage", json={"state": "acknowledged", "note": "asked both teams", "feedback": "useful"}, headers=OPERATOR).json()
    assert done["state"] == "acknowledged" and done["triaged_by"] == "operator@demo-freight"
    assert api.get(BASE, params={"state": "acknowledged"}, headers=OPERATOR).json()["total"] == 1
    assert api.get(BASE, headers=OPERATOR).json()["feedback"]["detectors"]["ownership_change"]["useful"] == 1
    expected = api.post(f"{BASE}/scans", json={"baseline_valid_at": "2026-01-01T09:00:00Z", "store": False, "expected_nodes": [owner["subject"]]}, headers=OPERATOR).json()
    assert "ownership_change" not in {f["detector"] for f in expected["findings"]} and expected["considered"]["expected_nodes"] == 1


def test_suppression_has_an_expiry_and_another_tenant_or_role_sees_nothing(api):
    api.post(f"{BASE}/scans", json={"baseline_valid_at": "2026-01-01T09:00:00Z"}, headers=OPERATOR)
    before = api.get(BASE, headers=OPERATOR).json()["total"]
    made = api.post(f"{BASE}/suppressions", json={"detector": "redundancy_loss", "reason": "planned scale-down", "expires_at": "2026-01-02T00:00:00Z"}, headers=OPERATOR)
    assert made.status_code == 201 and made.json()["active"]
    assert api.get(BASE, headers=OPERATOR).json()["total"] == before - 1
    assert api.get(BASE, params={"include_suppressed": True}, headers=OPERATOR).json()["total"] == before
    assert api.get(f"{BASE}/suppressions", headers=OPERATOR).json()["total"] >= 1
    for bad in ({"detector": "*", "reason": "all", "expires_at": "2026-01-02T00:00:00Z"}, {"detector": "redundancy_loss", "reason": "r", "expires_at": "2027-01-01T00:00:00Z"},
                {"detector": "redundancy_loss", "reason": "r"}, {"detector": "redundancy_loss", "reason": "r", "expires_at": "2026-01-02T00:00:00Z", "tenant": "demo-rival"}):
        assert api.post(f"{BASE}/suppressions", json=bad, headers=OPERATOR).status_code == 422, bad
    known = api.get(BASE, params={"include_suppressed": True}, headers=OPERATOR).json()["items"][0]["finding_id"]
    assert api.get(BASE, headers=RIVAL).json()["total"] == 0 and api.get(f"{BASE}/suppressions", headers=RIVAL).json()["total"] == 0
    assert api.get(f"{BASE}/{known}", headers=RIVAL).status_code == 404
    assert api.post(f"{BASE}/{known}/triage", json={"state": "resolved"}, headers=RIVAL).status_code == 404
    assert api.get(f"{BASE}/{known}", headers=OPERATOR).status_code == 200
    for call in (lambda: api.get(BASE, headers=ANALYST), lambda: api.post(f"{BASE}/scans", json={"baseline_valid_at": "2026-01-01T09:00:00Z"}, headers=ANALYST),
                 lambda: api.post(f"{BASE}/{known}/triage", json={"state": "resolved"}, headers=ANALYST)):
        assert call().status_code == 403
    assert api.get(BASE).status_code == 401
    for bad in ({}, {"baseline_valid_at": "2027-01-01T00:00:00Z"}, {"baseline_valid_at": "2026-01-01T09:00:00Z", "history_valid_at": ["2026-01-01T09:30:00Z"]},
                {"baseline_valid_at": "2026-01-01T09:00:00Z", "tenant": "demo-rival"}):
        assert api.post(f"{BASE}/scans", json=bad, headers=OPERATOR).status_code == 422, bad
