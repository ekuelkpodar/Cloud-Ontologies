"""Failure scenarios a person chose to keep (enterprise brief W08).

A kept simulation is the answer given for one scenario on one model, with the request as it was run. For a model
derived from the graph, the record names the graph snapshot it was derived from; the same scenario on a later
graph is a different record. Keeping the same request again returns the first record. A record is a conditional
what-if: it is not a forecast, nothing was injected to produce it, and it authorizes nothing.
"""

from __future__ import annotations

import hashlib
import json

from ucio.temporal import norm_ts

from ..store.db import Database

MAX_DOCUMENT_BYTES = 600_000


class Refused(ValueError):
    """The record is understood and not kept."""


def _summary(row: dict) -> dict:
    doc = json.loads(row["document"])
    model, result = doc["answer"]["model"], doc["answer"]["result"]
    return {"simulation_id": row["simulation_id"], "recorded_at": row["recorded_at"], "recorded_by": row["recorded_by"], "model_from": row["model_from"],
            "request_digest": row["request_digest"], "graph_snapshot": model.get("snapshot"), "nodes": model["nodes"], "dependencies": model["dependencies"],
            "unreviewed_inferred": model["unreviewed_inferred"], "shocks": [s.get("node") for s in doc["request"]["scenario"].get("shocks") or [] if isinstance(s, dict)][:20],
            "horizon_s": result.get("horizon_s"), "runs": result.get("runs"), "blast_radius": result.get("blast_radius"),
            "conditional_on_scenario": True, "is_forecast": False, "authorizes_change": False}


def keep(db: Database, tenant: str, *, actor: str, now: str, request: dict, answer: dict) -> dict:
    """`request` is what was run: the scenario, seeds, interventions, the criticality option, and either the model
    given or the key of the graph snapshot the model was derived from."""
    digest = hashlib.sha256(json.dumps(request, sort_keys=True, default=str).encode()).hexdigest()
    simulation_id = "csm_" + hashlib.sha256(f"{tenant}\x1f{digest}".encode()).hexdigest()[:20]
    document = json.dumps({"request": request, "answer": answer}, sort_keys=True, default=str)
    if len(document.encode()) > MAX_DOCUMENT_BYTES:
        raise Refused(f"a simulation whose record exceeds {MAX_DOCUMENT_BYTES} bytes is not kept; use a smaller model or fewer interventions")
    with db.transaction():
        if db.one("SELECT 1 AS x FROM cascade_simulations WHERE tenant_id = ? AND simulation_id = ?", (tenant, simulation_id)) is not None:
            return one(db, tenant, simulation_id) | {"repeated": True}
        db.insert("cascade_simulations", {"tenant_id": tenant, "simulation_id": simulation_id, "recorded_at": norm_ts(now), "recorded_by": actor,
                                          "model_from": answer["model"]["from"], "request_digest": digest, "document": document})
    return one(db, tenant, simulation_id) | {"repeated": False}


def listing(db: Database, tenant: str) -> list[dict]:
    """Kept simulations, newest first, without the request and the full answer."""
    return [_summary(r) for r in db.query("SELECT * FROM cascade_simulations WHERE tenant_id = ? ORDER BY recorded_at DESC, simulation_id DESC", (tenant,))]


def find(db: Database, tenant: str, simulation_id: str) -> dict | None:
    row = db.one("SELECT * FROM cascade_simulations WHERE tenant_id = ? AND simulation_id = ?", (tenant, simulation_id))
    if row is None:
        return None
    doc = json.loads(row["document"])
    return _summary(row) | {"request": doc["request"], "answer": doc["answer"]}


def one(db: Database, tenant: str, simulation_id: str) -> dict:
    found = find(db, tenant, simulation_id)
    if found is None:
        raise LookupError(simulation_id)
    return found
