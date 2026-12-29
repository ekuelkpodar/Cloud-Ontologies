"""Property tests: whatever the request, the policy never allows a change outside its bounds, and nothing a second
tenant can ask returns a first-tenant identifier. Generated inputs (hypothesis), not hand-picked examples."""
from __future__ import annotations

import copy
import json

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from aci.api.app import create_app
from aci.governance import policy as pol
from aci.governance import service as gov
from tests.conftest import auth
from tests.integration.test_governance import World

LOCAL = pol.LocalPolicy()


@pytest.fixture(scope="module")
def base():
    """A policy input the engine allows: an authorized proposal just before execution."""
    w = World()
    p = w.authorized()
    doc, _ = gov._policy_input(w.db, gov._load(w.db, "demo-freight", p["proposal_id"]), w.clock.now(), "preflight")
    assert LOCAL.evaluate(doc)["decision"] == "allow"
    return doc


replicas = st.integers(min_value=-5, max_value=500)
ages = st.one_of(st.none(), st.integers(min_value=0, max_value=100_000))


@st.composite
def perturbed(draw, base_doc):
    """The allowed input with any subset of its safety-relevant fields replaced by arbitrary values."""
    doc = copy.deepcopy(base_doc)
    if draw(st.booleans()):
        doc["to"] = draw(replicas)
    if draw(st.booleans()):
        doc["from"] = draw(replicas)
    if draw(st.booleans()):
        doc["state"]["replicas"] = draw(replicas)
    if draw(st.booleans()):
        doc["headroom"]["max_api_pods"] = draw(st.integers(min_value=0, max_value=500))
    if draw(st.booleans()):
        doc["kill_switch"] = draw(st.booleans())
    if draw(st.booleans()):
        doc["mode"] = draw(st.sampled_from(["advise", "simulated", "approved-lab", "bounded-lab", ""]))
    if draw(st.booleans()):
        doc["requested_mode"] = draw(st.sampled_from(["simulated", "approved-lab", "bounded-lab", "production"]))
    if draw(st.booleans()):
        doc["plan_tenant"] = draw(st.sampled_from(["demo-freight", "demo-rival", ""]))
    if draw(st.booleans()):
        doc["operation"] = draw(st.sampled_from(["set_replicas", "delete", "exec", "set_image"]))
    if draw(st.booleans()):
        doc["target"]["uid"] = draw(st.sampled_from([doc["target"]["uid"], "r_someoneelse", ""]))
    if draw(st.booleans()):
        doc["evidence"]["snapshot_age_seconds"] = draw(st.integers(min_value=0, max_value=100_000))
    if draw(st.booleans()):
        doc["evidence"]["metric_age_seconds"] = draw(ages)
    if draw(st.booleans()):
        doc["evidence"]["projection_pending"] = draw(st.integers(min_value=0, max_value=50))
    if draw(st.booleans()):
        doc["evidence"]["experiment_ok"] = draw(st.booleans())
    if draw(st.booleans()):
        doc["evidence"]["sources_complete"] = draw(st.booleans())
    if draw(st.booleans()):
        doc["state"]["controllers"] = draw(st.lists(st.sampled_from(["hpa", "keda", "operator"]), max_size=2))
    if draw(st.booleans()):
        doc["state"]["seconds_since_last_action"] = draw(st.integers(min_value=0, max_value=10_000))
    if draw(st.booleans()):
        doc["actions_last_hour"] = draw(st.integers(min_value=0, max_value=20))
    if draw(st.booleans()):
        doc["approvals"] = draw(st.lists(st.fixed_dictionaries({
            "approver": st.sampled_from([doc["proposer"], "approver@demo-freight", "agent@demo-freight"]),
            "decision": st.sampled_from(["approve", "reject"]), "kind": st.sampled_from(["human", "agent"]),
            "digest": st.sampled_from([doc["plan_digest"], "sha256:other"])}), max_size=3))
    if draw(st.booleans()):
        doc["plan_digest"] = draw(st.sampled_from([doc["plan_digest"], "sha256:tampered"]))
    return doc


@settings(max_examples=400, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(data=st.data())
def test_an_allow_always_satisfies_every_safety_condition(base, data):
    doc = data.draw(perturbed(base))
    result = LOCAL.evaluate(doc)
    assert result["decision"] in ("allow", "pending_approval", "deny")
    if result["decision"] == "deny":
        assert result["reasons"] and all(r["code"] and r["detail"] for r in result["reasons"])
        return
    p, b, ev, state = doc["policy"], doc["bounds"], doc["evidence"], doc["state"]
    # allow and pending_approval both mean "no rule objects": every one of these must hold
    assert b["minimum"] <= doc["to"] <= b["maximum"]
    assert 0 < abs(doc["to"] - doc["from"]) <= b["maximum_step"]
    assert doc["to"] <= doc["headroom"]["max_api_pods"]
    assert doc["kill_switch"] is False and doc["mode"] == "simulated" and doc["requested_mode"] == "simulated"
    assert doc["tenant"] == doc["plan_tenant"] and doc["operation"] in p["allowed_operations"] and doc["target"]["uid"] in p["target_uids"]
    assert ev["snapshot_age_seconds"] <= p["max_snapshot_age_seconds"]
    assert ev["metric_age_seconds"] is not None and ev["metric_age_seconds"] <= p["max_metric_age_seconds"]
    assert ev["projection_pending"] == 0 and ev["experiment_ok"] and ev["sources_complete"]
    assert state["replicas"] == doc["from"] and state["controllers"] == [] and state["seconds_since_last_action"] >= p["cooldown_seconds"]
    assert doc["actions_last_hour"] < p["max_actions_per_hour"] and doc["plan_digest"] == doc["stored_digest"]
    if result["decision"] == "allow":
        independent = {a["approver"] for a in doc["approvals"] if a["decision"] == "approve" and a["kind"] == "human"
                       and a["digest"] == doc["plan_digest"] and a["approver"] != doc["proposer"]}
        assert len(independent) >= p["required_approvals"] >= 1


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(to=st.integers(min_value=-1000, max_value=100_000), frm=st.integers(min_value=-1000, max_value=100_000))
def test_no_replica_count_outside_the_bounds_is_ever_allowed(base, to, frm):
    doc = copy.deepcopy(base)
    doc["to"], doc["from"] = to, frm
    doc["state"]["replicas"] = frm                      # even when the stated current count agrees with the request
    doc["headroom"]["max_api_pods"] = 10**9
    b = doc["bounds"]
    decision = LOCAL.evaluate(doc)["decision"]
    if not (b["minimum"] <= to <= b["maximum"]) or abs(to - frm) > b["maximum_step"] or to == frm:
        assert decision == "deny"


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(data=st.data())
def test_a_client_cannot_widen_the_bounds(data):
    """The request model has no field for bounds, mode or target scope: any such field is refused outright."""
    extra = data.draw(st.sampled_from(["bounds", "maximum", "maximum_step", "mode", "requested_mode", "policy", "tenant", "tenant_id", "kill_switch"]))
    value = data.draw(st.one_of(st.integers(), st.text(max_size=8), st.dictionaries(st.sampled_from(["minimum", "maximum"]), st.integers(), max_size=2)))
    body = {"operation": "set_replicas", "target": "r_x", "to": 4, "experiment_id": "x_1", extra: value}
    with pytest.raises(Exception) as err:
        gov.ProposalRequest(**body)
    assert "extra" in str(err.value).lower() or "forbid" in str(err.value).lower()


# ------------------------------------------------------------------------------------------- tenant isolation
@pytest.fixture(scope="module")
def two_tenants():
    client = TestClient(create_app(load_demo=True))
    a = auth("demo-freight-analyst")
    mine = client.get("/v1/resources", headers=a, params={"limit": 200}).json()["items"]
    edges = client.get("/v1/graph/neighborhood", headers=a, params={"center": mine[0]["id"], "depth": 2}).json()
    ids = {r["id"] for r in mine} | {e["assertion_id"] for e in edges.get("edges", [])}
    labels = sorted({r["label"] for r in mine})
    assert len(ids) > 100
    return client, sorted(ids), labels


READS = ["/v1/resources/{id}", "/v1/resources/{id}/lineage", "/v1/assertions/{id}", "/v1/graph/neighborhood?center={id}",
         "/v1/graph/impact?unavailable={id}", "/v1/snapshots/{id}", "/v1/scenarios/{id}", "/v1/experiments/{id}", "/v1/proposals/{id}",
         "/v1/decisions/{id}", "/v1/conflicts/1"]


@settings(max_examples=250, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(data=st.data())
def test_no_request_by_another_tenant_returns_a_first_tenant_identifier(two_tenants, data):
    client, ids, labels = two_tenants
    rival = auth(data.draw(st.sampled_from(["demo-rival-analyst", "demo-rival-operator"])))
    target = data.draw(st.sampled_from(ids))
    if data.draw(st.booleans()):
        response = client.get(data.draw(st.sampled_from(READS)).format(id=target), headers=rival)
        assert response.status_code in (404, 422), (response.status_code, response.request.url)
    else:
        params = {"limit": 200}
        if data.draw(st.booleans()):
            params["q"] = data.draw(st.one_of(st.sampled_from(labels), st.text(max_size=12)))[:80]
        if data.draw(st.booleans()):
            params["scope"] = target
        if data.draw(st.booleans()):
            params["provider"] = data.draw(st.sampled_from(["aws", "azure", "gcp", "oci", "kubernetes"]))
        response = client.get("/v1/resources", headers=rival, params=params)
        # a NUL character is refused at the door (422) for every tenant; anything else is an ordinary, empty search
        assert response.status_code == (422 if "\x00" in params.get("q", "") else 200), (response.status_code, params)
    doc = response.json()
    doc.pop("instance", None)            # a problem document repeats the path the caller sent; that is the caller's own input
    body = json.dumps(doc)
    assert target not in body
    assert not any(i in body for i in ids)
