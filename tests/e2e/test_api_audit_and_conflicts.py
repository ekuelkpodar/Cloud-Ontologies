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
