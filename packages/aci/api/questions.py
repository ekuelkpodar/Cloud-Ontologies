"""Competency questions (brief §7) as executable application functions over the store.

Every answer carries its time scope, the evidence (assertion) ids it rests on, a statement of
uncertainty and its limitations. CQ14–CQ17 live with the twin, optimizer and governance code and
are registered here by `register`.
"""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any

from ucio.query import packaged_query, select
from ucio.temporal import add_seconds, norm_ts
from ucio.vocab import load_vocabulary

from ..graph.view import GraphView
from ..ingestion.envelope import Ref
from ..store import metrics
from ..store.db import Database
from ..store.history import History
from . import service

QUESTIONS: dict[int, tuple[str, Callable]] = {}


def register(number: int, text: str):
    def wrap(fn):
        QUESTIONS[number] = (text, fn)
        return fn
    return wrap


def answer(db: Database, tenant: str, number: int, *, now: str, **params) -> dict:
    if number not in QUESTIONS:
        raise service.NotFound(f"competency question {number} is not available")
    text, fn = QUESTIONS[number]
    out = fn(db, tenant, now=norm_ts(now), **params)
    return {"question_id": f"CQ{number}", "question": text, **out}


def _result(answer, view: GraphView | None, evidence, uncertainty: str, limitations: list[str], **extra) -> dict:
    scope = {"valid_at": view.valid_at, "known_at": view.known_at} if view else \
        {k: extra[k] for k in ("valid_at", "known_at") if extra.get(k)}     # questions pinned to a snapshot report its times
    # The id of the graph state the answer was computed on. Content-addressed, so the same times and the same history
    # always give the same id; null when the answer does not rest on one graph state (a diff, or reviewed vocabulary).
    snapshot = {"snapshot_id": service.snapshot_id_of(view) if view else None}
    return {"answer": answer, "time_scope": scope, **snapshot, "evidence": sorted(set(evidence)), "uncertainty": uncertainty,
            "limitations": limitations, **extra}


def _catalog(tenant: str, kind: str, name: str) -> str:
    return Ref(provider="catalog", native_kind=f"catalog/{kind}", native_id=name).resource_id(tenant)


def _service(db: Database, tenant: str, service_id: str | None) -> str:
    """Default subject of the demo questions: the booking API of the caller's tenant (by identity, not by name)."""
    return service_id or _catalog(tenant, "Microservice", "booking-api")


@register(1, "Which deployed VMs belong to the demo tenant across all four clouds? Exclude offerings and other tenants.")
def cq1(db, tenant, *, now, valid_at=None, known_at=None):
    view = GraphView(db, tenant, valid_at or now, known_at or now)
    vms = [n for n in view.nodes.values() if n.cls == "VirtualMachine" and n.present]
    rows: list[dict[str, Any]] = [{"id": n.id, "provider": n.provider, "label": n.label, "native_kind": n.native_kind, "offering": n.attrs.get("offering")}
            for n in sorted(vms, key=lambda n: (n.provider, n.id))]
    return _result({"count": len(rows), "by_provider": {p: sum(1 for r in rows if r["provider"] == p) for p in sorted({r["provider"] for r in rows})},
                    "virtual_machines": rows}, view, [s["assertion_id"] for n in vms for s in n.sources],
                   "Complete only for scopes whose last scan completed; see coverage.",
                   ["Offerings (provider products) are vocabulary individuals, never inventory rows.",
                    "Kubernetes nodes are VirtualHost, not VirtualMachine."])


@register(2, "Which business capability does the booking API support, who owned it at 10:15, and when did we learn that?")
def cq2(db, tenant, *, now, service_id=None, valid_at=None, known_at=None):
    sid = _service(db, tenant, service_id)
    view = GraphView(db, tenant, valid_at or now, known_at or now)
    supports = view.out_edges(sid, "supports")
    owner = view.owner(sid)
    claim = owner["assertions"][0] if owner["assertions"] else None
    ans = {"service": view.label(sid),
           "capabilities": sorted({view.label(e["object_id"]) for e in supports}),
           "owner_status": owner["status"], "owner": owner["label"],
           "owner_effective_from": claim["valid_from"] if claim else None,
           "learned_at": claim["recorded_from"] if claim else None,
           "learned_late": bool(claim and claim["recorded_from"] > claim["valid_from"])}
    return _result(ans, view, [e["assertion_id"] for e in supports] + [a["assertion_id"] for a in owner["assertions"]],
                   "Declared catalog evidence; no confidence score is attached to ownership claims.",
                   ["The answer depends on both times: ask with an earlier known_at to see what was believed then."])


@register(3, "Which workloads used the orders database in the last 15 minutes? Show observed calls separately from declared requirements.")
def cq3(db, tenant, *, now, resource_id=None, window_seconds=900, at=None):
    end = norm_ts(at) if at else now
    start = add_seconds(end, -float(window_seconds))
    view = GraphView(db, tenant, end, now)
    target = resource_id or Ref(provider="aws", native_kind="AWS::RDS::DBInstance", native_id="db-ORDERS0000000000000000001",
                                partition="aws", scope="111111111111/us-east-1").resource_id(tenant)
    calls = History(db).overlapping(tenant, start, end, now, predicate="calls", object_id=target)
    declared = view.in_edges(target, "dependsOn")
    last_window_end = db.scalar("SELECT MAX(valid_to) FROM assertions WHERE tenant_id = ? AND predicate = 'calls' AND recorded_from <= ?", (tenant, now))
    ans = {"target": view.label(target), "window": {"start": start, "end": end},
           "observed_callers": [{"workload": view.label(c["subject_id"]), "id": c["subject_id"], "span_count": c["value"].get("span_count"),
                                 "error_count": c["value"].get("error_count"), "sample_coverage": c["value"].get("sample_coverage"),
                                 "window": [c["valid_from"], c["valid_to"]]} for c in calls],
           "declared_consumers": sorted({(view.label(e["subject_id"]), e["value"].get("strength"), e["value"].get("condition"), e["source"]) for e in declared}),
           "trace_coverage_until": last_window_end}
    limits = ["Traces are sampled: absence of an observed call is not absence of use.",
              "An observed call is never promoted to a dependency."]
    if not calls and (last_window_end is None or last_window_end <= start):
        limits.insert(0, f"No trace data covers this window (trace coverage ends {last_window_end}); the empty list means 'not observed', not 'not used'.")
    return _result(ans, view, [c["assertion_id"] for c in calls] + [e["assertion_id"] for e in declared],
                   "Observed counts are sampled span counts, not request totals.", limits)


@register(4, "Which services have no owner evidence? Distinguish missing coverage from an explicitly unassigned record.")
def cq4(db, tenant, *, now, valid_at=None, known_at=None):
    view = GraphView(db, tenant, valid_at or now, known_at or now)
    unknown, unassigned, evidence = [], [], []
    for n in view.find(cls="Microservice"):
        owner = view.owner(n.id)
        if owner["status"] == "unknown":
            unknown.append({"id": n.id, "label": n.label})
        elif owner["status"] == "explicitly-unassigned":
            unassigned.append({"id": n.id, "label": n.label})
            evidence += [a["assertion_id"] for a in owner["assertions"]]
    return _result({"no_owner_record": unknown, "explicitly_unassigned": unassigned}, view, evidence,
                   "'No owner record' reflects catalog coverage, not a fact about the organization.",
                   ["Only logical services (Microservice) are checked."])


@register(5, "Which cache can fail without stopping booking? Return the fallback and its capacity condition.")
def cq5(db, tenant, *, now, service_id=None, function="accept-booking"):
    sid = _service(db, tenant, service_id)
    view = GraphView(db, tenant, now)
    rows, evidence = [], []
    for dep in view.dependencies(sid, function):
        node = view.nodes.get(dep["provider"])
        if node is None or node.cls != "CacheService":
            continue
        state = view.evaluate(sid, function, {dep["provider"]})
        rows.append({"cache": node.label, "id": node.id, "strength": dep["strength"], "booking_state_if_unavailable": state["state"],
                     "can_fail_without_stopping": state["state"] != "Unavailable", "fallback": view.label(dep["fallback"]) if dep["fallback"] else None,
                     "capacity_condition": dep["capacity_condition"], "capacity_condition_verified": False, "why": state["reasons"]})
        evidence += dep["assertions"]
    return _result(rows, view, evidence, "Structural answer from declared dependencies; the capacity condition needs the twin (CQ14).",
                   ["'Degraded' means the function continues only if the fallback has capacity; that is not established by the graph."])


@register(6, "Which consumer still works when one of two ready replicas is unavailable? What changes if both share a failure domain?")
def cq6(db, tenant, *, now):
    view = GraphView(db, tenant, now)
    rows, evidence = [], []
    for group in [n for n in view.nodes.values() if n.cls in ("RedundancyGroup", "DependencyGroup") and n.present]:
        members = sorted({e["object_id"] for e in view.out_edges(group.id, "member")})
        domains = {m: view.nodes[m].attrs.get("zone") for m in members if m in view.nodes}
        for dep in view.in_edges(group.id, "dependsOn"):
            consumer, function = dep["subject_id"], dep["value"].get("condition")
            one_down = view.evaluate(consumer, function, {members[0]})["state"] if members else "ImpactUnknown"
            all_down = view.evaluate(consumer, function, set(members))["state"]
            shared = len(set(domains.values())) == 1 and None not in domains.values()
            rows.append({"consumer": view.label(consumer), "group": group.label, "mode": group.attrs.get("mode"),
                         "members": [{"label": view.label(m), "failure_domain": domains.get(m)} for m in members],
                         "state_with_one_member_unavailable": one_down,
                         "members_share_a_failure_domain": shared if None not in domains.values() else None,
                         "state_if_a_shared_domain_fails": all_down,
                         "explanation": ("Members are in different failure domains: one domain failing leaves a member available."
                                         if not shared else "Members share one failure domain: its failure removes every member at once.")})
            evidence.append(dep["assertion_id"])
    return _result(rows, view, evidence, "Failure domain is the observed availability zone; an unknown zone is reported as null, not assumed independent.",
                   ["Readiness of each replica is taken from the what-if set, not from live health."])


@register(7, "What changed between two snapshots? Separate deployments, telemetry fluctuations and late corrections.")
def cq7(db, tenant, *, now, from_valid=None, from_known=None, to_valid=None, to_known=None):
    a = (from_valid or add_seconds(now, -1500), from_known or from_valid or add_seconds(now, -1200))
    b = (to_valid or now, to_known or now)
    d = service.diff(db, tenant, a, b)
    out = {k: [c for c in d["changes"] if c["reason"] == k] for k in ("deployment", "telemetry", "late-correction", "declared-change", "other")}
    brief = {k: [{"change": c["change"], "what": c["what"], "label": c.get("label") or f"{c.get('subject_label')} —{c.get('predicate')}→ {c.get('object_label')}",
                  "fields": c.get("fields")} for c in v] for k, v in out.items()}
    return {"answer": {"summary": d["summary"], **brief}, "time_scope": {"from": d["from"], "to": d["to"]},
            "snapshot_id": d["to"]["snapshot_id"],      # the later of the two compared states; both ids are in time_scope
            "evidence": sorted({c["assertion_id"] for c in d["changes"] if c.get("assertion_id")}),
            "uncertainty": "Categories are rule-based, not learned.", "limitations": d["limitations"]}


@register(8, "Which resources lack fresh measurements for decision-making?")
def cq8(db, tenant, *, now, service_id=None, stale_after_seconds=300):
    sid = _service(db, tenant, service_id)
    view = GraphView(db, tenant, now)
    needed = {sid} | {d["provider"] for d in view.dependencies(sid)}
    fresh = metrics.freshness(db, tenant, now, float(stale_after_seconds))
    by_resource: dict[str, list[dict]] = {}
    for f in fresh:
        by_resource.setdefault(f["resource_id"], []).append(f)
    rows = []
    for rid in sorted(needed, key=lambda r: view.label(r) or ""):
        series = by_resource.get(rid, [])
        if not series:
            rows.append({"resource": view.label(rid), "id": rid, "problem": "no measurement series", "age_seconds": None})
        for f in series:
            if f["stale"]:
                rows.append({"resource": view.label(rid), "id": rid, "problem": f"stale series {f['name']}", "last_point_at": f["last_point_at"],
                             "age_seconds": f["age_seconds"]})
    return _result({"decision_scope": view.label(sid), "stale_after_seconds": stale_after_seconds, "lacking": rows}, view, [],
                   "Freshness is measured against the injected clock.", ["Decision scope = the service and its declared dependencies."])


@register(9, "Which inferred edges would disappear if a source expires?")
def cq9(db, tenant, *, now, source="fixture.otel"):
    rows = db.query("SELECT DISTINCT assertion_id, subject_id, predicate, object_id, value, valid_from, valid_to FROM assertions "
                    "WHERE tenant_id = ? AND evidence_kind = 'inferred' AND recorded_to IS NULL AND recorded_from <= ?", (tenant, now))
    view = GraphView(db, tenant, now)
    import json
    out, evidence = [], []
    for r in rows:
        premises = json.loads(r["value"]).get("premises", [])
        sources = {db.scalar("SELECT source FROM assertions WHERE tenant_id = ? AND assertion_id = ?", (tenant, p)) for p in premises}
        if source in sources:
            out.append({"assertion_id": r["assertion_id"], "edge": f"{view.label(r['subject_id'])} —{r['predicate']}→ {view.label(r['object_id'])}",
                        "premises": premises, "valid": [r["valid_from"], r["valid_to"]], "all_premises_from_source": sources == {source}})
            evidence += [r["assertion_id"], *premises]
    return _result({"source": source, "would_disappear": out}, view, evidence, "Exact: derived from stored premises.",
                   ["Only rule-derived instance edges are considered; declared and observed claims are unaffected."])


@register(10, "Which provider products have comparable functions but incompatible assumptions for this workload?")
def cq10(db, tenant, *, now):
    rows = select(load_vocabulary(), packaged_query("cq10-comparable-products"))
    pairs: dict[tuple[str, str], dict] = {}
    for r in rows:
        key = (r["productLabel"], r["otherLabel"])
        entry = pairs.setdefault(key, {"product": r["productLabel"], "comparable_to": r["otherLabel"], "assumptions": set(), "other_assumptions": set()})
        if r.get("assumption"):
            entry["assumptions"].add(r["assumption"])
        if r.get("otherAssumption"):
            entry["other_assumptions"].add(r["otherAssumption"])
    out = [{**v, "assumptions": sorted(v["assumptions"]), "other_assumptions": sorted(v["other_assumptions"])} for _, v in sorted(pairs.items())]
    return _result(out, None, [], "Reviewed vocabulary statements, provisional until re-verified against provider documentation.",
                   ["'Comparable' never means interchangeable; no cross-provider equivalence is asserted."])


@register(11, "Which billing lines can be allocated once to booking? Preserve unallocated spend and currency.")
def cq11(db, tenant, *, now, service_id=None):
    sid = _service(db, tenant, service_id)
    view = GraphView(db, tenant, now)
    mine = {d["provider"] for d in view.dependencies(sid)}
    allocated, shared, unallocated, evidence = [], [], [], []
    totals: dict[str, dict[str, Decimal]] = {"allocated_to_service": {}, "shared_not_allocated": {}, "unallocated": {}}

    def add(bucket: str, charge):
        cur = charge.attrs["billing_currency"]
        totals[bucket][cur] = totals[bucket].get(cur, Decimal("0")) + Decimal(charge.attrs["billed_cost"])

    for charge in view.find(cls="Charge"):
        line = {"charge": charge.id, "billed_cost": charge.attrs["billed_cost"], "currency": charge.attrs["billing_currency"],
                "service_name": charge.attrs.get("service_name")}
        links = view.out_edges(charge.id, "attributedTo")
        if not links:
            unallocated.append(line)
            add("unallocated", charge)
            continue
        target = links[0]["object_id"]
        consumers = sorted({e["subject_id"] for e in view.in_edges(target, "dependsOn")})
        line |= {"resource": view.label(target), "declared_consumers": [view.label(c) for c in consumers]}
        if target in mine and consumers == [sid]:
            allocated.append(line)
            add("allocated_to_service", charge)
            evidence.append(links[0]["assertion_id"])
        else:
            line["why_not"] = "resource has several declared consumers" if len(consumers) > 1 else "resource is not a declared dependency of this service"
            shared.append(line)
            add("shared_not_allocated", charge)
    return _result({"service": view.label(sid), "allocated_once": allocated, "shared_not_allocated": shared, "unallocated": unallocated,
                    "totals_by_currency": {k: {c: str(v) for c, v in sorted(t.items())} for k, t in totals.items()}}, view, evidence,
                   "Billed amounts are synthetic fixture values.",
                   ["Currencies are never summed together or converted.", "A charge is allocated to the service only when its resource has exactly one declared consumer.",
                    "Rejected billing rows (e.g. missing currency) are in the quarantine report, not in these totals."])


@register(12, "Which recovery target has a recent successful restore test? Configuration alone is insufficient.")
def cq12(db, tenant, *, now, max_age_days=30):
    view = GraphView(db, tenant, now)
    cutoff = add_seconds(now, -86400.0 * float(max_age_days))
    targets: dict[str, dict] = {}
    evidence = []
    for b in view.find(cls="Backup"):
        for e in view.out_edges(b.id, "snapshotOf"):
            targets.setdefault(e["object_id"], {"backups": [], "tests": []})["backups"].append(b.label)
    for t in view.find(cls="RestoreTest"):
        for e in view.out_edges(t.id, "restoreTestOf"):
            when = t.sources[0]["valid_from"]
            targets.setdefault(e["object_id"], {"backups": [], "tests": []})["tests"].append(
                {"outcome": t.attrs.get("outcome"), "at": when, "duration_seconds": t.attrs.get("duration_seconds"),
                 "rto_target_seconds": t.attrs.get("rto_target_seconds"), "recent": when >= cutoff})
            evidence.append(e["assertion_id"])
    rows = []
    for rid, info in sorted(targets.items(), key=lambda kv: view.label(kv[0]) or ""):
        ok = [t for t in info["tests"] if t["outcome"] == "succeeded" and t["recent"]]
        status = "restore-tested" if ok else ("restore test failed" if info["tests"] else "backup configured, never restore-tested")
        rows.append({"target": view.label(rid), "id": rid, "status": status, "backups": info["backups"], "restore_tests": info["tests"]})
    return _result({"max_age_days": max_age_days, "targets": rows, "restore_tested": [r["target"] for r in rows if r["status"] == "restore-tested"]},
                   view, evidence, "A test result says the restore worked once under test conditions.",
                   ["A configured backup without a successful restore test is not counted as recoverable."])


@register(13, "Which evidence supports a control assessment, and which requirements await review?")
def cq13(db, tenant, *, now):
    view = GraphView(db, tenant, now)
    rows, awaiting, evidence = [], [], []
    for a in view.find(cls="Assessment"):
        supports = view.out_edges(a.id, "supportedByEvidence")
        reqs = view.out_edges(a.id, "mapsToRequirement")
        rows.append({"assessment": a.id, "scope": a.attrs.get("assessed_scope"), "result": a.attrs.get("result"),
                     "review_status": a.attrs.get("review_status"),
                     "controls": [view.label(e["object_id"]) for e in view.out_edges(a.id, "assesses")],
                     "evidence": [{"id": e["object_id"], "reference": view.nodes[e["object_id"]].attrs.get("reference")} for e in supports],
                     "has_evidence": bool(supports), "requirements": [view.label(e["object_id"]) for e in reqs]})
        if a.attrs.get("review_status") == "awaiting-review":
            awaiting += [{"requirement": view.label(e["object_id"]), "assessment": a.id, "evidence_attached": bool(supports)} for e in reqs]
        evidence += [e["assertion_id"] for e in supports + reqs]
    return _result({"assessments": rows, "requirements_awaiting_review": awaiting}, view, evidence,
                   "Assessments are records awaiting human review; nothing here is a compliance determination.",
                   ["An assessment without attached evidence is listed with has_evidence=false and result 'unknown'."])


@register(14, "What is the estimated effect of a demand burst on queue age and P95 latency?")
def cq14(db, tenant, *, now, burst_rps=140.0, burst_seconds=600.0, seed=1):
    from ..twin import config as twin_config
    from ..twin import scenario
    from ..twin.des import simulate
    from ..twin.fluid import run_fluid
    burst_rps, burst_seconds = float(burst_rps), float(burst_seconds)
    if not (0 <= burst_rps <= 2000) or not (1 <= burst_seconds <= 3600):
        raise ValueError("burst_rps must be in [0, 2000] and burst_seconds in [1, 3600]")
    base, facts = scenario.base_config(db, tenant, {"as_of": now, "known_at": now})
    quiet = base["workload"]["segments"][0]["rate_rps"]
    steady = twin_config.apply_overrides(base, {"workload.segments": [{"start_s": 0, "rate_rps": quiet}],
                                                "workload.duration_s": 300 + burst_seconds + 300})
    burst = twin_config.apply_overrides(steady, {"workload.segments": [
        {"start_s": 0, "rate_rps": quiet}, {"start_s": 300, "rate_rps": burst_rps}, {"start_s": 300 + burst_seconds, "rate_rps": quiet}]})
    runs = {}
    for name, cfg in (("no_burst", steady), ("burst", burst)):
        sim, fluid = simulate(cfg, seed=int(seed)), run_fluid(cfg)
        m = sim["metrics"]
        runs[name] = {"p95_ms": m["latency_ms"]["p95"], "p50_ms": m["latency_ms"]["p50"], "failed_request_fraction": m["failed_request_fraction"],
                      "max_confirmation_queue_age_s": m["max_confirmation_queue_age_s"], "time_outside_slo_s": m["time_outside_slo_s"],
                      "accept_slo_met": m["accept_slo_met"], "confirmation_slo_met": m["confirmation_slo_met"],
                      "fluid_max_api_backlog": fluid["max_backlog"], "fluid_max_api_wait_s": fluid["max_wait_s"],
                      "outside_calibrated_range": sim["outside_calibrated_range"], "config_digest": sim["config_digest"]}
    evidence = sorted({a for f in facts["facts"].values() for a in f["evidence"]})
    return _result({"ready_pods": base["api"]["ready_pods"], "burst_rps": burst_rps, "burst_seconds": burst_seconds, "seed": int(seed),
                    "estimate": runs, "graph_inputs": {k: v["value"] for k, v in facts["facts"].items()},
                    "missing_graph_inputs": facts["missing"], "data_label": "synthetic simulation output (not a measurement)"},
                   None, evidence,
                   "One seed of an uncalibrated synthetic model with replicas held fixed; an estimate of direction and size, not a prediction.",
                   ["Service times, worker rate and cache behaviour are laboratory assumptions (fixtures/twin/reference-workload.yaml).",
                    "The timeout bounds latency of completed requests: under overload read the failed-request fraction with P95."],
                   valid_at=facts["valid_at"], known_at=facts["known_at"])


def cq15_seeds(seeds) -> list[int]:
    try:
        return [int(s) for s in str(seeds).split(",")][:5]
    except ValueError as exc:
        raise ValueError("seeds must be a comma-separated list of integers") from exc


@register(15, "Which candidate meets all constraints across the chosen uncertainty scenarios? Return infeasible if none do.")
def cq15(db, tenant, *, now, scenario_id=None, seeds="1,2", comparison=None):
    """`comparison` is the result of a finished plan-comparison job for the same scenario and seeds; without it the
    comparison is computed here, synchronously (about half a minute)."""
    from ..twin import experiments, plans, scenario
    if not scenario_id:
        raise ValueError("scenario_id is required: create a scenario from a snapshot first (POST /v1/scenarios)")
    seed_list = cq15_seeds(seeds)
    sc = scenario.resolve(db, tenant, scenario_id)
    if comparison is None:
        history = experiments.demand_history(db, tenant, sc["snapshot"], float(sc["config"]["control"]["interval_s"]))
        comparison = plans.compare(sc["config"], history=history["values"], seeds=seed_list, interventions=sc["interventions"])
    out = comparison
    keep = ("decision", "recommendation", "feasible", "rejected", "pareto_frontier", "uncertainty_scenarios", "hard_gates",
            "no_action_baseline", "infeasibility_report", "seeds", "data_label")
    evidence = sorted({a for f in sc["graph_inputs"].values() for a in f["evidence"]})
    return _result({k: out[k] for k in keep if k in out} | {"scenario_id": scenario_id}, None, evidence,
                   f"{len(seed_list)} seed(s) × {len(out['uncertainty_scenarios'])} scenarios of an uncalibrated synthetic model.",
                   out["notes"], valid_at=sc["snapshot"]["as_of"], known_at=sc["snapshot"]["known_at"], snapshot_id=sc["snapshot"]["snapshot_id"])


def _decision(db, tenant, decision_id, now):
    from ucio.temporal import FixedClock

    from ..api.auth import Principal
    from ..governance import service as gov
    if not decision_id:
        raise ValueError("decision_id is required")
    return gov.Governance(db, FixedClock(now)).decision(Principal(tenant, "question", ("analyst",)), decision_id)


@register(16, "Why was a proposal denied, which policy version applied, and what would require fresh approval?")
def cq16(db, tenant, *, now, decision_id=None):
    d = _decision(db, tenant, decision_id, now)
    versions = sorted({p["policy_version"] for p in d["policy_decisions"] if p["policy_version"]})
    return _result({"decision_id": d["decision_id"], "state": d["state"], "why_denied": d["why_denied"],
                    "policy_version": d["plan"]["policy_version"], "policy_versions_evaluated": versions,
                    "failed_closed": any(t["detail"].get("failed_closed") for t in d["timeline"]),
                    "fresh_approval_required_if": d["fresh_approval_required_if"],
                    "approvals": [{"approver": a["approver"], "decision": a["decision"], "bound_to_digest": a["digest"]} for a in d["approvals"]]},
                   None, [], "Deterministic record of stored policy results; nothing is inferred.",
                   ["A denial lists every rule that failed at the step where it was denied."])


@register(17, "Can the original observation, forecast, simulation, plan, authorization and verification be reproduced from a decision ID?")
def cq17(db, tenant, *, now, decision_id=None):
    from ..twin import experiments
    d = _decision(db, tenant, decision_id, now)
    plan, checks = d["plan"], {}
    checks["plan_digest_matches"] = d["digest_valid"]
    checks["snapshot_available"] = d["snapshot"] is not None
    observation = None
    if d["snapshot"]:
        observation = service.resource_detail(db, tenant, plan["target_uid"], d["snapshot"]["as_of"], d["snapshot"]["known_at"])
    checks["observation_recomputed"] = bool(observation and observation["resource"]["attributes"].get("spec_replicas") is not None)
    replayed = None
    if d["experiment"]:
        exp = experiments.get(db, tenant, plan["experiment_id"])
        history = experiments.demand_history(db, tenant, exp["manifest"]["snapshot"], float(exp["manifest"]["config"]["control"]["interval_s"]))
        replayed = experiments.replay(exp["manifest"], history["values"])
    checks["simulation_replay_matches"] = bool(replayed and replayed["matches"])
    checks["authorization_recorded"] = any(a["decision"] == "approve" and a["digest"] == d["digest"] for a in d["approvals"])
    checks["policy_inputs_recorded"] = bool(d["policy_decisions"]) and all(p["input_digest"] for p in d["policy_decisions"])
    checks["verification_recorded"] = d["verification"] is not None
    return _result({"decision_id": d["decision_id"], "state": d["state"], "checks": checks, "reproducible": all(checks.values()),
                    "simulation_result_digest": replayed and replayed["result_digest"], "verification": d["verification"],
                    "forecast": "the demand history referenced by the experiment manifest regenerates the controller forecasts deterministically"},
                   None, [], "Replay is exact (same digest): the simulator is deterministic for a fixed seed and configuration.",
                   ["Reproduction needs the stored snapshot, experiment manifest and metric history of this data directory."],
                   valid_at=d["snapshot"]["as_of"] if d["snapshot"] else None, known_at=d["snapshot"]["known_at"] if d["snapshot"] else None,
                   snapshot_id=d["snapshot"]["snapshot_id"] if d["snapshot"] else None)


@register(18, "Can a second tenant infer any first-tenant resource via search, counts, traversal, exports, errors, caches, events or scenario reports? "
              "Expected answer is no.")
def cq18(db, tenant, *, now):
    """Executable probe: every other tenant context (plus an empty one) tries to reach this tenant's identifiers through the
    same service functions the API uses. Other tenants are neither named nor counted in the answer."""
    from ..twin import experiments, scenario
    mine = GraphView(db, tenant, now, now)
    my_ids = sorted(mine.nodes)
    my_assertions = sorted({e["assertion_id"] for e in mine.edges} | {s["assertion_id"] for n in mine.nodes.values() for s in n.sources})
    my_labels = sorted({n.label for n in mine.nodes.values() if n.label != n.id})
    my_scenarios = {s["scenario_id"] for s in scenario.list_scenarios(db, tenant)}
    my_experiments = {e["experiment_id"] for e in experiments.list_experiments(db, tenant, 500)}
    others = [r["tenant_id"] for r in db.query("SELECT DISTINCT tenant_id FROM events WHERE tenant_id != ?", (tenant,))] + ["~isolation-probe"]
    probes = {k: {"attempts": 0, "leaks": 0} for k in ("search", "counts", "traversal", "detail", "assertions", "exports", "errors",
                                                         "events", "scenario_reports")}

    def hit(kind, leaked):
        probes[kind]["attempts"] += 1
        probes[kind]["leaks"] += 1 if leaked else 0

    def message(fn):
        try:
            fn()
        except service.NotFound as exc:
            return str(exc)
        return None

    for other in others:
        theirs = GraphView(db, other, now, now)
        own_total = service.list_resources(db, other, now, now, limit=1)["total"]
        hit("counts", own_total != sum(1 for n in theirs.nodes.values() if n.present) or bool(set(theirs.nodes) & set(my_ids)))
        for label in my_labels:
            found = service.list_resources(db, other, now, now, q=label, limit=500)["items"]
            hit("search", any(item["id"] in mine.nodes for item in found))
        hit("traversal", any(e["subject_id"] in mine.nodes or e["object_id"] in mine.nodes for e in theirs.edges))
        missing = message(lambda: service.resource_detail(db, other, "r_doesnotexistdoesnotexistdoesnot00", now, now))  # noqa: B023
        for rid in my_ids:
            got = message(lambda: service.resource_detail(db, other, rid, now, now))  # noqa: B023
            hit("detail", got is None)
            hit("errors", got is not None and missing is not None and got.replace(rid, "") != missing.replace("r_doesnotexistdoesnotexistdoesnot00", ""))
            hit("traversal", bool(theirs.neighborhood(rid, depth=2)["nodes"]) if rid in theirs.nodes else False)
        for aid in my_assertions:
            hit("assertions", message(lambda: service.assertion_detail(db, other, aid)) is None)  # noqa: B023
        bundle = message(lambda: service.evidence_bundle(db, other, my_assertions[:25], now))  # noqa: B023
        hit("exports", bundle is None)
        seqs = {r["seq"] for r in db.query("SELECT seq FROM events WHERE tenant_id = ?", (other,))}
        hit("events", bool(seqs & {r["seq"] for r in db.query("SELECT seq FROM events WHERE tenant_id = ?", (tenant,))}))
        hit("scenario_reports", bool(my_scenarios & {s["scenario_id"] for s in scenario.list_scenarios(db, other)})
            or bool(my_experiments & {e["experiment_id"] for e in experiments.list_experiments(db, other, 500)}))
        for sid in sorted(my_scenarios)[:20]:
            hit("scenario_reports", message(lambda: scenario.resolve(db, other, sid)) is None)  # noqa: B023
    leaks = sum(p["leaks"] for p in probes.values())
    probes = {k: {"attempts_per_probing_context": p["attempts"] // len(others), "leaks": p["leaks"]} for k, p in probes.items()}
    return _result({"can_infer": leaks > 0, "leaks": leaks, "probes": probes,
                    "caches": "the read model is rebuilt per (tenant, valid time, known time); there is no shared cache to probe"},
                   mine, [], "A probe shows the absence of the leaks it tries, not the absence of all leaks.",
                   ["Covers the service layer used by every API route; HTTP-level probes are in tests/e2e and tests/integration.",
                    "Timing side channels are not measured."])
