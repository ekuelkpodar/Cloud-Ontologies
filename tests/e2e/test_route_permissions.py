"""Every authenticated route declares the permission it needs, and the declaration is enforced before the handler."""
import pytest
from fastapi.testclient import TestClient

from aci.api import access, auth
from aci.api.app import create_app
from aci.api.auth import AuthError, Principal
from tests.conftest import auth as bearer


@pytest.fixture(scope="module")
def app():
    return create_app(load_demo=True)


def test_every_route_is_declared_and_no_declaration_is_stale(app):
    served = {(method.upper(), path) for path, operations in app.openapi()["paths"].items() for method in operations}      # every route in the published contract
    assert len(served) == 87
    assert served - set(access.ROUTE_PERMISSIONS) == {("GET", "/v1/health")}          # the only route without an identity
    assert set(access.ROUTE_PERMISSIONS) - served == set()
    assert {p for p in access.ROUTE_PERMISSIONS.values() if p is not None} <= set(auth.PERMISSIONS)
    assert [k for k, p in access.ROUTE_PERMISSIONS.items() if p is None] == [("GET", "/v1/me"), ("GET", "/v1/time")]
    # nothing that creates or changes is reachable on the read permission alone, except where the handler applies its own stricter check
    stricter_in_handler = {("POST", "/v1/ingestions"), ("POST", "/v1/conflicts/{conflict_id}/decisions"), ("PUT", "/v1/governance"), ("POST", "/v1/proposals"),
                           ("POST", "/v1/proposals/{proposal_id}/review"), ("POST", "/v1/proposals/{proposal_id}/execute"), ("POST", "/v1/proposals/{proposal_id}/resume"),
                           ("POST", "/v1/proposals/{proposal_id}/cancel"), ("POST", "/v1/simulated-environment/{target_uid}/inject"), ("POST", "/v1/integrations/equations"),
                           ("POST", "/v1/integrations/equations/{proposal_id}/review"), ("POST", "/v1/capabilities/{name}")}
    reads_by_post = {("POST", "/v1/validation"), ("POST", "/v1/aliases/lookup"), ("POST", "/v1/graph/analytics")}
    on_read = {k for k, p in access.ROUTE_PERMISSIONS.items() if k[0] != "GET" and p == "inventory.read"}
    assert on_read == stricter_in_handler | reads_by_post


def test_an_undeclared_route_refuses_everyone():
    operator = Principal("t", "op@t", ("analyst", "operator"))
    with pytest.raises(AuthError) as refused:
        access.enforce(operator, "GET", "/v1/not-declared")
    assert refused.value.status == 503
    with pytest.raises(AuthError):
        access.enforce(operator, "GET", None)
    access.enforce(operator, "GET", "/v1/resources")


def test_roles_without_the_permission_are_refused_before_the_handler(app, monkeypatch):
    monkeypatch.setitem(auth.DEMO_PRINCIPALS, "demo-freight-auditor", Principal("demo-freight", "auditor@demo-freight", ("auditor",)))
    monkeypatch.setitem(auth.DEMO_PRINCIPALS, "demo-freight-policy", Principal("demo-freight", "policy@demo-freight", ("policy-admin",)))
    api = TestClient(app)
    auditor, policy, analyst = bearer("demo-freight-auditor"), bearer("demo-freight-policy"), bearer("demo-freight-analyst")
    assert api.get("/v1/resources", headers=auditor).status_code == 200 and api.get("/v1/me", headers=policy).status_code == 200
    before = (api.get("/v1/scenarios", headers=analyst).json()["total"], api.get("/v1/snapshots", headers=analyst).json()["total"])
    for who in (auditor, policy):                                             # neither role runs scenarios
        for path, body in (("/v1/scenarios", {"name": "x"}), ("/v1/snapshots", {"name": "x"}), ("/v1/forecasts", {}), ("/v1/experiments", {}), ("/v1/plans/compare", {})):
            refused = api.post(path, json=body, headers=who)
            assert refused.status_code == 403 and "scenarios.run" in refused.json()["detail"], (path, refused.text)
    assert (api.get("/v1/scenarios", headers=analyst).json()["total"], api.get("/v1/snapshots", headers=analyst).json()["total"]) == before   # nothing was created
    snapshot = api.post("/v1/snapshots", json={"name": "allowed"}, headers=analyst)
    assert snapshot.status_code in (200, 201), snapshot.text
    assert api.post("/v1/scenarios", json={"name": "allowed", "snapshot_id": snapshot.json()["snapshot_id"]}, headers=analyst).status_code in (200, 201)
    assert api.post("/v1/scenarios", json={"name": "x"}).status_code == 401
