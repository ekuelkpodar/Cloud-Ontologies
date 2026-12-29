"""Incidents over HTTP: hypotheses from the caller's records, advice only, recorded once."""
from tests.conftest import Ids, auth

OPERATOR, ANALYST, RIVAL = auth("demo-freight-operator"), auth("demo-freight-analyst"), auth("demo-rival-operator")


def test_an_incident_is_recorded_once_and_creates_no_proposal(api):
    ids = Ids()
    proposals = len(api.get("/v1/proposals", headers=ANALYST).json()["items"])
    body = {"service_id": ids.booking, "started_at": "2026-01-01T10:30:00Z", "symptoms": ["latency", "saturation"], "baseline_valid_at": "2026-01-01T09:00:00Z"}
    made = api.post("/v1/incidents", json=body, headers=OPERATOR)
    assert made.status_code == 201, made.text
    incident = made.json()
    assert incident["executes_nothing"] is True and incident["repeated"] is False and incident["created_by"] == "operator@demo-freight"
    # the demo records no replica shortfall, so the stated saturation alone leads to no runbook
    assert incident["outcome"] == "abstain" and incident["runbook_id"] is None and "only the stated symptom" in incident["recommendation"]["reason"]
    kinds = [h["kind"] for h in incident["correlation"]["hypotheses"]]
    assert kinds[0] == "insufficient_ready_capacity" and "known_weakness" in kinds and incident["correlation"]["resources_with_unknown_health"] > 0
    assert api.post("/v1/incidents", json=body, headers=OPERATOR).json()["repeated"] is True
    assert api.get("/v1/incidents", headers=ANALYST).json()["total"] == 1
    assert api.get(f"/v1/incidents/{incident['incident_id']}", headers=ANALYST).json()["outcome"] == "abstain"
    assert len(api.get("/v1/proposals", headers=ANALYST).json()["items"]) == proposals
    quiet = api.post("/v1/incidents", json=body | {"symptoms": ["unavailable"], "baseline_valid_at": "2026-01-01T10:39:00Z"}, headers=OPERATOR).json()
    assert quiet["outcome"] == "abstain" and quiet["runbook_id"] is None and "the records support no hypothesis" in quiet["recommendation"]["reason"]
    assert api.get(f"/v1/incidents/{incident['incident_id']}", headers=RIVAL).status_code == 404
    assert api.post("/v1/incidents", json=body, headers=RIVAL).status_code == 404            # not a service of the rival
    assert api.post("/v1/incidents", json=body, headers=ANALYST).status_code == 403
    assert api.post("/v1/incidents", json=body).status_code == 401
    for bad in ({"symptoms": ["it feels slow"]}, {"symptoms": []}, {"started_at": "2027-01-01T00:00:00Z"}, {"baseline_valid_at": "2027-01-01T00:00:00Z"},
                {"note": "please restart everything"}, {"execute": True}):
        assert api.post("/v1/incidents", json=body | bad, headers=OPERATOR).status_code == 422, bad


def test_the_catalog_says_what_is_never_automated_and_what_is_connected(api):
    catalog = api.get("/v1/runbooks", headers=ANALYST).json()
    assert [r["id"] for r in catalog["runbooks"] if r["execution"]["connected"]] == ["scale-within-bounds"]
    assert "secret access or rotation" in catalog["never_automated"] and "data deletion" in catalog["never_automated"]
    assert all(r["rollback"] and r["verification"] and r["approval_class"] and r["owner"] and r["version"] for r in catalog["runbooks"])
    assert api.get("/v1/runbooks").status_code == 401
