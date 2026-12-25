"""The five operations no other API test calls: experiment bundle, equation proposal and review, injection into the
simulated environment, and resuming a proposal after a lost acknowledgement. Its own store, so nothing leaks."""
import pytest
from fastapi.testclient import TestClient

from aci.api.app import create_app
from tests.conftest import Ids
from tests.e2e.test_api_ops import ANALYST, APPROVER, OPERATOR, QUIET, run


@pytest.fixture(scope="module")
def app():
    return TestClient(create_app(load_demo=True))


@pytest.fixture(scope="module")
def sc(app):
    snap = app.post("/v1/snapshots", json={"name": "remaining"}, headers=ANALYST).json()
    return app.post("/v1/scenarios", json={"name": "quiet", "snapshot_id": snap["snapshot_id"]}, headers=ANALYST).json()


@pytest.fixture(scope="module")
def evidence(app, sc):
    return run(app, sc, controller="fixed", seed=1, overrides=QUIET | {"api.ready_pods": 5})


def test_bundle_then_an_equation_is_proposed_and_reviewed(app, evidence):
    bundle = app.get(f"/v1/experiments/{evidence['experiment_id']}/bundle", headers=ANALYST)
    assert bundle.status_code == 200, bundle.text
    body = bundle.json()
    assert body["bundle_digest"].startswith("sha256:") and "demo-freight" not in bundle.text      # de-identified
    request = {"experiment_id": evidence["experiment_id"], "bundle_digest": body["bundle_digest"], "target": "p95_latency_ms",
               "expression": "a + b * arrival_rate", "tool": "synthetic-tool"}
    assert app.post("/v1/integrations/equations", json=request, headers=ANALYST).status_code == 403
    made = app.post("/v1/integrations/equations", json=request, headers=OPERATOR)
    assert made.status_code == 201 and made.json()["status"] == "proposed", made.text
    url = f"/v1/integrations/equations/{made.json()['proposal_id']}/review"
    review = {"decision": "reject", "rationale": "not fitted on held-out runs"}
    assert app.post(url, json=review, headers=OPERATOR).status_code == 403                         # approver role only
    done = app.post(url, json=review, headers=APPROVER)
    assert done.status_code == 200 and done.json()["status"] == "rejected", done.text
    assert app.post(url, json=review, headers=APPROVER).status_code == 409                         # reviewed once


def test_injection_and_resume_after_a_lost_acknowledgement(app, sc, evidence):
    target = Ids().booking_deploy
    assert app.post(f"/v1/simulated-environment/{target}/inject", json={"redeploy": True}, headers=OPERATOR).status_code == 409   # advise mode
    assert app.put("/v1/governance", json={"mode": "simulated"}, headers=OPERATOR).status_code == 200
    made = app.post("/v1/proposals", json={"scenario_id": sc["scenario_id"], "experiment_id": evidence["experiment_id"], "to": 5}, headers=OPERATOR)
    assert made.status_code == 201, made.text
    p = made.json()
    pid = p["proposal_id"]
    assert app.post(f"/v1/proposals/{pid}/resume", headers=OPERATOR).status_code == 409           # nothing to resume yet
    assert app.post(f"/v1/proposals/{pid}/review", json={"decision": "approve", "digest": p["digest"]}, headers=APPROVER).status_code == 200
    executor = app.app.state.aci.gov.executor
    executor.fail_acknowledgement = True                       # the simulated change is applied, its acknowledgement is lost
    lost = app.post(f"/v1/proposals/{pid}/execute", headers={**OPERATOR, "Idempotency-Key": "r-1"}).json()
    executor.fail_acknowledgement = False
    assert lost["state"] == "unknown" and executor.calls == 1
    assert app.post(f"/v1/proposals/{pid}/resume", headers=ANALYST).status_code == 403
    resumed = app.post(f"/v1/proposals/{pid}/resume", headers=OPERATOR)
    assert resumed.status_code == 200 and resumed.json()["terminal"] and executor.calls == 1      # reconciled, never repeated
    injected = app.post(f"/v1/simulated-environment/{target}/inject", json={"redeploy": True}, headers=OPERATOR)
    assert injected.status_code == 200, injected.text
    assert app.post(f"/v1/simulated-environment/{target}/inject", json={"redeploy": True}, headers=ANALYST).status_code == 403
