"""Envelopes over HTTP: through the durable log, for the caller's tenant only."""
import pytest
from fastapi.testclient import TestClient

from aci.api.app import create_app
from tests.conftest import A, B, T, auth
from tests.integration.test_ingest_log import pod

OPERATOR, ANALYST, RIVAL = auth("demo-freight-operator"), auth("demo-freight-analyst"), auth("demo-rival-operator")


@pytest.fixture
def client():
    return TestClient(create_app(load_demo=True))                       # its own store: these tests write inventory


def test_a_batch_is_logged_applied_and_idempotent(client):
    now = client.get("/v1/time", headers=OPERATOR).json()["now"]
    batch = {"envelopes": [pod(f"http-{i}", T("10:00")) for i in range(3)], "classification": "inventory"}
    first = client.post("/v1/ingest/events", json=batch, headers=OPERATOR)
    assert first.status_code == 202, first.text
    out = first.json()
    assert (out["published"], out["repeated"], out["applied"]["accepted"], out["health"]["waiting"]) == (3, 0, 3, 0)
    again = client.post("/v1/ingest/events", json=batch, headers=OPERATOR).json()
    assert (again["published"], again["repeated"], again["applied"]["received"]) == (0, 3, 0)
    names = {r["label"] for r in client.get("/v1/resources", params={"type": "Pod", "limit": 200}, headers=OPERATOR).json()["items"]}
    assert {"http-0", "http-1", "http-2"} <= names and now
    rival = {r["label"] for r in client.get("/v1/resources", params={"type": "Pod", "limit": 200}, headers=RIVAL).json()["items"]}
    assert not {"http-0", "http-1", "http-2"} & rival
    assert client.get("/v1/ingest/health", headers=RIVAL).json()["waiting"] == 0


def test_refusals_keep_nothing_they_should_not(client):
    assert client.post("/v1/ingest/events", json={"envelopes": [pod("x", T("10:00"))]}, headers=ANALYST).status_code == 403
    assert client.post("/v1/ingest/events", json={"envelopes": [pod("x", T("10:00"))]}).status_code == 401
    other = client.post("/v1/ingest/events", json={"envelopes": [pod("ok", T("10:00")), pod("x", T("10:00"), tenant=B)]}, headers=OPERATOR)
    assert other.status_code == 422 and "envelope 1" in other.json()["detail"] and other.json()["published"] == 1
    for bad in ({"envelopes": []}, {"envelopes": [pod("x", T("10:00"))], "classification": "secrets"}, {"envelopes": "all"},
                {"envelopes": [pod("x", T("10:00"))], "tenant": A}):
        assert client.post("/v1/ingest/events", json=bad, headers=OPERATOR).status_code == 422, bad
    invalid = client.post("/v1/ingest/events", json={"envelopes": [pod("bad", T("10:00")) | {"operation": "overwrite"}]}, headers=OPERATOR).json()
    assert invalid["applied"]["quarantined"] == 1 and invalid["quarantine_reasons"] == {"schema_invalid": 1}


def test_a_full_log_answers_429_with_retry_after(client):
    from aci.ingestion.bus import IngestLog
    state = client.app.state.aci
    state.log = IngestLog(state.db, state.clock, max_backlog=2, consumers=("materializer", "stalled"))     # a second consumer that never reads
    full = client.post("/v1/ingest/events", json={"envelopes": [pod(f"f{i}", T("10:00")) for i in range(4)]}, headers=OPERATOR)
    assert full.status_code == 429 and full.headers["Retry-After"] == "5" and full.json()["published"] == 2
    health = client.get("/v1/ingest/health", headers=OPERATOR).json()
    assert health["accepting"] is False and health["set_aside_records"] == []


CE = "/v1/ingest/cloudevents"


def wrap(envelope, **changes):
    from aci.ingestion import cloudevents
    return {"specversion": "1.0", "type": cloudevents.EVENT_TYPE, "id": envelope["event_id"], "source": envelope["source"],
            "time": "2026-01-01T10:00:00Z", "datacontenttype": "application/json", "data": envelope} | changes


def test_cloudevents_wrap_the_same_envelope_and_share_its_duplicate_rule(client):
    pods = [pod(f"ce-{i}", T("10:00")) for i in range(3)]
    one = client.post(CE, json=wrap(pods[0]), headers=OPERATOR | {"Content-Type": "application/cloudevents+json"})
    assert one.status_code == 202, one.text
    assert (one.json()["published"], one.json()["applied"]["accepted"]) == (1, 1)
    batch = client.post(CE, content=__import__("json").dumps([wrap(p) for p in pods]), headers=OPERATOR | {"Content-Type": "application/cloudevents-batch+json"})
    assert batch.status_code == 202 and (batch.json()["published"], batch.json()["repeated"]) == (2, 1)          # same source and id: a duplicate
    plain = client.post("/v1/ingest/events", json={"envelopes": pods}, headers=OPERATOR).json()
    assert (plain["published"], plain["repeated"]) == (0, 3)                                                    # one log, whichever way it arrived
    names = {r["label"] for r in client.get("/v1/resources", params={"type": "Pod", "limit": 200}, headers=OPERATOR).json()["items"]}
    assert {"ce-0", "ce-1", "ce-2"} <= names
    assert client.post(CE, json=[], headers=OPERATOR).json()["published"] == 0                                 # an empty batch is valid
    # the tenant is the caller's: an envelope without one gets it, and one naming another is refused
    bare = {k: v for k, v in pod("ce-bare", T("10:00")).items() if k != "tenant_id"}
    assert client.post(CE, json=wrap(bare | {"event_id": "ce-bare-1"}, id="ce-bare-1"), headers=OPERATOR).json()["published"] == 1
    rival = {r["label"] for r in client.get("/v1/resources", params={"type": "Pod", "limit": 200}, headers=RIVAL).json()["items"]}
    assert not {"ce-0", "ce-bare"} & rival


def test_cloudevents_that_are_not_this_contract_are_refused_and_nothing_is_kept(client):
    good = pod("ce-x", T("10:00"))
    waiting = client.get("/v1/ingest/health", headers=OPERATOR).json()
    for change, why in (({"specversion": "0.3"}, "specversion"), ({"type": "com.example.other"}, "only event type"), ({"id": ""}, "id"),
                        ({"source": None}, "source"), ({"data": "text"}, "JSON object"), ({"data_base64": "e30="}, "binary"),
                        ({"datacontenttype": "text/plain"}, "JSON media type"), ({"id": "another-id"}, "differ"), ({"source": "another-source"}, "differ"),
                        ({"Bad-Name": 1}, "lower-case"), ({"classification": "secrets"}, "classification"), ({"time": ""}, "time"),
                        ({"data": good | {"tenant_id": B}}, "another tenant")):
        refused = client.post(CE, json=wrap(good, **change), headers=OPERATOR)
        assert refused.status_code == 422 and why in refused.json()["detail"], (change, refused.text)
    assert client.post(CE, json=[wrap(good)] * 501, headers=OPERATOR).status_code == 422
    assert client.post(CE, json="text", headers=OPERATOR).status_code == 422
    assert client.get("/v1/ingest/health", headers=OPERATOR).json() == waiting                                 # none of it reached the log
    assert client.post(CE, json=wrap(good), headers=ANALYST).status_code == 403 and client.post(CE, json=wrap(good)).status_code == 401
    mixed = client.post(CE, json=[wrap(good), wrap(good, type="com.example.other")], headers=OPERATOR)
    assert mixed.status_code == 422 and "event 1" in mixed.json()["detail"] and mixed.json()["published"] == 1
    extension = client.post(CE, json=wrap(pod("ce-y", T("10:00")), traceparent="00-abc", classification="deployment"), headers=OPERATOR)
    assert extension.status_code == 202 and extension.json()["published"] == 1                                 # well-named extensions are allowed and ignored
