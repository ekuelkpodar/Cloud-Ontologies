"""The multi-resource planner over HTTP: advice or an abstention, never a proposal or a change."""
from aci.twin import calibrate as C
from aci.twin.config import apply_overrides, reference_config
from tests.conftest import auth
from tests.unit.test_optimize import easier, problem
from tests.unit.test_twin_calibration import TRUE

OPERATOR, ANALYST, RIVAL = auth("demo-freight-operator"), auth("demo-freight-analyst"), auth("demo-rival-analyst")
URL = "/v1/plans/resources"


def test_a_plan_is_advice_and_an_infeasible_problem_is_an_abstention(api):
    proposals = len(api.get("/v1/proposals", headers=ANALYST).json()["items"])
    out = api.post(URL, json={"problem": easier()}, headers=ANALYST)
    assert out.status_code == 200, out.text
    body = out.json()
    assert body["status"] == "plan" and body["executes_nothing"] is True and body["creates_proposal"] is False and body["hard_constraints_relaxed"] is False
    assert body["recommended"]["is_advice_not_approval"] and body["recommended"]["needs_approval"] == ["db.tier"] and body["model_gate_source"] is None
    assert body["solver"]["exact"] and body["cheapest_feasible"]["assignment"] == {"api.replicas": 9, "db.tier": "l"}
    none = api.post(URL, json={"problem": problem()}, headers=ANALYST).json()
    assert none["status"] == "abstain" and none["abstention"]["reason"] == "no_feasible_plan" and none["recommended"] is None
    assert len(api.get("/v1/proposals", headers=ANALYST).json()["items"]) == proposals      # planning proposes nothing
    assert api.post(URL, json={"problem": easier()}).status_code == 401
    for bad in ({"problem": {}}, {"problem": easier(schema="other")}, {"problem": easier(), "time_budget_s": 600}, {"problem": easier(demand="lots")},
                {"problem": easier(variables="all")}, {"problem": easier(), "relax_constraints": True}, {"problem": easier(), "twin_model_id": "m"}):
        response = api.post(URL, json=bad, headers=ANALYST)
        assert response.status_code in (404, 422), (bad, response.text[:200])


def test_the_model_gate_comes_from_the_callers_registry_and_overrides_one_written_into_the_problem(api):
    dataset = C.generate_observations(apply_overrides(reference_config(), TRUE), seed=2)
    model = api.post("/v1/twin/calibrations", json={"dataset": dataset}, headers=OPERATOR).json()
    risky = easier(evidence={"model_gate": {"high_risk_recommendations_allowed": True}})             # the caller says its own model is fine
    risky["variables"][1]["high_risk"] = True
    assert api.post(URL, json={"problem": risky}, headers=ANALYST).json()["model_gate_source"] == "problem"
    gated = api.post(URL, json={"problem": risky, "twin_model_id": model["model_id"], "gate_api_pods": 4}, headers=ANALYST).json()
    assert gated["status"] == "abstain" and gated["abstention"]["reason"] == "model_not_validated" and gated["model_gate_source"] == f"registry:{model['model_id']}"
    assert "generated data" in gated["abstention"]["detail"]
    assert api.post(URL, json={"problem": risky, "twin_model_id": model["model_id"], "gate_api_pods": 4}, headers=RIVAL).status_code == 404


def test_a_kept_plan_is_the_answer_with_its_problem_for_its_tenant_only():
    from fastapi.testclient import TestClient

    from aci.api.app import create_app
    client = TestClient(create_app(load_demo=True))                    # its own store: this test keeps records
    proposals = len(client.get("/v1/proposals", headers=ANALYST).json()["items"])
    kept = client.post(f"{URL}/records", json={"problem": easier()}, headers=ANALYST)
    assert kept.status_code == 201, kept.text
    first = kept.json()
    assert first["status"] == "plan" and first["repeated"] is False and first["is_proposal"] is False and first["authorizes_change"] is False
    assert first["problem"] == easier() and first["result"]["cheapest_feasible"]["assignment"] == {"api.replicas": 9, "db.tier": "l"}
    assert first["variables"] == len(easier()["variables"]) and first["cost_per_hour"] == first["result"]["recommended"]["objectives"]["cost_per_hour"]
    again = client.post(f"{URL}/records", json={"problem": easier()}, headers=OPERATOR).json()
    assert again["repeated"] is True and again["plan_id"] == first["plan_id"] and again["recorded_by"] == first["recorded_by"]      # the first record stands
    none = client.post(f"{URL}/records", json={"problem": problem()}, headers=ANALYST).json()
    assert none["status"] == "abstain" and none["abstention_reason"] == "no_feasible_plan" and none["cost_per_hour"] is None         # an abstention is kept too
    listed = client.get(f"{URL}/records", headers=ANALYST).json()
    assert listed["total"] == 2 and {i["plan_id"] for i in listed["items"]} == {first["plan_id"], none["plan_id"]} and "problem" not in listed["items"][0]
    assert client.get(f"{URL}/records/{first['plan_id']}", headers=ANALYST).json()["result"]["status"] == "plan"
    assert client.get(f"{URL}/records", headers=RIVAL).json()["total"] == 0
    assert client.get(f"{URL}/records/{first['plan_id']}", headers=RIVAL).status_code == 404
    assert client.post(f"{URL}/records", json={"problem": easier()}).status_code == 401
    assert client.post(f"{URL}/records", json={"problem": {}}, headers=ANALYST).status_code == 422                                   # an invalid problem keeps nothing
    assert client.get(f"{URL}/records", headers=ANALYST).json()["total"] == 2
    assert len(client.get("/v1/proposals", headers=ANALYST).json()["items"]) == proposals                                           # keeping proposes nothing


def test_a_plan_can_carry_what_is_recorded_about_the_resources_it_concerns_and_that_changes_nothing():
    from fastapi.testclient import TestClient

    from aci.api.app import create_app
    from tests.conftest import Ids, T
    client, ids = TestClient(create_app(load_demo=True)), Ids()          # its own store: this test stores findings
    plain = client.post(URL, json={"problem": easier()}, headers=OPERATOR).json()
    assert "context" not in plain
    scan = client.post("/v1/findings/structural/scans", json={"baseline_valid_at": T("09:00")}, headers=OPERATOR).json()
    finding = scan["findings"][0]
    out = client.post(URL, json={"problem": easier(), "concerns": [ids.orders, finding["subject"]]}, headers=OPERATOR)
    assert out.status_code == 200, out.text
    body = out.json()
    context = body.pop("context")
    drop = ("solver",)                                                    # holds a duration
    assert {k: v for k, v in body.items() if k not in drop} == {k: v for k, v in plain.items() if k not in drop}      # the plan itself is the same plan
    assert context["changes_the_plan"] is False and context["authorizes_nothing"] is True and context["resources"] == sorted([ids.orders, finding["subject"]])
    assert finding["finding_id"] in {f["finding_id"] for f in context["open_structural_findings"]}
    rules = {f["rule_id"] for f in context["standing_posture_failures"] if f["resource_id"] == ids.orders}
    assert {"database.multi-zone", "database.replica-elsewhere"} <= rules and "does not show the resources are sound" in context["note"]
    assert isinstance(context["review_suggested"], bool)
    # a dismissed finding is no longer listed; the failures are still there
    assert client.post(f"/v1/findings/structural/{finding['finding_id']}/triage", json={"state": "dismissed", "note": "expected"}, headers=OPERATOR).status_code == 200
    later = client.post(URL, json={"problem": easier(), "concerns": [finding["subject"]]}, headers=OPERATOR).json()["context"]
    assert finding["finding_id"] not in {f["finding_id"] for f in later["open_structural_findings"]}
    # another tenant's resource is not found, and context is not kept with a plan
    assert client.post(URL, json={"problem": easier(), "concerns": [ids.orders]}, headers=auth("demo-rival-operator")).status_code == 404
    assert client.post(URL, json={"problem": easier(), "concerns": [ids.orders]}, headers=ANALYST).status_code == 403      # reading findings is its own permission
    assert client.post(URL, json={"problem": easier(), "concerns": ["nope"]}, headers=OPERATOR).status_code == 404
    assert client.post(URL, json={"problem": easier(), "concerns": []}, headers=OPERATOR).status_code == 422
    kept = client.post(URL + "/records", json={"problem": easier(), "concerns": [ids.orders]}, headers=OPERATOR)
    assert kept.status_code == 422 and "not kept" in kept.json()["detail"]
