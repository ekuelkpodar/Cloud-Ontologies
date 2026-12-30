"""Incident hypotheses and a typed runbook catalog (enterprise brief W10).

Given an incident on a service, this module gathers what the tenant's own records say (unhealthy dependencies,
structural findings since a baseline, posture failures, replica shortfalls), ranks hypotheses by that evidence and
points at a runbook from a versioned catalog, an escalation, or nothing.

What it never does:

- It does not execute anything. The only path to a change is the existing governed proposal flow, which today
  carries replica changes in simulation; every other runbook is described for a person and marked as not connected.
- Identity changes, isolation, destructive changes, data deletion, secret access or rotation and disabling a
  protection are escalations by construction. No catalog entry automates them.
- When the two best hypotheses are close, it asks for review instead of picking one.
- Names, labels and log text are data. They are echoed as evidence and never decide which runbook is chosen.
"""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta

from ucio.temporal import norm_ts, parse_ts

from ..graph import anomaly, sparse
from ..store.db import Database

CATALOG_VERSION = "1"
AMBIGUITY_MARGIN = 0.15            # the best hypothesis must lead the second by this share of the total
MIN_SCORE = 1.0                    # below this, the evidence supports no hypothesis
MAX_INCIDENTS_PER_SERVICE_PER_HOUR = 3
SYMPTOMS = ("latency", "errors", "unavailable", "queue_backlog", "saturation")
NEVER_AUTOMATED = ("identity or permission change", "network or workload isolation", "destructive resource modification", "data deletion",
                   "secret access or rotation", "disabling a protection", "any irreversible change")

RUNBOOKS: list[dict] = [
    {"id": "scale-within-bounds", "version": "1", "title": "Change replicas inside the pre-approved bounds", "risk_class": "low", "owner": "platform",
     "addresses": ["insufficient_ready_capacity"], "allowed_actions": ["set_replicas"], "allowed_targets": ["Deployment"],
     "prerequisites": ["a twin scenario and experiment for the target", "policy bounds for the target", "no competing controller on the target"],
     "required_evidence": ["replica shortfall or saturation recorded for the target", "a simulated plan that meets the service objectives"],
     "approval_class": "human approval, not by the proposer", "limits": {"maximum_step": "as set by policy", "cost_ceiling": "as set by policy"},
     "verification": ["ready replicas equal the requested count", "service objectives hold in the verification window"],
     "rollback": "set replicas back to the recorded previous value (compensation in the governed flow)",
     "execution": {"path": "governed proposal flow", "connected": True, "how": "run a scenario for the target, then POST /v1/proposals; this module creates no proposal"}},
    {"id": "restart-stateless-lab-workload", "version": "1", "title": "Restart a stateless workload known to be safe to restart, in a lab", "risk_class": "low",
     "owner": "service owner", "addresses": ["workload_not_ready"], "allowed_actions": ["rolling_restart"], "allowed_targets": ["Deployment"],
     "prerequisites": ["the workload is recorded as stateless", "at least two ready replicas", "an authorized lab environment"],
     "required_evidence": ["pods of the workload recorded as not ready"], "approval_class": "human approval",
     "limits": {"max_unavailable": 1}, "verification": ["all replicas ready", "no new error symptom"], "rollback": "none needed: a restart changes no configuration",
     "execution": {"path": "none", "connected": False, "how": "described for a person; the governed executor carries replica changes only"}},
    {"id": "revert-canary", "version": "1", "title": "Send traffic back from a canary to the stable version", "risk_class": "medium", "owner": "service owner",
     "addresses": ["recent_change"], "allowed_actions": ["set_traffic_split"], "allowed_targets": ["Microservice", "Service"],
     "prerequisites": ["a canary is recorded for the service", "the stable version is still deployed"],
     "required_evidence": ["a change to the service recorded after the baseline", "symptoms that began after the change"], "approval_class": "human approval",
     "limits": {"traffic_step": "one step back to the stable version"}, "verification": ["symptoms recede in the verification window"],
     "rollback": "restore the previous split",
     "execution": {"path": "none", "connected": False, "how": "described for a person; no traffic adapter exists"}},
    {"id": "restore-known-good-configuration", "version": "1", "title": "Restore a tested, known-good configuration", "risk_class": "medium", "owner": "service owner",
     "addresses": ["recent_change", "configuration_drift"], "allowed_actions": ["apply_recorded_configuration"], "allowed_targets": ["Deployment", "DatabaseInstance"],
     "prerequisites": ["a desired configuration is recorded and reviewed", "the configuration was applied successfully before"],
     "required_evidence": ["observed configuration differs from the reviewed one"], "approval_class": "human approval",
     "limits": {"scope": "the one target"}, "verification": ["observed configuration equals the reviewed one"], "rollback": "re-apply the configuration recorded before the step",
     "execution": {"path": "none", "connected": False, "how": "described for a person; no configuration adapter exists"}},
    {"id": "rebalance-test-queue", "version": "1", "title": "Rebalance consumers of an authorized test queue", "risk_class": "low", "owner": "service owner",
     "addresses": ["queue_backlog"], "allowed_actions": ["rebalance_consumers"], "allowed_targets": ["Queue"],
     "prerequisites": ["the queue is marked as a test queue", "an authorized lab environment"], "required_evidence": ["queue backlog symptom"],
     "approval_class": "human approval", "limits": {"scope": "the one queue"}, "verification": ["queue age falls in the verification window"],
     "rollback": "restore the previous assignment",
     "execution": {"path": "none", "connected": False, "how": "described for a person; no queue adapter exists"}},
]
ESCALATIONS = {
    "dependency_unavailable": "the dependency's owner: this service cannot repair what it relies on",
    "access_change": "security and the resource owner: identity and permission changes are never automated",
    "redundancy_lost": "the owner of the group that lost members: restoring capacity there is their decision",
    "ownership_or_structure_change": "the teams named in the change",
}
_HEALTHY = {"available", "running", "active", "ready", "succeeded", "healthy", "true", "bound", "in-use"}
_UNHEALTHY = {"failed", "stopped", "stopping", "unavailable", "degraded", "error", "false", "pending", "crashloopbackoff", "terminated", "unknown", "deleting"}


class Refused(ValueError):
    """The request is understood and not allowed."""


def catalog() -> dict:
    return {"version": CATALOG_VERSION, "runbooks": RUNBOOKS, "never_automated": list(NEVER_AUTOMATED), "escalations": ESCALATIONS,
            "note": "Only scale-within-bounds is connected to an execution path, the governed proposal flow, and that path is simulated. "
                    "Every other entry is a description for a person."}


def _health(node) -> tuple[str, str | None]:
    for key in ("ready", "status", "state", "phase"):
        if key in node.attrs and node.attrs[key] is not None:
            value = str(node.attrs[key]).strip().lower()
            if value in _UNHEALTHY:
                return "unhealthy", f"{key} is recorded as {node.attrs[key]!r}"
            if value in _HEALTHY:
                return "healthy", None
            return "unknown", f"{key} is recorded as {node.attrs[key]!r}, which is not a value this check recognizes"
    return "unknown", None


def correlate(view, before: sparse.Snapshot, after: sparse.Snapshot, *, service_id: str, symptoms: list[str], posture_failures: list[dict] | None = None) -> dict:
    """Ranked hypotheses for an incident on `service_id`, each with the records that support it."""
    if service_id not in view.nodes or not view.nodes[service_id].present:
        raise LookupError("service not found")
    if not symptoms or any(s not in SYMPTOMS for s in symptoms) or len(set(symptoms)) != len(symptoms):
        raise Refused(f"symptoms are chosen from {SYMPTOMS}")
    relies = sparse.reach(after, service_id, direction="out", depth=4, layers=("service", "connectivity"))
    scope = {service_id, *map(str, relies["nodes"])}
    # workloads and their pods hang off the service by realizedBy / partOf
    parts: dict[str, list[str]] = {}
    for e in view.edges:
        if e["predicate"] == "partOf":
            parts.setdefault(e["object_id"], []).append(e["subject_id"])
    frontier = list(scope)
    while frontier:
        for child in parts.get(frontier.pop(), []):
            if child not in scope:
                scope.add(child)
                frontier.append(child)
    hypotheses: dict[str, dict] = {}

    def support(kind: str, weight: float, evidence: dict):
        h = hypotheses.setdefault(kind, {"kind": kind, "score": 0.0, "evidence": []})
        h["score"] += weight
        if len(h["evidence"]) < 12:
            h["evidence"].append(evidence)

    unknown_health = 0
    for node_id in sorted(scope):
        node = view.nodes.get(node_id)
        if node is None or not node.present or node_id == service_id:
            continue
        state, why = _health(node)
        unknown_health += state == "unknown"
        if state != "unhealthy":
            continue
        record = {"resource": node_id, "class": node.cls, "label_as_data": node.label, "record": why}
        if node.cls == "Pod":
            support("workload_not_ready", 1.0, record)
        else:
            support("dependency_unavailable", 2.0 if "unavailable" in symptoms or "errors" in symptoms else 1.5, record)
    for node_id in sorted(scope):
        node = view.nodes.get(node_id)
        if node is not None and node.present and node.cls in ("Deployment", "ReplicaSet"):
            want, ready = node.attrs.get("spec_replicas"), node.attrs.get("ready_replicas")
            if isinstance(want, (int, float)) and isinstance(ready, (int, float)) and ready < want:
                support("insufficient_ready_capacity", 2.0 if {"saturation", "latency", "queue_backlog"} & set(symptoms) else 1.0,
                        {"resource": node_id, "class": node.cls, "record": f"{ready:g} of {want:g} replicas ready"})
    if "saturation" in symptoms:
        support("insufficient_ready_capacity", 1.0, {"symptom": "saturation"})
    if "queue_backlog" in symptoms:
        support("queue_backlog", 1.0, {"symptom": "queue_backlog"})
    structural = anomaly.compare(before, after, spectral_checks=False)
    for f in structural["findings"]:
        touched = {str(x) for x in f["subject"].split("|")} | {str(v) for item in f["evidence"] for k, v in item.items() if k in ("from", "to")}
        if not touched & scope:
            continue
        record = {"finding": f["finding_id"], "detector": f["detector"], "subject": f["subject"], "severity": f["severity"]}
        kind = {"privilege_relationship": "access_change", "redundancy_loss": "redundancy_lost", "new_dependency": "recent_change", "vanished_dependency": "recent_change",
                "dependency_cycle": "recent_change", "layer_mismatch": "recent_change", "ownership_change": "ownership_or_structure_change",
                "fragmentation": "recent_change", "dependency_concentration": "recent_change"}.get(f["detector"])
        if kind == "ownership_or_structure_change":
            support(kind, 0.5, record)                               # who owns a thing rarely explains why it fails; kept as context
        elif kind:
            support(kind, {"high": 2.0, "medium": 1.5, "low": 1.0}[f["severity"]], record)
    for p in posture_failures or []:
        if p["resource_id"] in scope:
            support("known_weakness", 0.5, {"rule": p["rule_id"], "resource": p["resource_id"], "note": "a standing posture failure; it predates the incident unless shown otherwise"})
    # What else relies on a dependency recorded as unhealthy: the same question the incident's service answers, asked
    # from the dependency's side. Reachability in the recorded graph only.
    shared = []
    for record in hypotheses.get("dependency_unavailable", {}).get("evidence", []):
        upstream = sparse.reach(after, record["resource"], direction="in", depth=4, layers=("service", "connectivity"))
        others = sorted(str(n) for n in upstream["nodes"] if str(n) not in (service_id, record["resource"]))
        owners = sorted({e["object_id"] for e in view.edges if e["predicate"] == "ownedBy" and e["subject_id"] in others})
        shared.append({"resource": record["resource"], "others_relying": others[:25], "others_relying_count": len(others), "their_owners": owners[:25]})
    # standing weaknesses are context, not a cause: they are listed after every causal hypothesis whatever their number
    ranked = sorted(hypotheses.values(), key=lambda h: (h["kind"] == "known_weakness", -h["score"], h["kind"]))
    total = sum(h["score"] for h in ranked)
    for h in ranked:
        h["share"] = round(h["score"] / total, 4) if total else 0.0
    causal = [h for h in ranked if h["kind"] != "known_weakness"]
    lead = causal[0] if causal else None
    ambiguous = len(causal) > 1 and (causal[0]["score"] - causal[1]["score"]) / total < AMBIGUITY_MARGIN
    return {"service": service_id, "symptoms": symptoms, "scope_size": len(scope), "hypotheses": ranked, "leading": None if lead is None else lead["kind"],
            "ambiguous": ambiguous, "enough_evidence": lead is not None and lead["score"] >= MIN_SCORE, "resources_with_unknown_health": unknown_health,
            "structural_changes_considered": len(structural["findings"]), "graph_before": before.key, "graph_after": after.key,
            "shared_dependencies": {"items": shared,
                                    "note": "Other resources that reach an unhealthy dependency within four steps in the recorded graph. Reaching it is not failing "
                                            "with it: how each uses the dependency, and whether it has a fallback, is not recorded. Not a forecast."},
            "uncertainty": ["A hypothesis is ranked by recorded evidence. It is not an established cause.",
                            f"{unknown_health} resources in scope record no health this check recognizes; an unhealthy one among them would not be seen.",
                            "Alert streams are not read here; symptoms are those stated in the request."]}


def recommend(correlation: dict, view) -> dict:
    """A runbook, an escalation, a request for review, or nothing, for the leading hypothesis."""
    service = correlation["service"]
    owners = sorted({e["object_id"] for e in view.edges if e["predicate"] == "ownedBy" and e["subject_id"] == service})
    route = {"service_owners": owners, "note": None if owners else "no owner is recorded for the service; route to the on-call for the platform"}
    if not correlation["enough_evidence"]:
        return {"outcome": "abstain", "reason": "the records support no hypothesis; a person investigates", "route_to": route, "runbook": None}
    if correlation["ambiguous"]:
        first, second = [h["kind"] for h in correlation["hypotheses"] if h["kind"] != "known_weakness"][:2]
        return {"outcome": "review", "reason": f"{first} and {second} are too close to choose between; a person decides", "route_to": route, "runbook": None}
    kind = correlation["leading"]
    lead = next(h for h in correlation["hypotheses"] if h["kind"] == kind)
    if kind in ESCALATIONS:
        implicated = sorted({e["resource"] for e in lead["evidence"] if "resource" in e})
        their_owners = sorted({e["object_id"] for e in view.edges if e["predicate"] == "ownedBy" and e["subject_id"] in implicated})
        also = sorted({o for item in correlation.get("shared_dependencies", {}).get("items", []) if item["resource"] in implicated for o in item["their_owners"]}
                      - set(owners) - set(their_owners))
        return {"outcome": "escalate", "reason": ESCALATIONS[kind],
                "route_to": route | {"implicated_resources": implicated, "their_owners": their_owners, "owners_of_others_relying_on_them": also}, "runbook": None,
                "automation": "none: this kind of situation is never handed to a runbook"}
    if not [e for e in lead["evidence"] if "symptom" not in e]:
        # a symptom is what the caller said; a runbook's required evidence is something recorded
        return {"outcome": "abstain", "reason": f"only the stated symptom points to {kind}; no record supports it, so a person investigates", "route_to": route, "runbook": None}
    runbook = next((r for r in RUNBOOKS if kind in r["addresses"]), None)
    if runbook is None:
        return {"outcome": "abstain", "reason": f"no runbook addresses {kind}", "route_to": route, "runbook": None}
    targets = sorted({e["resource"] for e in lead["evidence"] if e.get("class") in runbook["allowed_targets"]})
    return {"outcome": "recommend", "reason": f"the leading hypothesis is {kind}", "route_to": route,
            "runbook": {"id": runbook["id"], "version": runbook["version"], "risk_class": runbook["risk_class"], "candidate_targets": targets,
                        "prerequisites_to_confirm": runbook["prerequisites"], "approval_class": runbook["approval_class"], "verification": runbook["verification"],
                        "rollback": runbook["rollback"], "execution": runbook["execution"]},
            "is_authorization": False}


def open_incident(db: Database, tenant: str, *, actor: str, now: str, service_id: str, started_at: str, symptoms: list[str], correlation: dict, recommendation: dict) -> dict:
    """Record the incident once. The same service, start and symptoms give the same incident; a burst of different
    incidents on one service is answered with a rate limit instead of a stream of recommendations."""
    now, started_at = norm_ts(now), norm_ts(started_at)
    incident_id = "inc_" + hashlib.sha256(f"{tenant}\x1f{service_id}\x1f{started_at}\x1f{','.join(sorted(symptoms))}".encode()).hexdigest()[:20]
    with db.transaction():
        known = db.one("SELECT * FROM incidents WHERE tenant_id = ? AND incident_id = ?", (tenant, incident_id))
        if known is not None:
            return _incident(known) | {"repeated": True}
        since = norm_ts((parse_ts(now) - timedelta(hours=1)).isoformat())
        recent = db.scalar("SELECT COUNT(*) FROM incidents WHERE tenant_id = ? AND service_id = ? AND created_at > ? AND outcome != 'rate_limited'", (tenant, service_id, since))
        if int(recent or 0) >= MAX_INCIDENTS_PER_SERVICE_PER_HOUR:
            recommendation = {"outcome": "rate_limited", "runbook": None, "route_to": recommendation.get("route_to"),
                              "reason": f"{recent} incidents were recorded for this service in the last hour; further recommendations are held back and a person takes over"}
        runbook = recommendation.get("runbook") or {}
        db.insert("incidents", {"tenant_id": tenant, "incident_id": incident_id, "service_id": service_id, "started_at": started_at, "created_at": now, "created_by": actor,
                                "outcome": recommendation["outcome"], "runbook_id": runbook.get("id"), "runbook_version": runbook.get("version"),
                                "document": json.dumps({"symptoms": symptoms, "correlation": correlation, "recommendation": recommendation}, sort_keys=True)})
    made = get(db, tenant, incident_id)
    assert made is not None
    return made | {"repeated": False}


def _incident(row: dict) -> dict:
    return {k: row[k] for k in ("incident_id", "service_id", "started_at", "created_at", "created_by", "outcome", "runbook_id", "runbook_version")} | json.loads(row["document"]) \
        | {"executes_nothing": True, "catalog_version": CATALOG_VERSION}


def get(db: Database, tenant: str, incident_id: str) -> dict | None:
    row = db.one("SELECT * FROM incidents WHERE tenant_id = ? AND incident_id = ?", (tenant, incident_id))
    return None if row is None else _incident(row)


def listing(db: Database, tenant: str) -> list[dict]:
    rows = db.query("SELECT incident_id, service_id, started_at, created_at, created_by, outcome, runbook_id, runbook_version FROM incidents WHERE tenant_id = ? "
                    "ORDER BY created_at DESC, incident_id", (tenant,))
    return [dict(r) for r in rows]
