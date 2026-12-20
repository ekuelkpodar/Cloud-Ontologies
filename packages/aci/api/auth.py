"""Caller identity. The tenant, actor and roles of a request come from here and nowhere else.

The built-in principals are DEMO identities for the offline walkthrough: fixed, public bearer
strings that select a synthetic tenant and role. They are not an authentication mechanism and
are refused unless ACI_AUTH=demo (the default of `aci serve`, which binds to 127.0.0.1).
A deployment must replace `resolve` with a real identity provider integration.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Principal:
    tenant_id: str
    actor: str
    roles: tuple[str, ...]
    kind: str = "human"  # human | agent

    def has(self, role: str) -> bool:
        return role in self.roles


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


def resolve(authorization: str | None, mode: str = "demo") -> Principal:
    if mode != "demo":
        raise AuthError(503, "no identity provider is configured")
    if not authorization or not authorization.startswith("Bearer "):
        raise AuthError(401, "missing bearer credential")
    principal = DEMO_PRINCIPALS.get(authorization.removeprefix("Bearer ").strip())
    if principal is None:
        raise AuthError(401, "unknown credential")
    return principal


def require(principal: Principal, role: str) -> None:
    if not principal.has(role):
        raise AuthError(403, f"role '{role}' is required")
