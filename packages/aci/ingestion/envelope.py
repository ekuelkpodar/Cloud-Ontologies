"""Normalized event envelope (brief §6.2). Strict: unknown fields are rejected."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ucio.identity import ABSENT, UNKNOWN, IdentityKey
from ucio.temporal import norm_ts

SCHEMA_VERSION = "1.0.0"
_MISSING = {"@absent": ABSENT, "@unknown": UNKNOWN}


class Ref(BaseModel):
    """Reference to another entity by its full identity tuple (never by name)."""
    model_config = ConfigDict(extra="forbid")
    provider: str
    native_kind: str
    native_id: str
    partition: str = "@absent"
    scope: str = "@absent"
    incarnation: str = "@absent"

    def resource_id(self, tenant_id: str) -> str:
        return IdentityKey(tenant_id, self.provider, _MISSING.get(self.partition, self.partition),
                           _MISSING.get(self.scope, self.scope), self.native_kind, self.native_id,
                           _MISSING.get(self.incarnation, self.incarnation)).resource_id()


class Link(BaseModel):
    model_config = ConfigDict(extra="forbid")
    predicate: str
    target: Ref
    evidence_kind: Literal["observed", "declared"] | None = None


class Identity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str
    partition: str = "@absent"
    scope: str = "@absent"
    incarnation: str = "@absent"


_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?P<seconds>:\d{2})?(?:[.,](?P<fraction>\d+))?\s*(?P<zone>Z|z|[+-]\d{2}:?\d{2})?$")


def source_time(raw: Any) -> dict | None:
    """How the source wrote an instant, before it is normalised to UTC at microsecond precision for storage.
    Storage pads every timestamp to six fractional digits; this records how many of them the source actually gave."""
    if not isinstance(raw, str):
        return None
    match = _STAMP.match(raw.strip())
    if not match:
        return None                      # not a form this function can describe; validation decides whether it is accepted
    digits = len(match["fraction"] or "")
    if not match["seconds"]:
        precision = "minute"
    elif digits == 0:
        precision = "second"
    else:
        precision = {3: "millisecond", 6: "microsecond", 9: "nanosecond"}.get(digits, f"{digits} fractional digits")
    zone = match["zone"] or ""
    return {"text": raw.strip()[:64], "precision": precision, "fraction_digits": digits,
            "utc_offset": "+00:00" if zone in ("Z", "z") else zone, "truncated_in_storage": digits > 6}


class Envelope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1.0.0"]
    event_id: str = Field(min_length=1, max_length=200)
    tenant_id: str = Field(min_length=1, max_length=100)
    source: str = Field(min_length=1, max_length=100)
    source_scope: str = Field(min_length=1, max_length=300)
    observed_at: str
    received_at: str | None = None  # informational only; knowledge time is assigned by the server clock
    operation: Literal["upsert", "delete", "claim", "retract"]
    native_kind: str = Field(min_length=1, max_length=200)
    native_id: str = Field(min_length=1, max_length=1024)
    attributes: dict = Field(default_factory=dict)
    evidence_kind: Literal["observed", "declared", "inferred", "simulated", "predicted", "synthetic"]
    origin: Literal["synthetic", "real"] | None = None
    mapping_version: str = Field(min_length=1, max_length=60)
    identity: Identity | None = None
    canonical_class: str | None = None
    links: list[Link] = Field(default_factory=list, max_length=200)
    valid_to: str | None = None
    correlation_id: str | None = None
    causation_id: str | None = None  # workflow lineage, not scientific causality
    # Derived by the server from `observed_at` as it was sent; a value supplied by the caller is replaced.
    observed_at_source: dict | None = Field(default=None, description="How the source wrote observed_at (text, precision, offset). Server-derived.")

    @model_validator(mode="before")
    @classmethod
    def _keep_source_precision(cls, data):
        if isinstance(data, dict):
            data = dict(data)
            raw, kept = data.get("observed_at"), data.get("observed_at_source")
            # a stored envelope read back carries the normalised instant and the original text: keep the original
            # when it names the same instant, otherwise describe what was sent now
            if isinstance(kept, dict) and isinstance(kept.get("text"), str) and isinstance(raw, str):
                try:
                    if norm_ts(kept["text"]) == norm_ts(raw):
                        raw = kept["text"]
                except ValueError:
                    pass
            data["observed_at_source"] = source_time(raw)
        return data

    @field_validator("observed_at", "received_at", "valid_to")
    @classmethod
    def _utc(cls, value):
        return None if value is None else norm_ts(value)

    def effective_evidence_kind(self) -> str:
        # The brief's sample uses evidence_kind "synthetic"; origin is tracked separately.
        return "observed" if self.evidence_kind == "synthetic" else self.evidence_kind

    def effective_origin(self) -> str:
        # A claim derived from a fixture stays synthetic, whatever the payload says.
        if self.source.startswith("fixture.") or self.evidence_kind == "synthetic":
            return "synthetic"
        return self.origin or "real"

    def provider(self) -> str:
        if self.identity:
            return self.identity.provider
        return self.source.split(".")[1] if self.source.startswith("fixture.") and self.source.count(".") >= 1 else self.source.split(".")[0]

    def subject_ref(self) -> Ref:
        ident = self.identity or Identity(provider=self.provider())
        return Ref(provider=ident.provider, native_kind=self.native_kind, native_id=self.native_id,
                   partition=ident.partition, scope=ident.scope, incarnation=ident.incarnation)

    def content_hash(self) -> str:
        """Hash of the semantic content. `received_at` is excluded: a retry is the same event."""
        # how the instant was written is excluded too: "…Z" and "…+00:00" are the same event
        doc = self.model_dump(mode="json", exclude={"received_at", "observed_at_source"})
        return hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def make_claim(*, tenant_id: str, source: str, source_scope: str, subject: dict, predicate: str, obj: dict, observed_at: str,
               event_id: str, mapping_version: str, evidence_kind: str = "declared", valid_to: str | None = None,
               canonical_class: str | None = None, **attributes) -> dict:
    """Build a claim envelope about `subject` (a Ref-shaped dict). Used by the connectors."""
    identity = {k: subject[k] for k in ("provider", "partition", "scope", "incarnation") if k in subject}
    out = {"schema_version": SCHEMA_VERSION, "event_id": event_id, "tenant_id": tenant_id, "source": source,
           "source_scope": source_scope, "observed_at": observed_at, "operation": "claim",
           "native_kind": subject["native_kind"], "native_id": subject["native_id"], "identity": identity,
           "evidence_kind": evidence_kind, "mapping_version": mapping_version, "canonical_class": canonical_class,
           "attributes": {"predicate": predicate, "object": obj, **attributes}, "links": []}
    if valid_to:
        out["valid_to"] = valid_to
    return out
