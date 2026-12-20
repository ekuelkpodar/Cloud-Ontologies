"""Terraform plan mapper: desired state only, from a redacted and reviewed plan export.

Sensitive values are never stored: every path flagged in `after_sensitive` is dropped before
anything else looks at the document, and only allowlisted fields are read afterwards.
Desired configuration is kept apart from observed state (it never overwrites it).
"""

from __future__ import annotations

import hashlib
from typing import Any

from ucio.temporal import norm_ts

from ..ingestion.envelope import make_claim

SOURCE = "fixture.terraform"
PACK_VERSION = "terraform-1.0.0"
KIND = "terraform/resource_change"
ALLOWLISTS = {KIND: {"address", "resource_type", "actions", "desired_replicas", "instance_class", "reviewed_by",
                     "sensitive_dropped"}}


class UnreviewedPlan(ValueError):
    pass


def drop_sensitive(after, sensitive) -> tuple[Any, int]:
    """Remove every value whose mirror in `after_sensitive` is true. Returns (clean, dropped count)."""
    if sensitive is True:
        return None, 1
    dropped = 0
    if isinstance(after, dict) and isinstance(sensitive, dict):
        out = {}
        for key, value in after.items():
            clean, n = drop_sensitive(value, sensitive.get(key))
            dropped += n
            if sensitive.get(key) is not True:
                out[key] = clean
        return out, dropped
    if isinstance(after, list) and isinstance(sensitive, list):
        out_list = []
        for i, value in enumerate(after):
            clean, n = drop_sensitive(value, sensitive[i] if i < len(sensitive) else None)
            dropped += n
            out_list.append(clean)
        return out_list, dropped
    return after, 0


def map_plan(plan: dict, *, tenant_id: str) -> tuple[list[dict], dict]:
    if not plan.get("redacted") or not plan.get("reviewed_by"):
        raise UnreviewedPlan("only redacted, reviewed plan exports are accepted")
    observed_at = norm_ts(plan["reviewed_at"])
    stats = {"changes": 0, "sensitive_dropped": 0, "without_target": 0}
    envelopes = []
    for change in plan.get("resource_changes", []):
        stats["changes"] += 1
        body = change.get("change", {})
        after, dropped = drop_sensitive(body.get("after") or {}, body.get("after_sensitive") or {})
        stats["sensitive_dropped"] += dropped
        address = change["address"]
        attrs = {"address": address, "resource_type": change.get("type"), "actions": body.get("actions", []),
                 "desired_replicas": ((after or {}).get("spec") or {}).get("replicas"),
                 "instance_class": (after or {}).get("instance_class"), "reviewed_by": plan["reviewed_by"],
                 "sensitive_dropped": dropped}
        digest = hashlib.sha256(f"{address}|{observed_at}".encode()).hexdigest()[:20]
        desired = {"provider": "terraform", "native_kind": KIND, "native_id": address}
        envelopes.append({"schema_version": "1.0.0", "event_id": f"tf:{digest}", "tenant_id": tenant_id, "source": SOURCE,
                          "source_scope": "plan", "observed_at": observed_at, "operation": "upsert", "native_kind": KIND,
                          "native_id": address, "identity": {"provider": "terraform"}, "canonical_class": "DesiredConfiguration",
                          "attributes": {k: v for k, v in attrs.items() if v is not None}, "links": [],
                          "evidence_kind": "declared", "mapping_version": PACK_VERSION})
        target = change.get("ucio_ref")
        if not target:
            stats["without_target"] += 1
            continue
        envelopes.append(make_claim(tenant_id=tenant_id, source=SOURCE, source_scope="plan", subject=target,
                                    predicate="governedBy", obj=desired, observed_at=observed_at,
                                    event_id=f"tf:{digest}:target", mapping_version=PACK_VERSION, evidence_ref=address))
    return envelopes, stats
