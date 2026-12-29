"""Command-line access to the enterprise capabilities: posture answers, structural drift, the runbook catalog,
incident hypotheses and failure scenarios. Every command reads the local store and prints advice. None of them
stores a finding, opens an incident, creates a proposal or changes anything.
"""

from __future__ import annotations

from datetime import timedelta

import numpy as np

from ucio.temporal import norm_ts, parse_ts

from ..governance import runbooks
from ..graph import anomaly, sparse
from ..graph.view import GraphView
from ..security import posture
from ..twin import cascade
from . import main as cli


def _view(args):
    db, loader = cli.open_store(args)
    cli.ensure_loaded(db, loader)
    now = loader.clock.now()
    valid = norm_ts(args.valid_at) if getattr(args, "valid_at", None) else now
    return db, now, valid, GraphView(db, args.tenant, valid, now)


def _since(args, valid: str) -> str:
    return norm_ts(args.since) if args.since else norm_ts((parse_ts(valid) - timedelta(hours=1)).isoformat())


def cmd_posture(args) -> int:
    db, _, _, view = _view(args)
    snapshot = sparse.from_view(view)
    relied = dict(zip(map(str, snapshot.ids or []), np.diff(snapshot.adjacency("in", ("service",)).indptr).tolist(), strict=False))
    gaps = db.query("SELECT source, native_kind, status FROM source_coverage WHERE tenant_id = ? AND status IN ('partial', 'failed', 'access_denied')", (args.tenant,))
    try:
        parameters = {"supported_kubernetes_minors": args.kubernetes_minors} if args.kubernetes_minors else {}
        out = posture.evaluate(view, rule_ids=args.rule or None, parameters=parameters, importance=relied, exceptions=posture.exceptions(db, args.tenant, view.valid_at),
                               coverage_gaps=[dict(g) for g in gaps])
    except posture.Refused as exc:
        raise SystemExit(str(exc)) from None
    if args.status:
        out["results"] = [r for r in out["results"] if r["status"] in args.status]
    if args.json:
        cli.emit(out, args)
        return 0
    totals = out["summary"]["totals"]
    print(f"posture of {args.tenant} at {view.valid_at}: " + ", ".join(f"{totals[s]} {s}" for s in ("fail", "stale", "unknown", "pass")))
    for r in out["results"]:
        accepted = "  (accepted exception)" if r["exception"] else ""
        print(f"  {r['status']:<8} {r['rule_id']:<30} {r['label']:<26} {r['reason']}{accepted}")
    for gap in out["coverage_gaps"]:
        print(f"  source {gap['source']} did not read {gap['native_kind']} ({gap['status']}): nothing is concluded from what is absent")
    print(out["summary"]["note"])
    return 0


def cmd_drift(args) -> int:
    db, now, valid, view = _view(args)
    since = _since(args, valid)
    if not since < valid:
        raise SystemExit("--since must be earlier than the time compared")
    out = anomaly.compare(sparse.from_view(GraphView(db, args.tenant, since, now)), sparse.from_view(view), context=anomaly.Context(expected_nodes=frozenset(args.expected or [])))
    if args.json:
        cli.emit(out, args)
        return 0
    print(f"structural changes of {args.tenant} between {since} and {valid}: {len(out['findings'])} finding(s); nothing was recorded")
    for f in out["findings"]:
        print(f"  {f['severity']:<7} {f['detector']:<30} confidence {f['confidence']:.2f}  {f['what']}")
    print("A finding is a change the rules consider unusual. It is not a root cause and authorizes nothing.")
    return 0


def cmd_runbooks(args) -> int:
    out = runbooks.catalog()
    if args.json:
        cli.emit(out, args)
        return 0
    print(f"runbook catalog version {out['version']}")
    for r in out["runbooks"]:
        path = "governed proposal flow (simulated)" if r["execution"]["connected"] else "none: described for a person"
        print(f"  {r['id']:<34} risk {r['risk_class']:<7} execution path: {path}")
    print("never automated: " + "; ".join(out["never_automated"]))
    return 0


def cmd_incident(args) -> int:
    db, now, valid, view = _view(args)
    failures = [r for r in posture.evaluate(view)["results"] if r["status"] == "fail"]
    try:
        correlation = runbooks.correlate(view, sparse.from_view(GraphView(db, args.tenant, _since(args, valid), now)), sparse.from_view(view), service_id=args.service,
                                         symptoms=args.symptom, posture_failures=failures)
    except LookupError:
        raise SystemExit(f"no service {args.service} for tenant {args.tenant}") from None
    except runbooks.Refused as exc:
        raise SystemExit(str(exc)) from None
    advice = runbooks.recommend(correlation, view)
    if args.json:
        cli.emit({"correlation": correlation, "recommendation": advice, "recorded": False}, args)
        return 0
    print(f"incident on {view.nodes[args.service].label} ({', '.join(args.symptom)}); nothing was recorded")
    for h in correlation["hypotheses"]:
        print(f"  hypothesis {h['kind']:<32} share {h['share']:.2f}  from {len(h['evidence'])} record(s)")
    print(f"  {correlation['resources_with_unknown_health']} resource(s) in scope record no health this check recognizes")
    print(f"outcome: {advice['outcome']} — {advice['reason']}")
    if advice.get("runbook"):
        print(f"runbook: {advice['runbook']['id']} (not an authorization; {advice['runbook']['execution']['how']})")
    return 0


def cmd_cascade(args) -> int:
    _, _, _, view = _view(args)
    try:
        model = cascade.from_snapshot(sparse.from_view(view))
        out = cascade.simulate(model, {"shocks": [{"node": n} for n in args.stop], "horizon_s": args.horizon})
    except cascade.Invalid as exc:
        raise SystemExit(str(exc)) from None
    if args.json:
        cli.emit(out, args)
        return 0
    impacted = out["detail"]["impacted"]
    print(f"if {', '.join(view.nodes[n].label if n in view.nodes else n for n in args.stop)} stopped: {len(impacted)} node(s) affected within {args.horizon:g} s (a scenario, not a forecast)")
    for node in impacted:
        path = out["detail"]["paths"].get(node, [])
        names = [str(view.nodes[p["node"]].label if p["node"] in view.nodes else p["node"]) for p in path]
        print(f"  {view.nodes[node].label if node in view.nodes else node:<30} " + ("stopped by the scenario" if len(names) <= 1 else "via " + " -> ".join(names)))
    print("The model is derived from recorded relationships with default delays. Nothing was changed.")
    return 0


def register(sub, common) -> None:
    def add(name, fn, help_):
        p = sub.add_parser(name, parents=[common], help=help_)
        p.add_argument("--valid-at", help="the time looked at; default: now on the store's clock")
        p.set_defaults(fn=fn)
        return p
    p = add("posture", cmd_posture, "rule answers on recorded facts (pass, fail, unknown, stale); not a compliance statement")
    p.add_argument("--rule", action="append", help="only this rule (repeatable)")
    p.add_argument("--status", action="append", choices=posture.STATUSES, help="only these answers (repeatable)")
    p.add_argument("--kubernetes-minors", nargs="+", metavar="X.Y", help="the Kubernetes versions you support; without it that rule concludes nothing")
    p = add("drift", cmd_drift, "structural changes between two recorded times; records nothing")
    p.add_argument("--since", help="the earlier time; default: one hour before")
    p.add_argument("--expected", action="append", help="a resource whose change was declared (repeatable)")
    p = add("runbooks", cmd_runbooks, "the runbook catalog and what is never automated")
    p = add("incident", cmd_incident, "ranked hypotheses and a runbook, escalation, review or abstention for a service; records nothing")
    p.add_argument("--service", required=True, help="resource id of the service")
    p.add_argument("--symptom", action="append", required=True, choices=runbooks.SYMPTOMS)
    p.add_argument("--since", help="baseline time for structural changes; default: one hour before")
    p = add("cascade", cmd_cascade, "what is affected if the named resources stop, on a model derived from the graph; changes nothing")
    p.add_argument("--stop", action="append", required=True, help="resource id that stops (repeatable)")
    p.add_argument("--horizon", type=float, default=600.0, help="seconds simulated")


cli.COMMANDS.append(register)
