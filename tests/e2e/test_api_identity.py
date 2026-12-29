"""The API behind a verified identity (ACI_AUTH=oidc), and the rule that every route asks who is calling."""
import json
import os
import re
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from aci.api import auth
from aci.api.app import create_app
from tests.conftest import ROOT
from tests.unit.test_auth_oidc import AUD, ISS, Idp

PUBLIC = {"/v1/health", "/v1/docs", "/v1/openapi.json"}       # liveness, the offline API page and the contract: no tenant data


@pytest.fixture(scope="module")
def idp():
    return Idp()


@pytest.fixture(scope="module")
def secured(idp):
    return TestClient(create_app(load_demo=True, auth_mode="oidc", verifier=auth.OidcVerifier(auth.OidcConfig(ISS, AUD), idp.load)))


def bearer(idp, **claims):
    return {"Authorization": "Bearer " + idp.token(**claims)}


def operations(client):
    doc = json.loads((ROOT / "packages" / "contracts" / "openapi.json").read_text())
    for path, item in doc["paths"].items():
        for method in item:
            if method in ("get", "post", "put", "patch", "delete"):
                yield method, path, re.sub(r"\{[^}]+\}", "1", path)


@pytest.mark.parametrize("mode", ["demo", "oidc"])
def test_every_operation_asks_for_a_credential_before_anything_else(mode, idp):
    verifier = auth.OidcVerifier(auth.OidcConfig(ISS, AUD), idp.load) if mode == "oidc" else None
    client = TestClient(create_app(load_demo=True, auth_mode=mode, verifier=verifier))
    checked = 0
    for method, path, url in operations(client):
        if path in PUBLIC:
            continue
        for headers in ({}, {"Authorization": "Basic dXNlcjpwYXNz"}, {"Authorization": "Bearer "}, {"Authorization": "Bearer made-up"}):
            out = client.request(method.upper(), url, headers=headers, json={} if method != "get" else None)
            assert out.status_code == 401, (mode, method, path, headers, out.status_code, out.text[:120])
        checked += 1
    assert checked >= 50


def test_a_deployment_without_a_usable_identity_provider_answers_nobody(idp):
    for mode, verifier in (("oidc", None), ("jwt", None), ("off", auth.OidcVerifier(auth.OidcConfig(ISS, AUD), idp.load))):
        client = TestClient(create_app(load_demo=True, auth_mode=mode, verifier=verifier))
        for headers in ({"Authorization": "Bearer demo-freight-operator"}, bearer(idp)):
            assert client.get("/v1/resources", headers=headers).status_code == 503, mode


def test_demo_bearers_are_not_credentials_once_an_identity_provider_is_configured(secured, idp):
    assert secured.get("/v1/resources", headers={"Authorization": "Bearer demo-freight-operator"}).status_code == 401
    assert secured.get("/v1/resources", headers=bearer(idp)).status_code == 200


def test_tenant_and_roles_come_from_the_verified_token_and_nothing_else(secured, idp):
    mine = secured.get("/v1/resources", headers=bearer(idp)).json()
    assert mine["total"] > 0
    me = secured.get("/v1/me", headers=bearer(idp, roles=["analyst", "approver"])).json()
    assert (me["tenant"], me["actor"], me["roles"]) == ("demo-freight", "u-17@demo-freight", ["analyst", "approver"])
    # a caller of another tenant cannot name ours in a header, a query value or a body
    other = bearer(idp, tenant="some-other-tenant", sub="u-99")
    for extra in ({"X-Tenant": "demo-freight"}, {"X-Tenant-ID": "demo-freight"}, {"X-Forwarded-User": "operator@demo-freight"}):
        assert secured.get("/v1/resources", headers=other | extra).json()["total"] == 0
    assert secured.get("/v1/resources", params={"tenant": "demo-freight", "tenant_id": "demo-freight"}, headers=other).json()["total"] == 0
    uid = mine["items"][0]["id"]
    assert secured.get(f"/v1/resources/{uid}", headers=bearer(idp)).status_code == 200
    assert secured.get(f"/v1/resources/{uid}", headers=other).status_code == 404            # not "forbidden": its existence is not confirmed
    made = secured.post("/v1/snapshots", json={"name": "theirs", "tenant_id": "demo-freight"}, headers=bearer(idp, tenant="some-other-tenant", roles=["operator"]))
    assert made.status_code in (201, 422)
    assert all(s["name"] != "theirs" for s in secured.get("/v1/snapshots", headers=bearer(idp)).json()["items"])


def test_roles_from_the_token_gate_writes(secured, idp):
    decision = {"decision": "both-valid", "rationale": "reviewed"}
    for roles, status in ((["analyst"], 403), (["approver"], 403), (["auditor"], 403), (["operator"], 201)):
        out = secured.post("/v1/conflicts/1/decisions", json=decision, headers=bearer(idp, roles=roles))
        assert out.status_code == status, (roles, out.status_code, out.text[:120])
    assert secured.get("/v1/resources", headers=bearer(idp, roles=["root"])).status_code == 403                    # no role of this deployment
    expired = bearer(idp, iat=1_000_000, exp=1_000_600, roles=["operator"])
    out = secured.post("/v1/conflicts/1/decisions", json=decision, headers=expired)
    assert out.status_code == 401 and out.json()["detail"] == "credential expired"


def serve(*args, **env):
    clean = {k: v for k, v in os.environ.items() if not k.startswith("ACI_")}
    return subprocess.run([sys.executable, "-m", "aci.cli.main", "serve", "--port", "0", *args], env=clean | env, capture_output=True, text=True, timeout=60)


def test_the_server_refuses_to_start_with_an_unsafe_identity_configuration(tmp_path):
    for args, env, why in ((("--host", "0.0.0.0"), {}, "demo identities on a non-loopback address"),
                           (("--host", "0.0.0.0", "--allow-non-loopback"), {}, "demo identities on a non-loopback address"),
                           ((), {"ACI_AUTH": "none"}, "ACI_AUTH must be demo or oidc"),
                           ((), {"ACI_AUTH": "oidc"}, "ACI_AUTH=oidc needs ACI_OIDC_ISSUER"),
                           ((), {"ACI_AUTH": "oidc", "ACI_OIDC_ISSUER": "http://idp.example.test", "ACI_OIDC_AUDIENCE": "a", "ACI_OIDC_JWKS_FILE": str(tmp_path / "k.json")},
                            "issuer must be an https URL"),
                           ((), {"ACI_AUTH": "oidc", "ACI_OIDC_ISSUER": ISS, "ACI_OIDC_AUDIENCE": "a", "ACI_OIDC_JWKS_FILE": str(tmp_path / "missing.json")},
                            "no usable signing key")):
        out = serve("--data-dir", str(tmp_path), *args, **env)
        assert out.returncode != 0 and why in out.stderr, (args, env, out.stderr[-300:])
