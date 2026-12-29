"""The five operations no other API test calls: experiment bundle, equation proposal and review, injection into the
simulated environment, and resuming a proposal after a lost acknowledgement. Its own store, so nothing leaks."""
import pytest
from fastapi.testclient import TestClient

from aci.api.app import create_app
from tests.conftest import Ids, auth
from tests.e2e.test_api_ops import ANALYST, APPROVER, OPERATOR, QUIET, run, wait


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


def test_every_list_has_rows_that_match_the_declared_row_schema(app, sc, evidence):
    """Runs after the two tests above, so each list holds something; the response check in tests/conftest.py validates the rows."""
    for path in ("/v1/ontology/terms", "/v1/snapshots", "/v1/scenarios", "/v1/integrations/equations", "/v1/questions", "/v1/experiments",
                 "/v1/proposals", "/v1/governance/audit"):
        out = app.get(path, headers=OPERATOR)
        assert out.status_code == 200 and out.json()["items"], path


def test_a_tenant_without_demand_history_gets_an_unknown_forecast_not_an_invented_one(app):
    rival = auth("demo-rival-operator")
    out = app.post("/v1/forecasts", json={"horizon_s": 900}, headers=rival)
    assert out.status_code == 200 and out.json()["status"] == "unknown" and out.json()["points"] == [] and out.json()["reason"]
    evaluation = app.get("/v1/forecasts/evaluation", headers=rival)
    assert evaluation.status_code == 200 and evaluation.json() == {"status": "unknown", "reason": "no demand history"}


def test_a_finished_benchmark_compares_every_controller_on_the_same_seeds(app, sc):
    out = app.post("/v1/experiments", json={"scenario_id": sc["scenario_id"], "kind": "benchmark", "seeds": [1, 2], "overrides": QUIET}, headers=ANALYST)
    assert out.status_code == 202, out.text
    job = wait(app, out.json()["experiment_id"])
    assert job["status"] == "succeeded" and job["progress"] == {"done": 10, "total": 10, "unit": "simulation runs"}
    result = job["result"]
    arms = {row["controller"] for row in result["summary"]}
    assert arms == {"fixed", "fixed-peak", "reactive", "forecast", "mpc"} and all(row["runs"] == 2 for row in result["summary"])
    assert set(result["paired_differences"]) == {"vs_fixed", "vs_fixed-peak"} and result["seeds"] == [1, 2]
    assert any("not measured savings" in note for note in result["notes"])


def test_a_malformed_fault_is_refused_with_the_request_not_when_the_job_runs(app, sc):
    before = len(app.get("/v1/experiments", headers=ANALYST).json()["items"])
    for fault, why in (({"kind": "set_replicas", "at_s": 30}, "whole number"), ({"kind": "set_hit_rate", "at_s": 30, "value": 7}, "between 0 and 1"),
                       ({"kind": "database_slowdown", "at_s": 30, "factor": -1}, "above 0"), ({"kind": "cache_down", "at_s": "soon"}, "at_s"),
                       ({"kind": "cache_down", "at_s": 30, "duration_s": 60}, "unknown fields"), ({"kind": "meteor", "at_s": 30}, "malformed")):
        for kind in ("run", "benchmark", "plan-comparison"):
            out = app.post("/v1/experiments", json={"scenario_id": sc["scenario_id"], "kind": kind, "overrides": QUIET, "interventions": [fault]}, headers=ANALYST)
            assert out.status_code == 422 and why in out.json()["detail"], (fault, kind, out.status_code, out.text)
    assert len(app.get("/v1/experiments", headers=ANALYST).json()["items"]) == before          # nothing was queued
    made = app.post("/v1/scenarios", json={"name": "bad fault", "parent_id": sc["scenario_id"], "interventions": [{"kind": "set_hit_rate", "at_s": 5, "value": 7}]},
                    headers=ANALYST)
    assert made.status_code == 422 and "between 0 and 1" in made.json()["detail"]


def test_settings_the_model_cannot_use_are_refused_with_the_request_and_no_job_is_queued(app, sc):
    before = len(app.get("/v1/experiments", headers=ANALYST).json()["items"])

    def refused(kind, extra, why):
        out = app.post("/v1/experiments", json={"scenario_id": sc["scenario_id"], "kind": kind} | extra, headers=ANALYST)
        assert out.status_code == 422 and why in out.json()["detail"], (kind, extra, out.status_code, out.text)

    for kind in ("run", "benchmark", "plan-comparison"):
        refused(kind, {"overrides": {"cache.hit_rate": 7}}, "cache.hit_rate must be a number in [0, 1]")
        refused(kind, {"overrides": {"api.max_step": 3}}, "not an editable twin parameter")
        refused(kind, {"overrides": {"workload.segments": [None]}}, "each segment is")                     # was an internal error in the job
        refused(kind, {"overrides": {"workload.segments": [{"start_s": 0, "rate_rps": "fast"}]}}, "each segment is")
        refused(kind, {"overrides": {"workload.segments": [{"start_s": 5, "rate_rps": 50}]}}, "segments must start at 0")
    refused("plan-comparison", {"weights": {"compute": -1}}, "weights must be numbers")
    refused("plan-comparison", {"weights": {"speed": 1}}, "weights must be numbers")
    refused("plan-comparison", {"candidates": []}, "candidates are required")
    refused("plan-comparison", {"candidates": [{"kind": "teleport"}]}, "malformed candidate")
    refused("plan-comparison", {"candidates": [{"kind": "replicas", "replicas": 4.5}]}, "candidate replicas must be an integer")
    refused("plan-comparison", {"candidates": [{"kind": "cache", "overrides": {"api.ready_pods": 9}}]}, "a cache candidate may only change")
    refused("plan-comparison", {"candidates": [{"kind": "cache", "overrides": {"cache.hit_rate": 7}}]}, "cache.hit_rate must be a number")
    assert len(app.get("/v1/experiments", headers=ANALYST).json()["items"]) == before
