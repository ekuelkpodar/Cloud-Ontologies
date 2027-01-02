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


def test_a_scan_given_earlier_times_reports_a_concentration_that_built_up_slowly():
    """Six services start to rely on one database, one a minute. Two points in time show one new dependency; the
    same two points with the earlier minutes as history show the concentration."""
    from fastapi.testclient import TestClient

    from aci.api.app import create_app
    from aci.ingestion.envelope import make_claim
    from tests.conftest import A, T
    client = TestClient(create_app(load_demo=True))                    # its own store: this test writes inventory

    def resource(uid, cls, kind):
        return {"schema_version": "1.0.0", "event_id": f"grad:{uid}", "tenant_id": A, "source": "fixture.kubernetes", "source_scope": "cluster-grad", "observed_at": T("10:31"),
                "operation": "upsert", "native_kind": kind, "native_id": uid, "identity": {"provider": "kubernetes", "scope": "cluster-grad"}, "canonical_class": cls,
                "evidence_kind": "observed", "attributes": {"name": uid}, "links": [], "mapping_version": "test"}

    def ref(uid, kind):
        return {"provider": "kubernetes", "scope": "cluster-grad", "native_kind": kind, "native_id": uid}
    made = client.post("/v1/ingest/events", headers=OPERATOR, json={"classification": "inventory", "envelopes": [
        resource("grad-db", "DatabaseInstance", "example/Database"), *[resource(f"grad-svc{i}", "Microservice", "example/Service") for i in range(6)]]})
    assert made.status_code == 202 and made.json()["applied"]["accepted"] == 7, made.text
    for i in range(6):
        claim = make_claim(tenant_id=A, source="fixture.kubernetes", source_scope="cluster-grad", subject=ref(f"grad-svc{i}", "example/Service"), predicate="dependsOn",
                           obj=ref("grad-db", "example/Database"), observed_at=T(f"10:{32 + i}"), event_id=f"grad:dep{i}", mapping_version="test", strength="soft",
                           canonical_class="Microservice")
        sent = client.post("/v1/ingest/events", json={"envelopes": [claim], "classification": "inventory"}, headers=OPERATOR)
        assert sent.status_code == 202 and sent.json()["applied"]["accepted"] == 1, sent.text
    step = {"baseline_valid_at": T("10:36:30"), "valid_at": T("10:37:30"), "store": False}
    two_points = client.post(f"{BASE}/scans", json=step, headers=OPERATOR).json()
    assert [f["detector"] for f in two_points["findings"]] == ["new_dependency"]
    with_history = client.post(f"{BASE}/scans", json=step | {"history_valid_at": [T(f"10:{31 + i}:30") for i in range(5)]}, headers=OPERATOR)
    assert with_history.status_code == 201, with_history.text
    (slow,) = [f for f in with_history.json()["findings"] if f["detector"] == "dependency_concentration"]
    assert (slow["baseline_value"], slow["current_value"]) == (0, 6) and "Gradual" in slow["what"] and slow["authorizes_change"] is False
    assert slow["engine_version"] == "structural-2"
    short = client.post(f"{BASE}/scans", json=step | {"history_valid_at": [T("10:35:30")]}, headers=OPERATOR).json()
    assert not [f for f in short["findings"] if f["detector"] == "dependency_concentration"]          # history too short to see where it started
    assert not [f for f in client.post(f"{BASE}/scans", json=step | {"history_valid_at": [T(f"10:{31 + i}:30") for i in range(5)]}, headers=RIVAL).json()["findings"]]


def test_feedback_is_summarised_with_an_interval_and_marked_too_few_to_read():
    from fastapi.testclient import TestClient

    from aci.api.app import create_app
    from tests.conftest import T
    client = TestClient(create_app(load_demo=True))                     # its own store: this test stores findings
    found = client.post(f"{BASE}/scans", json={"baseline_valid_at": T("09:00")}, headers=OPERATOR).json()["findings"]
    assert len(found) >= 2
    first, second = found[0], found[1]
    assert client.post(f"{BASE}/{first['finding_id']}/triage", json={"state": "acknowledged", "feedback": "useful"}, headers=OPERATOR).status_code == 200
    assert client.post(f"{BASE}/{second['finding_id']}/triage", json={"state": "dismissed", "note": "expected move"}, headers=OPERATOR).status_code == 200
    # a dismissed finding can be rated afterwards without giving the reason again; the reason given stays
    rated = client.post(f"{BASE}/{second['finding_id']}/triage", json={"state": "dismissed", "feedback": "not_useful"}, headers=OPERATOR)
    assert rated.status_code == 200 and rated.json()["note"] == "expected move" and rated.json()["feedback"] == "not_useful"
    summary = client.get(BASE, params={"include_suppressed": True}, headers=OPERATOR).json()["feedback"]
    assert summary["tunes_thresholds"] is False and summary["min_rated_to_read"] == 20 and "not a measured precision" in summary["note"]
    total = {k: sum(d[k] for d in summary["detectors"].values()) for k in ("rated", "useful", "not_useful")}
    assert total == {"rated": 2, "useful": 1, "not_useful": 1}
    for d in summary["detectors"].values():
        assert d["enough_to_read"] is False                                      # two ratings say almost nothing
        if d["rated"]:
            low, high = d["useful_interval_95"]
            assert 0.0 <= low <= d["useful_share_of_rated"] <= high <= 1.0 and high - low > 0.5
        else:
            assert d["useful_interval_95"] is None and d["useful_share_of_rated"] is None
    # still refused: dismissing for the first time without a reason
    third = [f for f in found if f["finding_id"] not in (first["finding_id"], second["finding_id"])]
    if third:
        assert client.post(f"{BASE}/{third[0]['finding_id']}/triage", json={"state": "dismissed"}, headers=OPERATOR).status_code == 409
