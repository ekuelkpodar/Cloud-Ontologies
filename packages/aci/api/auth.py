"""Caller identity. The tenant, actor and roles of a request come from here and nowhere else.

Two modes, chosen by the operator and never by a request:

- `demo` (the default of `aci serve`, which binds to 127.0.0.1): fixed, public bearer strings that select a
  synthetic tenant and role for the offline walkthrough. They are not an authentication mechanism.
- `oidc`: a signed JWT from the configured identity provider. Issuer, audience, algorithm, signature, expiry
  and the required claims are verified by PyJWT; no signature code is written here. Tenant, subject and roles
  come from the verified token only.

Any other mode, a missing verifier, or a verifier that cannot decide answers 503 or 401: nothing falls back
to the demo identities.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Principal:
    tenant_id: str
    actor: str
    roles: tuple[str, ...]
    kind: str = "human"  # human | agent

    def has(self, role: str) -> bool:
        return role in self.roles

    def can(self, permission: str) -> bool:
        """Whether one of this caller's roles grants the permission. Only humans hold approval and dispatch."""
        if permission in HUMAN_ONLY and self.kind != "human":
            return False
        return any(permission in ROLE_PERMISSIONS.get(role, ()) for role in self.roles)


# What a caller may do. A role is a named set of these; routes and services name the permission they need.
PERMISSIONS = ("inventory.read", "findings.read", "findings.triage", "connectors.manage", "scenarios.run", "changes.propose", "changes.approve",
               "changes.dispatch", "changes.verify", "audit.read", "policy.manage", "emergency.stop")
_READ = ("inventory.read", "scenarios.run")
ROLE_PERMISSIONS: dict[str, tuple[str, ...]] = {
    "analyst": _READ,
    "operator": (*_READ, "changes.propose", "changes.dispatch", "changes.verify", "connectors.manage", "emergency.stop", "findings.read", "findings.triage"),
    "approver": (*_READ, "changes.approve"),
    "auditor": ("inventory.read", "audit.read", "findings.read"),
    "security-analyst": ("inventory.read", "findings.read", "findings.triage"),
    "policy-admin": ("inventory.read", "policy.manage"),
}
HUMAN_ONLY = frozenset({"changes.approve", "changes.dispatch", "policy.manage"})


DEMO_PRINCIPALS = {
    "demo-freight-analyst": Principal("demo-freight", "analyst@demo-freight", ("analyst",)),
    "demo-freight-operator": Principal("demo-freight", "operator@demo-freight", ("analyst", "operator")),
    "demo-freight-approver": Principal("demo-freight", "approver@demo-freight", ("analyst", "approver")),
    "demo-freight-agent": Principal("demo-freight", "agent@demo-freight", ("analyst", "operator"), kind="agent"),
    "demo-rival-analyst": Principal("demo-rival", "analyst@demo-rival", ("analyst",)),
    "demo-rival-operator": Principal("demo-rival", "operator@demo-rival", ("analyst", "operator")),
}


class AuthError(Exception):
    def __init__(self, status: int, detail: str):
        self.status, self.detail = status, detail


def resolve(authorization: str | None, mode: str = "demo", verifier: OidcVerifier | None = None) -> Principal:
    if mode not in ("demo", "oidc") or (mode == "oidc" and verifier is None):
        raise AuthError(503, "no identity provider is configured")
    if not authorization or not authorization.startswith("Bearer "):
        raise AuthError(401, "missing bearer credential")
    if mode == "oidc":
        assert verifier is not None
        return verifier.verify(authorization.removeprefix("Bearer ").strip())
    principal = DEMO_PRINCIPALS.get(authorization.removeprefix("Bearer ").strip())
    if principal is None:
        raise AuthError(401, "unknown credential")
    return principal


def require(principal: Principal, role: str) -> None:
    if not principal.has(role):
        raise AuthError(403, f"role '{role}' is required")


def permit(principal: Principal, permission: str) -> None:
    if permission not in PERMISSIONS:
        raise AuthError(503, "unknown permission")          # a typo in a route must not become an open door
    if not principal.can(permission):
        raise AuthError(403, f"permission '{permission}' is required")


# ------------------------------------------------------------------------------------------ OIDC
ASYMMETRIC = ("RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA")
_TENANT = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")


class AuthConfigError(Exception):
    """The deployment's identity configuration is unusable. Raised at start, never per request."""


@dataclass(frozen=True)
class OidcConfig:
    issuer: str
    audience: str
    algorithms: tuple[str, ...] = ("RS256", "ES256")
    tenant_claim: str = "tenant"
    roles_claim: str = "roles"
    kind_claim: str = "principal_kind"
    leeway_s: int = 30
    max_lifetime_s: int = 3600                      # a token valid for longer is not a short-lived session
    tenants: frozenset[str] | None = None           # when set, a token for any other tenant is refused
    max_token_bytes: int = 8192

    def __post_init__(self) -> None:
        if not self.issuer.startswith("https://"):
            raise AuthConfigError("the issuer must be an https URL")
        if not self.audience:
            raise AuthConfigError("an audience is required")
        if not self.algorithms or any(a not in ASYMMETRIC for a in self.algorithms):
            raise AuthConfigError(f"algorithms must be asymmetric signatures from {list(ASYMMETRIC)}")
        if not (0 <= self.leeway_s <= 120) or not (60 <= self.max_lifetime_s <= 86400):
            raise AuthConfigError("leeway must be 0-120 s and the longest token lifetime 60 s to 24 h")


@dataclass
class OidcVerifier:
    """Verifies a bearer JWT against a key set. `load_keys` returns the provider's JWKS document; it is called
    at start and again, at most once per `reload_after_s`, when a token names a key that is not known (rotation)."""
    config: OidcConfig
    load_keys: Callable[[], dict]
    is_revoked: Callable[[dict], bool] = lambda claims: False
    now: Callable[[], float] = time.time
    reload_after_s: float = 60.0
    _keys: dict[str, Any] = field(default_factory=dict, repr=False)
    _loaded_at: float = field(default=float("-inf"), repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self) -> None:
        self._reload()
        if not self._keys:
            raise AuthConfigError("the key set holds no usable signing key")

    def _reload(self) -> None:
        import jwt

        keys: dict[str, Any] = {}
        try:
            document = self.load_keys()
            for entry in document.get("keys", []):
                if entry.get("use", "sig") != "sig" or not entry.get("kid") or entry.get("kty") == "oct":
                    continue                                   # never a shared secret, never an encryption key
                keys[entry["kid"]] = jwt.PyJWK.from_dict(entry)
        except Exception:                                      # noqa: BLE001 — an unreadable key set keeps the keys already held
            keys = {}
        with self._lock:
            self._loaded_at = self.now()
            if keys:
                self._keys = keys

    def _key(self, kid: str):
        key = self._keys.get(kid)
        if key is None and self.now() - self._loaded_at >= self.reload_after_s:
            self._reload()
            key = self._keys.get(kid)
        return key

    def verify(self, token: str) -> Principal:
        import jwt

        cfg = self.config
        if not token or len(token) > cfg.max_token_bytes:
            raise AuthError(401, "invalid credential")
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise AuthError(401, "invalid credential") from None
        if header.get("alg") not in cfg.algorithms or not isinstance(header.get("kid"), str):
            raise AuthError(401, "invalid credential: algorithm or key id not accepted")
        key = self._key(header["kid"])
        if key is None:
            raise AuthError(401, "invalid credential: unknown signing key")
        try:
            claims = jwt.decode(token, key.key, algorithms=[header["alg"]], audience=cfg.audience, issuer=cfg.issuer, leeway=cfg.leeway_s,
                                options={"require": ["exp", "iat", "iss", "aud", "sub"], "verify_signature": True, "verify_exp": True,
                                         "verify_nbf": True, "verify_iat": True, "verify_aud": True, "verify_iss": True})
        except jwt.ExpiredSignatureError:
            raise AuthError(401, "credential expired") from None
        except jwt.PyJWTError:
            raise AuthError(401, "invalid credential") from None
        if not isinstance(claims["exp"], (int, float)) or not isinstance(claims["iat"], (int, float)) \
                or claims["exp"] - claims["iat"] > cfg.max_lifetime_s:
            raise AuthError(401, "invalid credential: lifetime longer than this deployment accepts")
        subject, tenant = claims["sub"], claims.get(cfg.tenant_claim)
        if not isinstance(subject, str) or not subject or len(subject) > 200 or any(ord(ch) < 32 for ch in subject):
            raise AuthError(401, "invalid credential: subject")
        if not isinstance(tenant, str) or not _TENANT.match(tenant) or (cfg.tenants is not None and tenant not in cfg.tenants):
            raise AuthError(403, "the credential names no tenant of this deployment")
        try:
            revoked = self.is_revoked(claims)
        except Exception:                                      # noqa: BLE001 — a revocation check that cannot answer denies
            raise AuthError(503, "revocation status unavailable") from None
        if revoked:
            raise AuthError(401, "credential revoked")
        named = claims.get(cfg.roles_claim)
        roles = tuple(sorted({r for r in named if isinstance(r, str) and r in ROLE_PERMISSIONS})) if isinstance(named, list) else ()
        if not roles:
            raise AuthError(403, "the credential holds no role of this deployment")
        kind = "human" if claims.get(cfg.kind_claim, "human") == "human" else "agent"      # anything not declared human is a service
        return Principal(tenant, f"{subject}@{tenant}", roles, kind=kind)


def file_keys(path: str | Path) -> Callable[[], dict]:
    """A JWKS document on disk, refreshed by the operator's own tooling. Reading a file keeps the service from
    making outbound requests on the word of a token."""
    def load() -> dict:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    return load


def file_revocations(path: str | Path) -> Callable[[dict], bool]:
    """{"sub": [...], "jti": [...]} on disk, re-read when it changes. A file that cannot be read denies everyone."""
    state: dict[str, Any] = {"mtime": None, "sub": frozenset(), "jti": frozenset()}

    def revoked(claims: dict) -> bool:
        mtime = os.stat(path).st_mtime_ns
        if mtime != state["mtime"]:
            document = json.loads(Path(path).read_text(encoding="utf-8"))
            state.update(mtime=mtime, sub=frozenset(document.get("sub", [])), jti=frozenset(document.get("jti", [])))
        return claims.get("sub") in state["sub"] or claims.get("jti") in state["jti"]
    return revoked


def verifier_from_env(env: dict[str, str] | None = None) -> OidcVerifier:
    """Build the verifier of an `ACI_AUTH=oidc` deployment, or refuse to start. No default fills a missing value."""
    env = dict(os.environ if env is None else env)
    missing = [name for name in ("ACI_OIDC_ISSUER", "ACI_OIDC_AUDIENCE", "ACI_OIDC_JWKS_FILE") if not env.get(name)]
    if missing:
        raise AuthConfigError(f"ACI_AUTH=oidc needs {', '.join(missing)}")
    tenants = frozenset(t.strip() for t in env.get("ACI_OIDC_TENANTS", "").split(",") if t.strip()) or None
    algorithms = tuple(a.strip() for a in env.get("ACI_OIDC_ALGORITHMS", "RS256,ES256").split(",") if a.strip())
    config = OidcConfig(env["ACI_OIDC_ISSUER"], env["ACI_OIDC_AUDIENCE"], algorithms=algorithms, tenants=tenants,
                        tenant_claim=env.get("ACI_OIDC_TENANT_CLAIM", "tenant"), roles_claim=env.get("ACI_OIDC_ROLES_CLAIM", "roles"))
    revoked = file_revocations(env["ACI_OIDC_REVOKED_FILE"]) if env.get("ACI_OIDC_REVOKED_FILE") else (lambda claims: False)
    return OidcVerifier(config, file_keys(env["ACI_OIDC_JWKS_FILE"]), is_revoked=revoked)     # an unreadable file holds no key: refused
