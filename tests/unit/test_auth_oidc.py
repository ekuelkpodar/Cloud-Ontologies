"""OIDC/JWT verification. Keys are generated for each run; nothing here is a real credential and no network is used."""
import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from aci.api import auth

ISS, AUD = "https://idp.example.test/realm", "ucio-api"


class Idp:
    """A stand-in identity provider: holds private keys and publishes their public halves as a JWKS document."""

    def __init__(self):
        self.private, self.jwks, self.loads = {}, {"keys": []}, 0
        self.add("k1")

    def add(self, kid, kind="rsa"):
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048) if kind == "rsa" else ec.generate_private_key(ec.SECP256R1())
        algorithm = jwt.algorithms.RSAAlgorithm if kind == "rsa" else jwt.algorithms.ECAlgorithm
        self.private[kid] = (key, "RS256" if kind == "rsa" else "ES256")
        self.jwks["keys"].append({**json.loads(algorithm.to_jwk(key.public_key())), "kid": kid, "use": "sig"})

    def load(self):
        self.loads += 1
        return json.loads(json.dumps(self.jwks))

    def token(self, kid="k1", headers=None, key=None, algorithm=None, **claims):
        now = int(time.time())
        body = {"iss": ISS, "aud": AUD, "sub": "u-17", "iat": now, "exp": now + 600, "tenant": "demo-freight", "roles": ["analyst"]} | claims
        body = {k: v for k, v in body.items() if v is not None}
        private, alg = self.private[kid]
        return jwt.encode(body, key or private, algorithm=algorithm or alg, headers={"kid": kid} | (headers or {}))


@pytest.fixture(scope="module")
def idp():
    return Idp()


@pytest.fixture
def verifier(idp):
    return auth.OidcVerifier(auth.OidcConfig(ISS, AUD), idp.load)


def refused(verifier, token, status=401):
    with pytest.raises(auth.AuthError) as err:
        verifier.verify(token)
    assert err.value.status == status, err.value.detail
    return err.value.detail


def test_a_valid_token_gives_tenant_subject_and_roles_from_its_claims_only(idp, verifier):
    who = verifier.verify(idp.token(roles=["operator", "analyst", "root", 7]))
    assert (who.tenant_id, who.actor, who.roles, who.kind) == ("demo-freight", "u-17@demo-freight", ("analyst", "operator"), "human")
    assert who.can("changes.propose") and not who.can("changes.approve") and not who.can("policy.manage")
    service = verifier.verify(idp.token(principal_kind="service", roles=["operator", "approver"]))
    assert service.kind == "agent" and service.can("changes.propose")
    assert not service.can("changes.approve") and not service.can("changes.dispatch")          # only a human approves or dispatches


def test_time_issuer_audience_and_lifetime_are_enforced(idp, verifier):
    now = int(time.time())
    assert refused(verifier, idp.token(iat=now - 900, exp=now - 300)) == "credential expired"
    refused(verifier, idp.token(nbf=now + 300))
    refused(verifier, idp.token(iat=now + 300, exp=now + 600))                     # issued in the future
    refused(verifier, idp.token(iss="https://other.example.test/realm"))
    refused(verifier, idp.token(aud="another-api"))
    refused(verifier, idp.token(aud=None))
    refused(verifier, idp.token(exp=None))
    refused(verifier, idp.token(sub=None))
    assert "lifetime" in refused(verifier, idp.token(exp=now + 90000))             # a day-long token is not a short-lived session
    assert verifier.verify(idp.token(aud=["another-api", AUD])).tenant_id == "demo-freight"


def test_signature_algorithm_and_key_confusion_are_refused(idp, verifier):
    good = idp.token()
    head, body, signature = good.split(".")
    refused(verifier, f"{head}.{body}.{signature[:-4]}AAAA")                       # tampered signature
    other = jwt.encode(jwt.decode(good, options={"verify_signature": False}) | {"roles": ["operator"]}, "x" * 32, algorithm="HS256")
    forged = f"{head}.{other.split('.')[1]}.{signature}"
    refused(verifier, forged)                                                      # claims changed under the old signature
    unsigned = jwt.encode({"iss": ISS, "aud": AUD, "sub": "u", "tenant": "demo-freight", "roles": ["operator"]}, None, algorithm="none",
                          headers={"kid": "k1"})
    assert "algorithm" in refused(verifier, unsigned)
    # The classic confusion attack, built by hand because the library refuses to sign with a public key:
    # an HS256 token whose shared secret is the provider's published public key.
    import base64
    import hashlib
    import hmac

    from cryptography.hazmat.primitives import serialization
    public_pem = jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(idp.jwks["keys"][0])).public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)

    def b64(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
    signing_input = b64(json.dumps({"alg": "HS256", "typ": "JWT", "kid": "k1"}).encode()) + "." + b64(json.dumps(
        {"iss": ISS, "aud": AUD, "sub": "u", "iat": int(time.time()), "exp": int(time.time()) + 60, "tenant": "demo-freight", "roles": ["operator"]}).encode())
    confused = signing_input + "." + b64(hmac.new(public_pem, signing_input.encode(), hashlib.sha256).digest())
    assert "algorithm" in refused(verifier, confused)                              # the public key used as a shared secret
    refused(verifier, idp.token(headers={"kid": "nope"}))
    for junk in ("", "a.b.c", "not-a-token", "x" * 9000, good + "." + good):
        refused(verifier, junk)


def test_tenant_and_roles_must_come_from_the_token_and_be_known(idp):
    verifier = auth.OidcVerifier(auth.OidcConfig(ISS, AUD, tenants=frozenset({"demo-freight"})), idp.load)
    assert "tenant" in refused(verifier, idp.token(tenant="demo-rival"), 403)       # a real tenant, but not one of this deployment
    for tenant in (None, "", "Demo Freight", "a/b", ["demo-freight"], "x" * 80):
        refused(verifier, idp.token(tenant=tenant), 403)
    for roles in (None, [], "operator", ["root"], [{"role": "operator"}]):
        assert "role" in refused(verifier, idp.token(roles=roles), 403)
    refused(verifier, idp.token(sub="line\nbreak"))


def test_a_rotated_key_is_picked_up_without_a_restart_and_reloads_are_rate_limited(idp):
    clock = {"t": 1000.0}
    verifier = auth.OidcVerifier(auth.OidcConfig(ISS, AUD), idp.load, now=lambda: clock["t"], reload_after_s=60)
    loads = idp.loads
    idp.add("k2", kind="ec")
    assert "unknown signing key" in refused(verifier, idp.token("k2"))             # too soon after the last load: no reload storm
    refused(verifier, idp.token(headers={"kid": "made-up"}))
    assert idp.loads == loads
    clock["t"] += 61
    assert verifier.verify(idp.token("k2")).tenant_id == "demo-freight" and idp.loads == loads + 1
    assert verifier.verify(idp.token("k1")).tenant_id == "demo-freight"            # the old key is still published, so still valid


def test_a_key_set_that_becomes_unreadable_keeps_the_keys_already_held(idp):
    clock, broken = {"t": 0.0}, {"on": False}

    def load():
        if broken["on"]:
            raise OSError("gone")
        return idp.load()
    verifier = auth.OidcVerifier(auth.OidcConfig(ISS, AUD), load, now=lambda: clock["t"])
    broken["on"], clock["t"] = True, 500.0
    refused(verifier, idp.token(headers={"kid": "unknown"}))
    assert verifier.verify(idp.token()).actor == "u-17@demo-freight"


def test_revocation_denies_and_a_check_that_cannot_answer_denies_too(idp, tmp_path):
    listing = tmp_path / "revoked.json"
    listing.write_text(json.dumps({"sub": [], "jti": []}))
    verifier = auth.OidcVerifier(auth.OidcConfig(ISS, AUD), idp.load, is_revoked=auth.file_revocations(listing))
    token = idp.token(jti="t-1")
    assert verifier.verify(token).tenant_id == "demo-freight"
    listing.write_text(json.dumps({"sub": [], "jti": ["t-1"]}))
    import os
    os.utime(listing, ns=(1, time.time_ns() + 10_000_000))
    assert refused(verifier, token) == "credential revoked"
    listing.write_text(json.dumps({"sub": ["u-17"]}))
    os.utime(listing, ns=(1, time.time_ns() + 20_000_000))
    assert refused(verifier, idp.token(jti="t-2")) == "credential revoked"
    listing.unlink()
    assert refused(verifier, idp.token(jti="t-3"), 503) == "revocation status unavailable"


def test_an_unusable_identity_configuration_refuses_to_start(idp, tmp_path):
    for bad in (dict(issuer="http://idp.example.test"), dict(audience=""), dict(algorithms=("HS256",)), dict(algorithms=("none",)), dict(algorithms=()),
                dict(max_lifetime_s=10), dict(leeway_s=3600)):
        with pytest.raises(auth.AuthConfigError):
            auth.OidcConfig(**({"issuer": ISS, "audience": AUD} | bad))
    with pytest.raises(auth.AuthConfigError, match="no usable signing key"):
        auth.OidcVerifier(auth.OidcConfig(ISS, AUD), lambda: {"keys": [{"kty": "oct", "kid": "s", "k": "c2VjcmV0"}]})
    with pytest.raises(auth.AuthConfigError, match="ACI_OIDC_AUDIENCE, ACI_OIDC_JWKS_FILE"):
        auth.verifier_from_env({"ACI_OIDC_ISSUER": ISS})
    with pytest.raises(auth.AuthConfigError):
        auth.verifier_from_env({"ACI_OIDC_ISSUER": ISS, "ACI_OIDC_AUDIENCE": AUD, "ACI_OIDC_JWKS_FILE": str(tmp_path / "missing.json")})
    keys = tmp_path / "jwks.json"
    keys.write_text(json.dumps(idp.jwks))
    verifier = auth.verifier_from_env({"ACI_OIDC_ISSUER": ISS, "ACI_OIDC_AUDIENCE": AUD, "ACI_OIDC_JWKS_FILE": str(keys), "ACI_OIDC_TENANTS": "demo-freight"})
    assert verifier.verify(idp.token()).roles == ("analyst",)


def test_modes_never_fall_back_to_the_demo_identities(idp, verifier):
    assert auth.resolve("Bearer demo-freight-operator").roles == ("analyst", "operator")
    for mode, checker in (("oidc", None), ("none", None), ("", verifier), ("production", verifier)):
        with pytest.raises(auth.AuthError) as err:
            auth.resolve("Bearer demo-freight-operator", mode, checker)
        assert err.value.status == 503
    with pytest.raises(auth.AuthError) as err:
        auth.resolve("Bearer demo-freight-operator", "oidc", verifier)             # a demo bearer is not a token
    assert err.value.status == 401
    assert auth.resolve("Bearer " + idp.token(), "oidc", verifier).tenant_id == "demo-freight"
    with pytest.raises(auth.AuthError) as err:
        auth.permit(auth.resolve("Bearer demo-freight-analyst"), "changes.aprove")  # a misspelt permission is not an open door
    assert err.value.status == 503
