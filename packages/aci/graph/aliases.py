"""Lookup by alias (ADR 0008). An alias is a recorded statement that a name of some kind referred to a resource.

It is never a key: this lookup is tenant-scoped and time-scoped, returns every candidate rather than one answer, and
nothing in `GraphView` uses it. The alias text itself is not stored; only a tenant-scoped hash is compared.
"""
from __future__ import annotations

from ucio.identity import opaque_id
from ucio.temporal import norm_ts

from ..store.db import Database
from .view import GraphView

MAX_ALIAS_CHARS = 512


def lookup(db: Database, tenant_id: str, *, alias_kind: str, alias: str, valid_at: str, known_at: str | None = None) -> dict:
    if not alias or len(alias) > MAX_ALIAS_CHARS or len(alias_kind) > 80:
        raise ValueError(f"alias must be 1 to {MAX_ALIAS_CHARS} characters and alias_kind at most 80")
    valid, known = norm_ts(valid_at), norm_ts(known_at) if known_at else norm_ts(valid_at)
    digest = opaque_id("al", tenant_id, alias_kind or "", alias)
    decisions = db.query("SELECT id, decision, subject_id, reverses, rationale, actor, valid_from, recorded_at FROM identity_decisions "
                         "WHERE tenant_id = ? AND recorded_at <= ? AND valid_from <= ? AND (alias_hash = ? OR decision = 'reverse') ORDER BY id",
                         (tenant_id, known, valid, digest))
    reversed_ids = {d["reverses"] for d in decisions if d["decision"] == "reverse"}
    live = [d for d in decisions if d["decision"] == "alias" and d["id"] not in reversed_ids]
    withdrawn = sum(1 for d in decisions if d["decision"] == "alias" and d["id"] in reversed_ids)
    view = GraphView(db, tenant_id, valid, known) if live else None
    candidates = []
    for d in live:
        assert view is not None
        resource_id = view.canonical(d["subject_id"])
        node = view.nodes.get(resource_id)
        candidates.append({"resource_id": resource_id, "class": node.cls if node else None, "label": node.label if node else None,
                           "present_at_valid_time": bool(node and node.present), "decision_id": d["id"], "rationale": d["rationale"],
                           "recorded_by": d["actor"], "alias_valid_from": d["valid_from"], "recorded_at": d["recorded_at"]})
    distinct = len({c["resource_id"] for c in candidates})
    return {"alias_kind": alias_kind, "time_scope": {"valid_at": valid, "known_at": known}, "candidates": candidates,
            "distinct_resources": distinct, "ambiguous": distinct > 1, "withdrawn_decisions": withdrawn,
            "note": "Candidates only: an alias is a recorded statement about a name, never an identity. "
                    "Names are reused; confirm a candidate by its identity tuple before acting on it."}
