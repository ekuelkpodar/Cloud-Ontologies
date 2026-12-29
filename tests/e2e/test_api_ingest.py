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
