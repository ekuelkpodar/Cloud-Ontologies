"""Scenario forks: immutable, copy-on-write, isolated from observed state (brief §8).

A scenario = (snapshot, parent scenario, overrides, interventions). Its effective configuration is
reference defaults ← facts from the tenant graph at the snapshot ← overrides along the fork chain.
Creating, forking or simulating a scenario never writes an event or an assertion.
"""

from __future__ import annotations

import json

from ucio.identity import opaque_id

from ..api import service
from ..graph.view import GraphView
from ..ingestion.envelope import Ref
from ..store.db import Database
from . import config as cfg
from .des import INTERVENTIONS

MAX_FORK_DEPTH = 20


def _catalog(tenant: str, kind: str, name: str) -> str:
    return Ref(provider="catalog", native_kind=f"catalog/{kind}", native_id=name).resource_id(tenant)


def graph_facts(db: Database, tenant: str, as_of: str, known_at: str) -> dict:
    """Twin inputs that come from the graph, each with the assertion ids it rests on. Missing facts are
    reported as missing (the reference default is then used and labelled an assumption)."""
    view = GraphView(db, tenant, as_of, known_at)
    booking, worker = _catalog(tenant, "Microservice", "booking-api"), _catalog(tenant, "Microservice", "confirmation-worker")
    facts: dict[str, dict] = {}
    missing: list[str] = []

    def fact(key: str, value, evidence: list[str], what: str):
        if value is None:
            missing.append(f"{key}: {what} not found in the graph at this time; reference default used")
        else:
            facts[key] = {"value": value, "evidence": evidence, "what": what}

    def deployment(service_id: str):
        for e in view.out_edges(service_id, "realizedBy"):
            node = view.nodes.get(e["object_id"])
            if node is not None and node.present:
                return node, [e["assertion_id"]] + [s["assertion_id"] for s in node.sources]
        return None, []

    dep, ev = deployment(booking)
    fact("api.ready_pods", dep.attrs.get("ready_replicas") if dep else None, ev, "ready replicas of the booking Deployment")
    wdep, wev = deployment(worker)
    fact("workers.count", wdep.attrs.get("ready_replicas") if wdep else None, wev, "ready replicas of the confirmation worker Deployment")
    by_label = {}
    for cls in ("ConnectionPool", "CapacityPool", "Reservation", "SLO", "ScalingPolicy"):
        for node in view.find(cls=cls):
            by_label[(cls, tuple(sorted(e["object_id"] for e in view.out_edges(node.id) if e["predicate"] in ("partOf", "targetsService", "governedBy"))))] = node

    def linked(cls: str, target: str):
        for (c, targets), node in by_label.items():
            if c == cls and target in targets:
                return node
        return None

    pool = linked("ConnectionPool", booking)
    fact("api.pool_size_per_pod", pool.attrs.get("pool_size") if pool else None, [s["assertion_id"] for s in pool.sources] if pool else [], "booking API connection pool per pod")
    wpool = linked("ConnectionPool", worker)
    fact("workers.pool_size_per_pod", wpool.attrs.get("pool_size") if wpool else None, [s["assertion_id"] for s in wpool.sources] if wpool else [], "worker connection pool per pod")
    cap = next(iter(view.find(cls="CapacityPool")), None)
    fact("database.connection_limit", cap.attrs.get("capacity_units") if cap else None, [s["assertion_id"] for s in cap.sources] if cap else [], "database connection limit")
    res = next(iter(view.find(cls="Reservation")), None)
    fact("database.reserved_connections", res.attrs.get("reserved_units") if res else None, [s["assertion_id"] for s in res.sources] if res else [], "reserved database connections")
    slo = linked("SLO", booking)
    fact("slo.accept_p95_ms", slo.attrs.get("numeric_value") if slo else None, [s["assertion_id"] for s in slo.sources] if slo else [], "accept-booking P95 objective")
    wslo = linked("SLO", worker)
    fact("slo.confirmation_queue_age_s", wslo.attrs.get("numeric_value") if wslo else None, [s["assertion_id"] for s in wslo.sources] if wslo else [], "confirmation queue-age objective")
    policy = linked("ScalingPolicy", booking)
    for key, attr in (("api.min_replicas", "minimum"), ("api.max_replicas", "maximum"), ("api.max_step", "maximum_step")):
        fact(key, policy.attrs.get(attr) if policy else None, [s["assertion_id"] for s in policy.sources] if policy else [], f"scaling policy {attr}")
    target = {"deployment_id": dep.id if dep else None, "resource_version": dep.attrs.get("resource_version") if dep else None,
              "generation": dep.attrs.get("generation") if dep else None, "spec_replicas": dep.attrs.get("spec_replicas") if dep else None,
              "ready_replicas": dep.attrs.get("ready_replicas") if dep else None,
              "managed_by": [view.label(e["object_id"]) for e in view.out_edges(dep.id, "managedBy")] if dep else []}
    return {"facts": facts, "missing": missing, "target": target, "valid_at": view.valid_at, "known_at": view.known_at}


def base_config(db: Database, tenant: str, snapshot: dict) -> tuple[dict, dict]:
    facts = graph_facts(db, tenant, snapshot["as_of"], snapshot["known_at"])
    config = cfg.reference_config()
    for key, f in facts["facts"].items():
        section, name = key.split(".")
        config[section][name] = f["value"]
    return config, facts


def _row(db: Database, tenant: str, scenario_id: str) -> dict:
    row = db.one("SELECT * FROM scenarios WHERE tenant_id = ? AND scenario_id = ?", (tenant, scenario_id))
    if row is None:
        raise service.NotFound("scenario not found")
    row["overrides"], row["interventions"] = json.loads(row["overrides"]), json.loads(row["interventions"])
    return row


def create(db: Database, tenant: str, actor: str, *, name: str, now: str, snapshot_id: str | None = None,
           parent_id: str | None = None, overrides: dict | None = None, interventions: list[dict] | None = None) -> dict:
    overrides, interventions = overrides or {}, interventions or []
    if parent_id:
        parent = _row(db, tenant, parent_id)
        snapshot_id = parent["snapshot_id"]
        depth, cursor = 1, parent
        while cursor["parent_id"]:
            cursor = _row(db, tenant, cursor["parent_id"])
            depth += 1
            if depth > MAX_FORK_DEPTH:
                raise cfg.ConfigError("fork chain is too deep")
    elif not snapshot_id:
        raise cfg.ConfigError("a scenario is forked from a named snapshot or from another scenario")
    snapshot = service.get_snapshot(db, tenant, snapshot_id)
    for item in interventions:
        if set(item) - {"at_s", "kind", "value", "factor"} or item.get("kind") not in INTERVENTIONS:
            raise cfg.ConfigError(f"unknown or malformed intervention: {item!r}")
    base, _ = base_config(db, tenant, snapshot)
    chain = (resolve(db, tenant, parent_id)["config"] if parent_id else base)
    effective = cfg.apply_overrides(chain, overrides)   # validates; raises ConfigError
    digest = cfg.digest({"config": effective, "interventions": interventions})
    scenario_id = opaque_id("sc", tenant, snapshot_id, parent_id or "", name, digest)
    if db.one("SELECT 1 AS x FROM scenarios WHERE tenant_id = ? AND scenario_id = ?", (tenant, scenario_id)) is None:
        db.insert("scenarios", {"scenario_id": scenario_id, "tenant_id": tenant, "name": name, "snapshot_id": snapshot_id,
                                "parent_id": parent_id, "overrides": json.dumps(overrides, sort_keys=True),
                                "interventions": json.dumps(interventions, sort_keys=True), "config_digest": digest,
                                "created_by": actor, "created_at": now})
    return resolve(db, tenant, scenario_id)


def resolve(db: Database, tenant: str, scenario_id: str) -> dict:
    """Effective configuration of a scenario, with the provenance of every non-default input."""
    row = _row(db, tenant, scenario_id)
    chain = [row]
    while chain[-1]["parent_id"]:
        chain.append(_row(db, tenant, chain[-1]["parent_id"]))
    snapshot = service.get_snapshot(db, tenant, row["snapshot_id"])
    config, facts = base_config(db, tenant, snapshot)
    changed: dict[str, dict] = {}
    for item in reversed(chain):
        config = cfg.apply_overrides(config, item["overrides"])
        for key, value in item["overrides"].items():
            changed[key] = {"value": value, "set_in": item["scenario_id"]}
    interventions = [i for item in reversed(chain) for i in item["interventions"]]
    budget = cfg.connection_budget(config)
    return {"scenario_id": row["scenario_id"], "name": row["name"], "snapshot": snapshot, "parent_id": row["parent_id"],
            "overrides": row["overrides"], "effective_overrides": changed, "interventions": interventions,
            "config": config, "config_digest": row["config_digest"], "model_version": cfg.MODEL_VERSION,
            "graph_inputs": facts["facts"], "missing_graph_inputs": facts["missing"], "target": facts["target"],
            "assumptions": "Every parameter not listed under graph_inputs or overrides is a synthetic laboratory default "
                           "(fixtures/twin/reference-workload.yaml).",
            "connection_budget": {**budget.__dict__, "explanation": budget.explain()},
            "created_by": row["created_by"], "created_at": row["created_at"], "writes_observed_state": False}


def list_scenarios(db: Database, tenant: str) -> list[dict]:
    return db.query("SELECT scenario_id, name, snapshot_id, parent_id, config_digest, created_by, created_at FROM scenarios "
                    "WHERE tenant_id = ? ORDER BY created_at, scenario_id", (tenant,))
