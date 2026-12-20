"""Deterministic opaque resource identity (brief §5.1).

Identity tuple: (tenant, provider, partition, scope, native_kind, native_id, incarnation).
Rules enforced here and covered by tests/unit/test_identity.py:

* Display names, public addresses and tags are never part of the key.
* Region is only part of the identity when the provider scopes the native ID by it
  (callers put it into ``scope``); it is not appended implicitly.
* Absent ("this identity has no such component", e.g. a global scope) and unknown
  ("the source did not tell us") are distinct, encoded values.
* Provider-specific normalisation is explicit: Azure resource IDs are
  case-insensitive and are lower-cased; AWS, Google Cloud, OCI and Kubernetes
  identifiers are case-sensitive and kept verbatim.
* The encoding is unambiguous: a JSON array of tagged components, so
  ("ab", "c") can never collide with ("a", "bc").
* The original native ID is not recoverable from the opaque ID; keep it only in
  authorised storage.
"""

from __future__ import annotations

import base64
import hashlib
import json
import unicodedata
from dataclasses import dataclass
from enum import Enum

IDENTITY_SCHEME = "ucio-id-v1"


class Missing(Enum):
    ABSENT = "absent"  # component does not apply (e.g. a global resource has no region)
    UNKNOWN = "unknown"  # component applies but the source did not provide it


ABSENT = Missing.ABSENT
UNKNOWN = Missing.UNKNOWN
Component = str | Missing

CASE_INSENSITIVE_PROVIDERS = frozenset({"azure"})
KNOWN_PROVIDERS = frozenset({"aws", "azure", "gcp", "oci", "kubernetes", "private", "catalog", "otel", "terraform", "billing"})


class IdentityError(ValueError):
    pass


def _norm_text(value: str) -> str:
    return unicodedata.normalize("NFC", value)


def canonical_native_id(provider: str, native_id: str) -> str:
    """Provider-specific canonical form of a native identifier."""
    if not isinstance(native_id, str) or native_id == "":
        raise IdentityError("native_id must be a non-empty string")
    value = _norm_text(native_id)
    if provider in CASE_INSENSITIVE_PROVIDERS:
        value = value.lower().rstrip("/")
    return value


def _encode(component: Component) -> list:
    if isinstance(component, Missing):
        return ["m", component.value]
    if not isinstance(component, str):
        raise IdentityError(f"identity components must be str or Missing, got {type(component).__name__}")
    return ["s", _norm_text(component)]


@dataclass(frozen=True)
class IdentityKey:
    tenant: str
    provider: str
    partition: Component
    scope: Component
    native_kind: str
    native_id: str
    incarnation: Component = ABSENT

    def __post_init__(self):
        for name in ("tenant", "provider", "native_kind", "native_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise IdentityError(f"{name} is required for identity and must be a non-empty string")
        if self.provider not in KNOWN_PROVIDERS:
            raise IdentityError(f"unknown provider '{self.provider}'")

    def canonical(self) -> str:
        scope = self.scope
        if isinstance(scope, str) and self.provider in CASE_INSENSITIVE_PROVIDERS:
            scope = scope.lower()
        parts = [
            ["s", IDENTITY_SCHEME],
            _encode(self.tenant),
            _encode(self.provider),
            _encode(self.partition),
            _encode(scope),
            _encode(self.native_kind if self.provider not in CASE_INSENSITIVE_PROVIDERS else self.native_kind.lower()),
            _encode(canonical_native_id(self.provider, self.native_id)),
            _encode(self.incarnation),
        ]
        return json.dumps(parts, ensure_ascii=False, separators=(",", ":"))

    def resource_id(self) -> str:
        digest = hashlib.sha256(self.canonical().encode("utf-8")).digest()
        return "r_" + base64.b32encode(digest[:20]).decode("ascii").lower()


def resource_id(tenant: str, provider: str, partition: Component, scope: Component, native_kind: str,
                native_id: str, incarnation: Component = ABSENT) -> str:
    return IdentityKey(tenant, provider, partition, scope, native_kind, native_id, incarnation).resource_id()


def opaque_id(prefix: str, *parts: str) -> str:
    """Deterministic opaque ID for non-resource records (assertions, evidence, snapshots)."""
    payload = json.dumps([IDENTITY_SCHEME, prefix, *parts], ensure_ascii=False, separators=(",", ":"))
    digest = hashlib.sha256(payload.encode("utf-8")).digest()
    return f"{prefix}_" + base64.b32encode(digest[:15]).decode("ascii").lower()


def tenant_key(tenant: str) -> str:
    """Opaque path segment for a tenant in instance IRIs (never the display name)."""
    return opaque_id("t", tenant)
