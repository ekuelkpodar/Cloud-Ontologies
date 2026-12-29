"""Conflict decisions are explicit, append-only and never rewrite history; refused governance requests and settings
changes leave an audit row. Own app per test module: these tests write."""
import pytest
from fastapi.testclient import TestClient

from aci.api.app import create_app
from tests.conftest import auth


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app(load_demo=True))


ANALYST, OPERATOR, RIVAL = auth("demo-freight-analyst"), auth("demo-freight-operator"), auth("demo-rival-operator")


def test_conflict_decisions_are_recorded_and_history_is_untouched(client):
    db = client.app.state.aci.db
    before = {t: db.scalar(f"SELECT COUNT(*) FROM {t}") for t in ("events", "assertions")}
    conflicts = client.get("/v1/quality", headers=ANALYST).json()["conflicts"]
    assert conflicts, "the demo data holds at least one conflict between sources"
    c = conflicts[0]
    url = f"/v1/conflicts/{c['id']}"
    assert client.get(url, headers=ANALYST).json()["status"] == "open"

    assert client.post(url + "/decisions", headers=ANALYST, json={"decision": "both-valid", "rationale": "x"}).status_code == 403
    assert client.post(url + "/decisions", headers=RIVAL, json={"decision": "both-valid", "rationale": "x"}).status_code == 404
    assert client.get(url, headers=RIVAL).status_code == 404
    bad = client.post(url + "/decisions", headers=OPERATOR, json={"decision": "prefer", "rationale": "r", "preferred_assertion": "a_notone"})
    assert bad.status_code == 422
    assert client.post(url + "/decisions", headers=OPERATOR, json={"decision": "reopen", "rationale": "r"}).status_code == 409

    done = client.post(url + "/decisions", headers=OPERATOR, json={"decision": "prefer", "rationale": "the service catalog is the system of record",
                                                                  "preferred_assertion": c["assertion_a"]})
    assert done.status_code == 201
    body = done.json()
    assert body["status"] == "decided" and body["resolution"] == f"prefer {c['assertion_a']}" and body["resolved_by"] == "operator@demo-freight"
    assert client.post(url + "/decisions", headers=OPERATOR, json={"decision": "both-valid", "rationale": "second thoughts"}).status_code == 409
    listed = next(x for x in client.get("/v1/quality", headers=ANALYST).json()["conflicts"] if x["id"] == c["id"])
    assert listed["resolution"] and listed["resolved_at"]
    for aid in (c["assertion_a"], c["assertion_b"]):            # both statements are still there, unchanged
        assert client.get(f"/v1/assertions/{aid}", headers=ANALYST).status_code == 200

    reopened = client.post(url + "/decisions", headers=OPERATOR, json={"decision": "reopen", "rationale": "new evidence"}).json()
    assert reopened["status"] == "open" and [d["decision"] for d in reopened["decisions"]] == ["prefer", "reopen"]
    assert {t: db.scalar(f"SELECT COUNT(*) FROM {t}") for t in ("events", "assertions")} == before


def test_refused_requests_and_settings_changes_are_audited(client):
    assert client.get("/v1/governance/audit", headers=ANALYST).json()["items"] == []
    refused = client.put("/v1/governance", headers=ANALYST, json={"mode": "simulated"})
    assert refused.status_code == 403
    lab = client.put("/v1/governance", headers=OPERATOR, json={"mode": "approved-lab"})
    assert lab.status_code == 409
    assert client.put("/v1/governance", headers=OPERATOR, json={"mode": "simulated"}).status_code == 200
    assert client.put("/v1/governance", headers=OPERATOR, json={"kill_switch": True}).status_code == 200
    missing = client.post("/v1/proposals/p_doesnotexist/execute", headers=OPERATOR | {"Idempotency-Key": "k"})
    assert missing.status_code in (404, 409, 403)

    items = client.get("/v1/governance/audit", headers=ANALYST).json()["items"]
    newest_first = [(i["action"], i["outcome"], i["code"]) for i in items]
    assert ("settings", "refused", "forbidden") in newest_first and ("settings", "refused", "lab_disabled") in newest_first
    changes = [i for i in items if i["outcome"] == "changed"]
    assert [c["detail"]["new"] for c in reversed(changes)] == [{"mode": "simulated", "kill_switch": False}, {"mode": "simulated", "kill_switch": True}]
    assert changes[-1]["detail"]["previous"] == {"mode": "advise", "kill_switch": False, "was_default": True}   # the old value is kept
    assert changes[0]["detail"]["previous"] == {"mode": "simulated", "kill_switch": False, "was_default": False}
    assert all(i["actor"].endswith("@demo-freight") for i in items)
    assert [i["id"] for i in items] == sorted((i["id"] for i in items), reverse=True)
    assert client.get("/v1/governance/audit", headers=auth("demo-rival-analyst")).json()["items"] == []     # another tenant sees none of it


def test_desired_configuration_is_compared_with_observed_state_and_never_applied():
    """Own store: the test records an observation that contradicts a no-op plan."""
    from aci.ingestion.pipeline import IngestContext
    from tests.conftest import T

    c = TestClient(create_app(load_demo=True))
    state = c.app.state.aci
    before = c.get("/v1/drift", headers=ANALYST).json()
    by = {i["address"]: i for i in before["items"]}
    assert before["summary"] == {"drift": 0, "planned-change": 1, "not-comparable": 0, "in-sync": 2}
    worker = by["kubernetes_deployment.confirmation_worker"]
    assert worker["status"] == "planned-change" and worker["plan_actions"] == ["update"]
    assert worker["fields"] == [{"field": "spec_replicas", "desired": 3, "observed": 2, "status": "differs"}]
    assert by["aws_db_instance.orders"]["status"] == "in-sync" and by["kubernetes_deployment.booking_api"]["status"] == "in-sync"
    assert before["items"][0]["status"] == "planned-change" and before["snapshot_id"].startswith("s_")
    # the observed replica count of the worker is still what the cluster reported, not what the plan wants
    assert c.get(f"/v1/resources/{worker['resource']}", headers=ANALYST).json()["resource"]["attributes"]["spec_replicas"] == 2
    assert c.get("/v1/drift", headers=auth("demo-rival-analyst")).json()["items"] == []
    # before the plan was reviewed there was nothing to compare
    assert c.get("/v1/drift", headers=ANALYST, params={"valid_at": T("08:00"), "known_at": T("08:00")}).json()["items"] == []

    # someone scales booking-api by hand to 6 while the reviewed plan says "no-op, 4 replicas": that is drift
    import json

    from aci.connectors import kubernetes
    from aci.ingestion.loader import FixtureLoader
    from ucio.paths import fixtures_dir
    doc = json.loads((fixtures_dir() / "raw/kubernetes/freight-cluster.json").read_text())
    scaled = next(o for o in doc["objects"] if o.get("kind") == "Deployment" and o["metadata"]["name"] == "booking-api")
    scaled["spec"]["replicas"] = 6
    scaled["metadata"]["generation"] = 18
    envelopes, _ = kubernetes.map_objects([scaled], tenant_id="demo-freight", cluster_uid=doc["cluster"]["uid"], cluster_name=doc["cluster"]["name"],
                                          cluster_version=doc["cluster"]["version"], observed_at=state.clock.now())
    loader = FixtureLoader(state.db, state.clock)
    report = loader.pipeline.ingest(IngestContext(tenant_id="demo-freight", actor="test"), envelopes)
    assert report.accepted >= 1
    loader.projector.run()
    after = c.get("/v1/drift", headers=ANALYST).json()
    drifted = after["items"][0]
    assert after["summary"]["drift"] == 1 and drifted["address"] == "kubernetes_deployment.booking_api" and drifted["status"] == "drift"
    assert drifted["fields"] == [{"field": "spec_replicas", "desired": 4, "observed": 6, "status": "differs"}]
    assert after["snapshot_id"] != before["snapshot_id"]


def test_a_conflict_number_no_store_can_hold_is_refused_not_a_server_error(client):
    reader = ANALYST
    for number in ("999999999999999999999", "0", "-1", "9223372036854775808"):
        assert client.get(f"/v1/conflicts/{number}", headers=reader).status_code == 422, number
        out = client.post(f"/v1/conflicts/{number}/decisions", json={"decision": "accept-both", "rationale": "x"}, headers=OPERATOR)
        assert out.status_code == 422, (number, out.text)
    assert client.get("/v1/conflicts/9223372036854775807", headers=reader).status_code == 404      # the largest number a store can hold: not found


def test_a_list_offset_beyond_any_list_is_refused(client):
    for path in ("/v1/resources", "/v1/ontology/terms", "/v1/snapshots"):
        assert client.get(path, params={"offset": 10_000_000}, headers=ANALYST).status_code == 200, path
        assert client.get(path, params={"offset": "999999999999999999999"}, headers=ANALYST).status_code == 422, path


def test_a_nul_character_is_refused_at_the_door_on_every_store(client):
    # PostgreSQL cannot store NUL in text and answered such a request with a server error; SQLite stored it.
    for path in ("/v1/proposals/%00", "/v1/experiments/a%00b", "/v1/assertions/%00/evidence", "/v1/resources?q=%00"):
        out = client.get(path, headers=ANALYST)
        assert out.status_code == 422 and "NUL" in out.json()["detail"], (path, out.status_code, out.text)
    for body in ('{"scenario_id": "\\u0000"}', '{"scenario_id": "a\\\\\\u0000"}', '{"name": "x\x00y"}'):
        out = client.post("/v1/experiments", content=body, headers={**ANALYST, "content-type": "application/json"})
        assert out.status_code == 422 and "NUL" in out.json()["detail"], (body, out.status_code, out.text)
    # the six characters backslash-u-0-0-0-0 as text are not a NUL: the request goes on to ordinary validation
    out = client.post("/v1/snapshots", content='{"name": "path C:\\\\u0000"}', headers={**OPERATOR, "content-type": "application/json"})
    assert "NUL" not in out.text, out.text
    assert client.get("/v1/resources?q=100%25", headers=ANALYST).status_code == 200
