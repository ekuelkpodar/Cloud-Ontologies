"""Application services shared by the HTTP API and the CLI. Every function takes the tenant from
the authenticated caller; none accepts a tenant chosen by request content."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from ucio.identity import opaque_id
from ucio.temporal import norm_ts, parse_ts
from ucio.vocab import family_of

from ..connectors.registry import coverage as mapper_coverage
from ..graph.projection import Projector
from ..graph.view import GraphView
from ..store import metrics
from ..store.db import Database
from ..store.history import History

TELEMETRY_ATTRS = {"ready_replicas", "available_replicas", "endpoints_ready", "endpoints_total", "current_replicas",
                   "desired_replicas", "phase", "ready", "status", "state", "observed_generation"}
DEPLOYMENT_ATTRS = {"generation", "spec_replicas", "image_digest", "resource_version", "instance_class", "instance_type",
                    "kubernetes_version", "version"}
TELEMETRY_PREDICATES = {"calls", "candidateDependsOn"}


class NotFound(LookupError):
    pass


class Conflict(RuntimeError):
    """The request conflicts with stored state (HTTP 409)."""


def canonical_json(doc) -> str:
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), default=str)


def sha256(doc) -> str:
    return "sha256:" + hashlib.sha256(canonical_json(doc).encode()).hexdigest()


# ---------------------------------------------------------------------------------- resources
def list_resources(db: Database, tenant: str, valid_at: str, known_at: str, *, provider: str | None = None,
                   cls: str | None = None, owner: str | None = None, evidence: str | None = None, q: str | None = None,
                   scope: str | None = None, limit: int = 50, offset: int = 0) -> dict:
    view = GraphView(db, tenant, valid_at, known_at)
    items = []
    for node in sorted(view.nodes.values(), key=lambda n: (n.provider, n.cls, n.label, n.id)):
        if not node.present:
            continue
        if provider and node.provider != provider or cls and node.cls != cls:
            continue
        if evidence and evidence not in {s["evidence_kind"] for s in node.sources}:
            continue
        if q and q.lower() not in node.label.lower() and q.lower() not in node.native_kind.lower():
            continue
        within = sorted({e["object_id"] for e in view.out_edges(node.id, "inScope")})
        if scope and scope not in within:
            continue
        own = view.owner(node.id)
        if owner and owner not in (own["status"], own["owner"]):
            continue
        items.append({**node.as_dict(), "owner": {"status": own["status"], "id": own["owner"], "label": own["label"]},
                      "scopes": [{"id": s, "label": view.label(s)} for s in within]})
    return {"valid_at": view.valid_at, "known_at": view.known_at, "total": len(items),
            "items": items[offset:offset + limit], "limit": limit, "offset": offset,
            "next_offset": offset + limit if offset + limit < len(items) else None}


def resource_detail(db: Database, tenant: str, resource_id: str, valid_at: str, known_at: str) -> dict:
    res = db.one("SELECT resource_id, provider, native_kind, canonical_class, scope, origin FROM resources WHERE tenant_id = ? AND resource_id = ?",
                 (tenant, resource_id))
    if res is None:  # also the answer for another tenant's id: existence is not disclosed
        raise NotFound("resource not found")
    view = GraphView(db, tenant, valid_at, known_at)
    requested, resource_id = resource_id, view.canonical(resource_id)   # an absorbed id resolves to the surviving record
    node = view.nodes.get(resource_id)
    members = [resource_id] + sorted(k for k, v in view.merged_into.items() if v == resource_id)
    history = [{"assertion_id": r["assertion_id"], "kind": r["kind"], "predicate": r["predicate"], "object": r["object_id"],
                "object_label": view.label(r["object_id"]) if r["object_id"] else None, "subject": r["subject_id"],
                "valid_from": r["valid_from"], "valid_to": r["valid_to"], "recorded_from": r["recorded_from"],
                "recorded_to": r["recorded_to"], "evidence_kind": r["evidence_kind"], "source": r["source"],
                "details": r["value"] if r["kind"] != "state" else None}
               for member in members for r in History(db).subject_history(tenant, member) if r["recorded_from"] <= view.known_at]
    series = [{"series_id": s["series_id"], "name": s["name"], "unit": s["unit"], "origin": s["origin"]}
              for s in metrics.list_series(db, tenant, resource_id)]
    reported: dict[str, str] = {}     # per source: when it last told us anything about this resource's own state, as known then
    for row in history:
        if row["kind"] == "state" and row["subject"] in members:
            reported[row["source"]] = max(reported.get(row["source"], ""), row["recorded_from"])
    freshness = [{"source": source, "last_reported_at": at,
                  "age_seconds": round((parse_ts(view.known_at) - parse_ts(at)).total_seconds(), 3),
                  "stale": (parse_ts(view.known_at) - parse_ts(at)).total_seconds() > SOURCE_STALE_AFTER_S}
                 for source, at in sorted(reported.items())]
    return {"valid_at": view.valid_at, "known_at": view.known_at,
            **({"merged": {"requested": requested, "resolved_to": resource_id, "members": members}} if len(members) > 1 else {}),
            "resource": node.as_dict() if node else {"id": resource_id, "class": res["canonical_class"], "family": family_of(res["canonical_class"]),
                                                     "provider": res["provider"],
                                                     "native_kind": res["native_kind"], "origin": res["origin"], "present": False,
                                                     "label": resource_id, "attributes": {}, "sources": []},
            "provenance": {"provider": res["provider"], "native_kind": res["native_kind"], "source_scope": res["scope"],
                           "origin": res["origin"], "native_id": "withheld (kept in authorized storage only)"},
            "owner": view.owner(resource_id),
            "relationships": {"outgoing": [view.edge_dict(e) for e in view.out_edges(resource_id)],
                              "incoming": [view.edge_dict(e) for e in view.in_edges(resource_id)]},
            "dependencies": [{**d, "provider_label": view.label(d["provider"]), "fallback_label": view.label(d["fallback"]) if d["fallback"] else None}
                             for d in view.dependencies(resource_id)] if node else [],
            "freshness": {"as_of": view.known_at, "stale_after_seconds": SOURCE_STALE_AFTER_S, "sources": freshness,
                          "note": "Age of the last report about this resource itself, at the knowledge time shown. "
                                  "Metric freshness and scan status are on the coverage page."},
            "metric_series": series, "history": history}


# ---------------------------------------------------------------------------------- assertions
def _event(db: Database, tenant: str, seq: int) -> dict | None:
    row = db.one("SELECT seq, source, event_id, operation, observed_at, received_at, correlation_id, causation_id, content_hash, envelope "
                 "FROM events WHERE tenant_id = ? AND seq = ?", (tenant, seq))
    if row:
        row["envelope"] = json.loads(row["envelope"])  # stored after allowlisting and redaction
    return row


def assertion_detail(db: Database, tenant: str, assertion_id: str, known_at: str | None = None) -> dict:
    history = History(db)
    versions = history.versions(tenant, assertion_id)
    if not versions:
        raise NotFound("assertion not found")
    head = versions[0]
    lineage = db.query("SELECT DISTINCT assertion_id, object_id, valid_from, valid_to, recorded_from, recorded_to, evidence_kind, source, event_seq "
                       "FROM assertions WHERE tenant_id = ? AND claim_key = ? ORDER BY recorded_from, valid_from", (tenant, head["claim_key"]))
    labels = GraphView(db, tenant, known_at or versions[-1]["recorded_from"], known_at or "9999-12-31T00:00:00Z")
    for row in lineage:
        row["object_label"] = labels.label(row["object_id"]) if row["object_id"] else None
    conflicts = db.query("SELECT * FROM conflicts WHERE tenant_id = ? AND (assertion_a = ? OR assertion_b = ?) ORDER BY id",
                         (tenant, assertion_id, assertion_id))
    superseded_at = [v["recorded_to"] for v in versions if v["recorded_to"] and v["valid_to"] is None]
    successors = [r for r in lineage if r["assertion_id"] != assertion_id and r["recorded_from"] >= head["recorded_from"]]
    explanation = []
    if superseded_at and successors:
        s = successors[0]
        explanation.append(
            f"Recorded at {head['recorded_from']} as valid from {head['valid_from']} with no end. At {superseded_at[0]} a correction "
            f"({s['source']}) arrived that is effective from {s['valid_from']}; this claim was trimmed to end there. "
            "Both the earlier belief and the corrected one stay queryable by knowledge time.")
    if head["valid_from"] < head["recorded_from"]:
        explanation.append(f"Learned late: effective {head['valid_from']}, recorded {head['recorded_from']}.")
    derivation = None
    if head["evidence_kind"] == "inferred":
        premises = head["value"].get("premises", [])
        derivation = {"rule": head["value"].get("rule"), "rule_version": head["value"].get("rule_version"), "premises": premises,
                      "premises_currently_believed": {p: bool(db.one("SELECT 1 AS x FROM assertions WHERE tenant_id = ? AND assertion_id = ? AND recorded_to IS NULL",
                                                                     (tenant, p))) for p in premises}}
    return {"assertion_id": assertion_id, "kind": head["kind"], "predicate": head["predicate"],
            "subject": head["subject_id"], "subject_label": labels.label(head["subject_id"]),
            "object": head["object_id"], "object_label": labels.label(head["object_id"]) if head["object_id"] else None,
            "evidence_kind": head["evidence_kind"], "origin": head["origin"], "source": head["source"], "confidence": head["confidence"],
            "details": head["value"],
            "versions": [{"valid_from": v["valid_from"], "valid_to": v["valid_to"], "recorded_from": v["recorded_from"],
                          "recorded_to": v["recorded_to"]} for v in versions],
            "evidence": _event(db, tenant, head["event_seq"]), "claim_lineage": lineage, "conflicts": conflicts,
            "derivation": derivation, "explanation": explanation}


def evidence_bundle(db: Database, tenant: str, assertion_ids: list[str], generated_at: str) -> dict:
    """Self-describing, hash-manifested export of the evidence behind assertions."""
    items = [assertion_detail(db, tenant, a) for a in assertion_ids]
    manifest = [{"assertion_id": i["assertion_id"], "digest": sha256(i)} for i in items]
    return {"contract": "ucio-evidence-bundle", "contract_version": "1.0.0", "tenant_ref": opaque_id("t", tenant), "generated_at": generated_at,
            "data_label": "synthetic" if all(i["origin"] == "synthetic" for i in items) else "contains real-origin data",
            "assertions": items, "manifest": manifest, "bundle_digest": sha256(manifest)}


# ---------------------------------------------------------------------------------- model validation status
def model_validation(db: Database, tenant: str, now: str) -> dict:
    """What is known about how well the models match anything: the twin's calibration statement and a rolling-origin
    evaluation of the demand forecasters on this tenant's stored history. Nothing here compares with a real system."""
    from ..twin import config as twin_config  # imported here: the twin modules import this one
    from ..twin import experiments
    from ..twin import forecast as fc
    cal = twin_config.reference_config()["calibration"]
    out: dict[str, Any] = {
        "twin": {"model_version": twin_config.MODEL_VERSION, "calibration_status": cal["status"], "calibration_evidence": cal["evidence"],
                 "valid_arrival_rate_rps": cal["valid_arrival_rate_rps"], "valid_api_pods": cal["valid_api_pods"],
                 "validated_against_a_real_system": False},
        "note": "Forecast scores are measured on stored history only. They say how well past demand was predicted, "
                "not how a change would behave, and nothing has been compared with a real system."}
    history = experiments.demand_history(db, tenant, {"as_of": now, "known_at": now}, 15.0)
    if not history.get("available"):
        out["forecast"] = {"available": False, "reason": "this tenant has no demand series to evaluate a forecaster on"}
        return out
    ev = fc.evaluate(history["values"], step_s=15.0)
    horizons = []
    for h in ev["horizons"]:
        by_model = {m["model"]: m for m in h["models"]}
        chosen, naive = by_model.get(h.get("selected")), by_model.get("last-value")
        defined = bool(chosen and naive and chosen["test"]["defined"] and naive["test"]["defined"])
        horizons.append({"horizon_s": h["horizon_s"], "selected_on_validation": h.get("selected"),
                         "test_wape": chosen["test"]["wape"] if defined and chosen else None,
                         "last_value_test_wape": naive["test"]["wape"] if defined and naive else None,
                         "beats_last_value": (chosen["test"]["wape"] < naive["test"]["wape"]) if defined and chosen and naive else None,
                         "interval_nominal": chosen["interval"]["nominal"] if chosen else None,
                         "interval_test_coverage": chosen["interval"]["test_coverage"] if chosen else None,
                         "test_points": chosen["test"]["n"] if chosen else 0})
    out["forecast"] = {"available": True, "model_revision": ev["model_revision"], "points": ev["points"], "origin": history.get("origin"),
                       "windows": ev["windows"], "horizons": horizons, "tree_model": ev["tree_model"]}
    return out


# ---------------------------------------------------------------------------------- desired versus observed
# Desired field → the observed attribute it is compared with. Only fields the plan mapper keeps are listed.
DESIRED_FIELDS = {"desired_replicas": "spec_replicas", "instance_class": "instance_class"}


def desired_vs_observed(db: Database, tenant: str, valid_at: str, known_at: str | None) -> dict:
    """Compare each reviewed desired configuration with the observed state of the resource it governs.

    Read-only: desired state is never written into observed state, and nothing is changed to make them agree.
    `drift` means the plan says nothing is to change, yet a compared field differs. `planned-change` means the plan
    itself announces the difference. A field that only one side has is reported as not comparable, never as a match."""
    view = GraphView(db, tenant, valid_at, known_at)
    rows: list[dict[str, Any]] = []
    governed: set[str] = set()
    for edge in sorted(view.edges, key=lambda e: e["assertion_id"]):
        if edge["predicate"] != "governedBy":
            continue
        desired, observed = view.nodes.get(edge["object_id"]), view.nodes.get(edge["subject_id"])
        if desired is None or observed is None or desired.cls != "DesiredConfiguration":
            continue
        governed.add(desired.id)
        fields = []
        for d_field, o_field in DESIRED_FIELDS.items():
            if d_field not in desired.attrs:
                continue
            want, have = desired.attrs[d_field], observed.attrs.get(o_field)
            fields.append({"field": o_field, "desired": want, "observed": have,
                           "status": "not-comparable" if have is None else "match" if want == have else "differs"})
        actions = list(desired.attrs.get("actions") or [])
        differs = any(f["status"] == "differs" for f in fields)
        comparable = any(f["status"] != "not-comparable" for f in fields)
        status = ("not-comparable" if not comparable else "in-sync" if not differs
                  else "drift" if set(actions) <= {"no-op"} else "planned-change")
        rows.append({"resource": observed.id, "resource_label": observed.label, "present": observed.present, "desired": desired.id,
                     "address": desired.attrs.get("address"), "plan_actions": actions, "status": status, "fields": fields,
                     "evidence": [edge["assertion_id"]], "reviewed_by": desired.attrs.get("reviewed_by")})
    unattached = sorted(n.attrs.get("address") or n.label for n in view.nodes.values()
                        if n.cls == "DesiredConfiguration" and n.id not in governed)
    order = {"drift": 0, "planned-change": 1, "not-comparable": 2, "in-sync": 3}
    rows.sort(key=lambda r: (order[str(r["status"])], str(r["resource_label"])))
    return {"valid_at": view.valid_at, "known_at": view.known_at, "snapshot_id": snapshot_id_of(view), "items": rows,
            "summary": {k: sum(1 for r in rows if r["status"] == k) for k in order},
            "desired_without_resource": unattached, "compared_fields": sorted(DESIRED_FIELDS.values()),
            "limitations": ["Only replica count and instance class are compared: the plan mapper keeps no other desired field.",
                            "Desired state comes from a reviewed, redacted plan export at its review time; a later plan is a new record.",
                            "A difference is reported, never repaired: nothing here changes a resource."]}


# ---------------------------------------------------------------------------------- conflict resolutions
RESOLUTIONS = ("prefer", "both-valid", "reopen")


def resolve_conflict(db: Database, tenant: str, conflict_id: int, *, decision: str, rationale: str, actor: str, now: str,
                     preferred_assertion: str | None = None) -> dict:
    """Record a decision about two conflicting statements. Neither statement is changed or withdrawn: history keeps
    both, and every decision is kept too. From `now` on the conflict is no longer listed as open (until reopened)."""
    row = db.one("SELECT * FROM conflicts WHERE tenant_id = ? AND id = ?", (tenant, conflict_id))
    if row is None:
        raise NotFound("conflict not found")
    if decision not in RESOLUTIONS:
        raise ValueError(f"decision must be one of {list(RESOLUTIONS)}")
    if not rationale.strip():
        raise ValueError("a rationale is required")
    if decision == "prefer" and preferred_assertion not in (row["assertion_a"], row["assertion_b"]):
        raise ValueError("preferred_assertion must be one of the two conflicting assertions")
    if decision != "prefer" and preferred_assertion is not None:
        raise ValueError("preferred_assertion is only given with the decision 'prefer'")
    if decision == "reopen" and row["resolved_at"] is None:
        raise Conflict("the conflict is already open")
    if decision != "reopen" and row["resolved_at"] is not None:
        raise Conflict("the conflict already has a decision; reopen it first")
    with db.transaction():
        db.insert("conflict_resolutions", {"tenant_id": tenant, "conflict_id": conflict_id, "decision": decision,
                                           "preferred_assertion": preferred_assertion, "rationale": rationale.strip(),
                                           "decided_by": actor, "decided_at": now})
        if decision == "reopen":
            db.execute("UPDATE conflicts SET resolution = NULL, resolved_by = NULL, resolved_at = NULL WHERE tenant_id = ? AND id = ?",
                       (tenant, conflict_id))
        else:
            summary = decision if decision != "prefer" else f"prefer {preferred_assertion}"
            db.execute("UPDATE conflicts SET resolution = ?, resolved_by = ?, resolved_at = ? WHERE tenant_id = ? AND id = ?",
                       (summary, actor, now, tenant, conflict_id))
    return conflict_detail(db, tenant, conflict_id)


def conflict_detail(db: Database, tenant: str, conflict_id: int) -> dict:
    row = db.one("SELECT id, assertion_a, assertion_b, reason, detected_at, resolution, resolved_by, resolved_at FROM conflicts "
                 "WHERE tenant_id = ? AND id = ?", (tenant, conflict_id))
    if row is None:
        raise NotFound("conflict not found")
    history = db.query("SELECT decision, preferred_assertion, rationale, decided_by, decided_at FROM conflict_resolutions "
                       "WHERE tenant_id = ? AND conflict_id = ? ORDER BY id", (tenant, conflict_id))
    return row | {"status": "open" if row["resolved_at"] is None else "decided", "decisions": history,
                  "note": "A decision does not change or withdraw either statement; both stay in the history."}


# ---------------------------------------------------------------------------------- snapshots and diff
def view_digest(view: GraphView) -> str:
    return sha256({"nodes": {n.id: [n.cls, n.attrs, n.present] for n in view.nodes.values()},
                   "edges": sorted([e["assertion_id"], e["valid_from"], e["valid_to"] or ""] for e in view.edges)})


def snapshot_id_of(view: GraphView) -> str:
    """The id a snapshot of this view has (content-addressed: tenant, both times and the graph digest). Nothing is
    stored; `POST /v1/snapshots` at the same times records the same id."""
    return opaque_id("s", view.tenant_id, view.valid_at, view.known_at, view_digest(view))


def create_snapshot(db: Database, tenant: str, *, name: str | None, as_of: str, known_at: str, now: str) -> dict:
    view = GraphView(db, tenant, as_of, known_at)
    digest = view_digest(view)
    snapshot_id = snapshot_id_of(view)
    head = db.scalar("SELECT MAX(seq) FROM events WHERE tenant_id = ? AND received_at <= ?", (tenant, view.known_at)) or 0
    if db.one("SELECT 1 AS x FROM snapshots WHERE tenant_id = ? AND snapshot_id = ?", (tenant, snapshot_id)) is None:
        db.insert("snapshots", {"snapshot_id": snapshot_id, "tenant_id": tenant, "name": name, "as_of": view.valid_at,
                                "known_at": view.known_at, "head_seq": head, "digest": digest, "created_at": now})
    return get_snapshot(db, tenant, snapshot_id)


def get_snapshot(db: Database, tenant: str, snapshot_id: str) -> dict:
    row = db.one("SELECT snapshot_id, name, as_of, known_at, head_seq, digest, created_at FROM snapshots WHERE tenant_id = ? AND snapshot_id = ?",
                 (tenant, snapshot_id))
    if row is None:
        raise NotFound("snapshot not found")
    return row


def list_snapshots(db: Database, tenant: str) -> list[dict]:
    return db.query("SELECT snapshot_id, name, as_of, known_at, head_seq, digest, created_at FROM snapshots WHERE tenant_id = ? ORDER BY created_at, snapshot_id",
                    (tenant,))


def _classify_node(before: dict, after: dict) -> tuple[str, list[str]]:
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    if any(k in DEPLOYMENT_ATTRS for k in changed):
        return "deployment", changed
    if changed and all(k in TELEMETRY_ATTRS for k in changed):
        return "telemetry", changed
    return "other", changed


def diff(db: Database, tenant: str, a: tuple[str, str], b: tuple[str, str]) -> dict:
    """Changes from point a=(valid, known) to b=(valid, known), each with a reason category."""
    va, vb = GraphView(db, tenant, *a), GraphView(db, tenant, *b)
    changes: list[dict] = []

    def late(row_recorded_from: str, row_valid_from: str) -> bool:
        # learned after the first snapshot's knowledge time about something effective at or before its valid time
        return row_recorded_from > va.known_at and row_valid_from <= va.valid_at

    present_a = {i for i, n in va.nodes.items() if n.present}
    present_b = {i for i, n in vb.nodes.items() if n.present}
    for nid in sorted(present_b - present_a):
        n = vb.nodes[nid]
        is_late = any(late(s["recorded_from"], s["valid_from"]) for s in n.sources)
        changes.append({"change": "added", "what": "resource", "id": nid, "label": n.label, "class": n.cls,
                        "reason": "late-correction" if is_late else "deployment"})
    for nid in sorted(present_a - present_b):
        n = va.nodes[nid]
        changes.append({"change": "removed", "what": "resource", "id": nid, "label": n.label, "class": n.cls, "reason": "deployment"})
    for nid in sorted(present_a & present_b):
        before, after = va.nodes[nid].attrs, vb.nodes[nid].attrs
        if before != after:
            reason, fields = _classify_node(before, after)
            changes.append({"change": "updated", "what": "resource", "id": nid, "label": vb.nodes[nid].label, "class": vb.nodes[nid].cls,
                            "reason": reason, "fields": {f: {"from": before.get(f), "to": after.get(f)} for f in fields}})
    key = lambda e: (e["claim_key"], e["object_id"], canonical_json(e["value"]))  # noqa: E731
    edges_a, edges_b = {key(e): e for e in va.edges}, {key(e): e for e in vb.edges}
    for k in sorted(set(edges_b) - set(edges_a)):
        e = edges_b[k]
        reason = "late-correction" if late(e["recorded_from"], e["valid_from"]) else ("telemetry" if e["predicate"] in TELEMETRY_PREDICATES else "declared-change")
        changes.append({"change": "added", "what": "relationship", "reason": reason, **vb.edge_dict(e)})
    for k in sorted(set(edges_a) - set(edges_b)):
        e = edges_a[k]
        superseded = e["recorded_to"] is not None and e["recorded_to"] <= vb.known_at and e["valid_from"] <= va.valid_at \
            and (e["valid_to"] is None or e["valid_to"] > va.valid_at) and va.valid_at == vb.valid_at
        replaced_late = any(x["claim_key"] == e["claim_key"] and late(x["recorded_from"], x["valid_from"]) for x in vb.edges)
        reason = "late-correction" if superseded or replaced_late else ("telemetry" if e["predicate"] in TELEMETRY_PREDICATES else "declared-change")
        changes.append({"change": "removed", "what": "relationship", "reason": reason, **va.edge_dict(e)})
    summary: dict[str, int] = {}
    for c in changes:
        summary[c["reason"]] = summary.get(c["reason"], 0) + 1
    return {"from": {"valid_at": va.valid_at, "known_at": va.known_at, "snapshot_id": snapshot_id_of(va)},
            "to": {"valid_at": vb.valid_at, "known_at": vb.known_at, "snapshot_id": snapshot_id_of(vb)},
            "summary": summary, "changes": changes,
            "limitations": ["Reason categories are rule-based: deployment = configuration fields changed or a resource appeared/disappeared; "
                            "telemetry = only runtime-status fields or trace-derived edges changed; late-correction = learned after the first "
                            "snapshot's knowledge time about a fact effective at or before its valid time."]}


def name_reuse(db: Database, tenant: str) -> list[dict]:
    """Names that one resource held and, after that resource ended, a different resource of the same kind and scope took.
    The two are different resources (their identities differ); this only reports that the name cannot tell them apart.
    Read from what is believed now, over all valid time."""
    rows = db.query("SELECT a.subject_id, a.value, a.valid_from, a.valid_to, r.native_kind, r.scope, r.canonical_class FROM assertions a "
                    "JOIN resources r ON r.tenant_id = a.tenant_id AND r.resource_id = a.subject_id "
                    "WHERE a.tenant_id = ? AND a.kind = 'state' AND a.recorded_to IS NULL ORDER BY a.valid_from, a.row_id", (tenant,))
    lives: dict[tuple, dict[str, dict]] = {}
    for row in rows:
        value = json.loads(row["value"])
        name = value.get("display_name") or value.get("name")
        if not isinstance(name, str) or not name:
            continue
        key = (row["native_kind"], row["scope"], str(value.get("namespace") or ""), name)
        life = lives.setdefault(key, {}).setdefault(row["subject_id"], {"first": row["valid_from"], "last": row["valid_to"], "class": row["canonical_class"]})
        life["first"] = min(life["first"], row["valid_from"])
        life["last"] = None if life["last"] is None or row["valid_to"] is None else max(life["last"], row["valid_to"])
    out = []
    for (native_kind, _scope, namespace, name), holders in sorted(lives.items()):
        ordered = sorted(holders.items(), key=lambda kv: kv[1]["first"])
        for (earlier_id, earlier), (later_id, later) in zip(ordered, ordered[1:], strict=False):
            if earlier["last"] is not None and earlier["last"] <= later["first"]:
                out.append({"name": name, "native_kind": native_kind, "class": later["class"], "namespace": namespace or None,
                            "earlier": earlier_id, "earlier_ended_at": earlier["last"], "later": later_id, "later_began_at": later["first"],
                            "note": "Two different resources have had this name; a name is never used to join them."})
    return out


LIST_MAX = 200


def page(rows: list, limit: int, offset: int) -> dict:
    """One bounded page of a list that is small enough to read whole from the store, with the total so a client can go on."""
    return {"items": rows[offset:offset + limit], "total": len(rows), "limit": limit, "offset": offset}


# ---------------------------------------------------------------------------------- coverage and quality
SOURCE_STALE_AFTER_S = 4 * 3600     # default: no source declares its scan interval, so one threshold is used for all


def quality(db: Database, tenant: str, now: str, clock) -> dict:
    now = norm_ts(now)
    scans = db.query("SELECT source, scope, native_kind, scan_id, status, started_at, finished_at, last_complete_at, records, detail "
                     "FROM source_coverage WHERE tenant_id = ? ORDER BY source, native_kind", (tenant,))
    quarantine = db.query("SELECT source, stage, reason, COUNT(*) AS count, MAX(received_at) AS last_at FROM quarantine WHERE tenant_id = ? "
                          "GROUP BY source, stage, reason ORDER BY source, reason", (tenant,))
    conflicts = db.query("SELECT id, claim_key, assertion_a, assertion_b, reason, detected_at, resolution, resolved_by, resolved_at "
                         "FROM conflicts WHERE tenant_id = ? ORDER BY id", (tenant,))
    for scan in scans:      # an inventory source that has not finished a scan recently describes the past, not the present
        last = scan["last_complete_at"]
        scan["age_seconds"] = round((parse_ts(now) - parse_ts(last)).total_seconds(), 3) if last else None
        scan["stale"] = last is None or scan["age_seconds"] > SOURCE_STALE_AFTER_S
    view = GraphView(db, tenant, now)
    for c in conflicts:
        subject = c.pop("claim_key").split("|")[0]
        c["subject"], c["subject_label"] = subject, view.label(subject)
    return {
        "as_of": now, "sources": scans, "source_stale_after_seconds": SOURCE_STALE_AFTER_S,
        "stale_sources": sorted({f"{r['source']} / {r['native_kind']}" for r in scans if r["stale"]}),
        "source_summary": {s: sum(1 for r in scans if r["status"] == s) for s in sorted({r["status"] for r in scans})},
        "unmapped_kinds": db.query("SELECT source, native_kind, seen, last_seen_at FROM unmapped_kinds WHERE tenant_id = ? ORDER BY source, native_kind", (tenant,)),
        "quarantine": quarantine, "conflicts": conflicts,
        "event_id_conflicts": db.scalar("SELECT COUNT(*) FROM event_conflicts WHERE tenant_id = ?", (tenant,)),
        "unresolved_references": view.unresolved,
        "name_reuse": name_reuse(db, tenant),
        "metric_freshness": [{"series_id": f["series_id"], "resource_id": f["resource_id"], "resource_label": view.label(f["resource_id"]),
                              "name": f["name"], "unit": f["unit"], "last_point_at": f["last_point_at"], "age_seconds": f["age_seconds"],
                              "stale": f["stale"]} for f in metrics.freshness(db, tenant, now)],
        "projection": Projector(db, clock).lag() | {"consistent": Projector(db, clock).verify()["consistent"]},
        "model_validation": model_validation(db, tenant, now),
        "mapper_coverage": mapper_coverage(),
        "live_connectors": {"status": "none", "note": "No live connector exists in this release; all sources are recorded synthetic fixtures."},
        "counts": History(db).counts(tenant),
        "events_by_source": db.query("SELECT source, COUNT(*) AS events, MIN(received_at) AS first_at, MAX(received_at) AS last_at FROM events "
                                     "WHERE tenant_id = ? GROUP BY source ORDER BY source", (tenant,)),
    }
