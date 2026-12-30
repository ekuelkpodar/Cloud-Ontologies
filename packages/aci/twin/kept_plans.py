"""Resource plans a person chose to keep (enterprise brief W09).

A kept plan is the answer that was given for one stated problem, with that problem. Keeping it changes nothing
else: it creates no proposal and approves nothing, and a later plan for the same problem may differ if the
planner or the problem's evidence changed. Keeping the same problem again returns the first record.
"""

from __future__ import annotations

import hashlib
import json

from ucio.temporal import norm_ts

from ..store.db import Database

MAX_DOCUMENT_BYTES = 400_000


class Refused(ValueError):
    """The record is understood and not kept."""


def _summary(row: dict) -> dict:
    doc = json.loads(row["document"])
    result = doc["result"]
    recommended = result.get("recommended") or {}
    return {"plan_id": row["plan_id"], "recorded_at": row["recorded_at"], "recorded_by": row["recorded_by"], "status": row["status"],
            "problem_digest": row["problem_digest"], "model_gate_source": row["model_gate_source"],
            "variables": len(doc["problem"].get("variables") or []),
            "abstention_reason": (result.get("abstention") or {}).get("reason"),
            "cost_per_hour": (recommended.get("objectives") or {}).get("cost_per_hour"),
            "is_proposal": False, "authorizes_change": False}


def keep(db: Database, tenant: str, *, actor: str, now: str, problem: dict, result: dict, model_gate_source: str | None) -> dict:
    digest = hashlib.sha256(json.dumps(problem, sort_keys=True, default=str).encode()).hexdigest()
    plan_id = "rpl_" + hashlib.sha256(f"{tenant}\x1f{digest}".encode()).hexdigest()[:20]
    document = json.dumps({"problem": problem, "result": result}, sort_keys=True, default=str)
    if len(document.encode()) > MAX_DOCUMENT_BYTES:
        raise Refused(f"a plan whose record exceeds {MAX_DOCUMENT_BYTES} bytes is not kept; narrow the problem")
    with db.transaction():
        known = db.one("SELECT * FROM resource_plans WHERE tenant_id = ? AND plan_id = ?", (tenant, plan_id))
        if known is not None:
            return one(db, tenant, plan_id) | {"repeated": True}                  # the first answer stands; it is not recomputed over
        db.insert("resource_plans", {"tenant_id": tenant, "plan_id": plan_id, "recorded_at": norm_ts(now), "recorded_by": actor, "status": result["status"],
                                     "problem_digest": digest, "model_gate_source": model_gate_source, "document": document})
    return one(db, tenant, plan_id) | {"repeated": False}


def listing(db: Database, tenant: str) -> list[dict]:
    """Kept plans, newest first, without the problem and the full answer."""
    return [_summary(r) for r in db.query("SELECT * FROM resource_plans WHERE tenant_id = ? ORDER BY recorded_at DESC, plan_id DESC", (tenant,))]


def one(db: Database, tenant: str, plan_id: str) -> dict:
    found = find(db, tenant, plan_id)
    if found is None:
        raise LookupError(plan_id)
    return found


def find(db: Database, tenant: str, plan_id: str) -> dict | None:
    row = db.one("SELECT * FROM resource_plans WHERE tenant_id = ? AND plan_id = ?", (tenant, plan_id))
    if row is None:
        return None
    doc = json.loads(row["document"])
    return _summary(row) | {"problem": doc["problem"], "result": doc["result"]}
