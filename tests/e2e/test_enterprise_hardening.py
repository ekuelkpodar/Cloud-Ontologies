"""Defensive regression tests for the enterprise routes and contracts (W15): no route answers without credentials,
hostile identifiers and bodies are refused cleanly, and the typed checks refuse arbitrary input without raising."""
import json

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from aci.governance import execution
from aci.integrations import decisions
from aci.security import imports
from aci.store.db import open_database
from tests.conftest import ROOT, T, auth

OPENAPI = json.loads((ROOT / "packages/contracts/openapi.json").read_text())
PUBLIC = {"/healthz", "/readyz", "/livez", "/v1/health", "/health", "/metrics", "/version", "/v1/version"}
OPERATOR = auth("demo-freight-operator")
HOSTILE = ["../../etc/passwd", "r_x' OR '1'='1", "r_x; DROP TABLE resources", "%2e%2e%2f", "http://169.254.169.254/latest", "${jndi:ldap://x}", "a" * 300, "\u202eevil"]

JSONISH = st.recursive(st.none() | st.booleans() | st.integers(-5, 5) | st.text(max_size=12), lambda inner: st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=8), inner, max_size=4),
                       max_leaves=8)


def test_no_versioned_route_answers_without_credentials(api):
    checked = 0
    for path, operations in OPENAPI["paths"].items():
        if path in PUBLIC or not path.startswith("/v1/"):
            continue
        url = path.replace("{", "").replace("}", "")
        for method in operations:
            if method not in ("get", "post", "put", "patch", "delete"):
                continue
            response = api.request(method.upper(), url, json={} if method != "get" else None)
            assert response.status_code == 401, (method, path, response.status_code)
            assert api.request(method.upper(), url, json={} if method != "get" else None, headers={"Authorization": "Bearer not-a-token"}).status_code == 401, (method, path)
            checked += 1
    assert checked >= 70


def test_hostile_identifiers_and_bodies_are_refused_without_a_server_error(api):
    for text in HOSTILE:
        for url in (f"/v1/findings/structural/{text}", f"/v1/incidents/{text}", f"/v1/resources/{text}"):
            assert api.get(url, headers=OPERATOR).status_code in (404, 422), (url,)
        bodies = {"/v1/incidents": {"service_id": text, "started_at": "2026-01-01T10:30:00Z", "symptoms": ["errors"]},
                  "/v1/posture/exceptions": {"rule_id": text, "resource_id": text, "owner": text, "justification": text, "expires_at": "2026-02-01T00:00:00Z"},
                  "/v1/posture/evaluations": {"rule_ids": [text]},
                  "/v1/findings/external": {"contract": imports.CONTRACT, "source_system": text, "tenant_ref": text, "generated_at": T("10:00"), "records": [{"finding_ref": text}]},
                  "/v1/cascades/simulations": {"model": {"schema": text}, "scenario": {"shocks": [{"node": text}]}}}
        for url, body in bodies.items():
            assert api.post(url, json=body, headers=OPERATOR).status_code in (404, 422), (url, text)
    big = {"service_id": "r_x", "started_at": "2026-01-01T10:30:00Z", "symptoms": ["errors"] * 5000}
    assert api.post("/v1/incidents", json=big, headers=OPERATOR).status_code == 422
    deep: dict = {}
    for _ in range(200):
        deep = {"records": [deep]}
    assert api.post("/v1/findings/external", json=deep, headers=OPERATOR).status_code == 422
    assert api.post("/v1/posture/evaluations", content=b"{not json", headers=OPERATOR | {"Content-Type": "application/json"}).status_code == 422


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(JSONISH)
def test_arbitrary_records_and_decisions_are_refused_never_accepted_by_accident(value):
    assert imports._check(value) is not None                                      # nothing generated here is a complete, valid record
    out = decisions.verify(open_database(":memory:"), value, tenant="t", plan_digest="d", expected_version=1, step="apply", scope="set_replicas", now=T("10:00"), keys={"i": b"k"})
    assert out["bound"] is False and out["dispatch"] is False and out["refusals"]


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(plan=st.dictionaries(st.sampled_from(["operation", "tenant", "target", "parameters", "steps", "policy_version", "evidence_ids", "expires_at", "expected_version", "x"]), JSONISH, max_size=10),
       other=JSONISH)
def test_admission_refuses_arbitrary_plans_and_inputs_without_raising(plan, other):
    as_dict = other if isinstance(other, dict) else {}
    out = execution.admit(plan, principal=as_dict, approval=as_dict or None, settings=as_dict, policy=as_dict or None, state=as_dict or None, limits=as_dict, now=T("10:00"),
                          dispatched_in_window=0, preview=as_dict or None)
    assert out["admitted"] is False and out["failed"]


def test_the_identity_answer_lists_what_the_caller_may_do_and_nothing_more(api):
    def may(identity):
        return set(api.get("/v1/me", headers=auth(identity)).json()["permissions"])
    analyst, operator, approver, agent = may("demo-freight-analyst"), may("demo-freight-operator"), may("demo-freight-approver"), may("demo-freight-agent")
    assert analyst == {"inventory.read", "scenarios.run"} and "findings.read" in operator and "changes.propose" in operator
    assert "changes.approve" in approver and "changes.approve" not in operator                     # the proposer's role cannot approve
    assert not {"changes.approve", "changes.dispatch"} & agent                                     # automation holds neither
    assert api.post("/v1/posture/evaluations", json={}, headers=auth("demo-freight-analyst")).status_code == 403      # the list informs a client; the server still decides
