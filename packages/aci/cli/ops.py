"""CLI for the twin, the optimizer, governance and the end-to-end demo (brief §12, §15). Offline and local only."""

from __future__ import annotations

import json
import math
import time
import tracemalloc
from functools import partial
from pathlib import Path

from ..agent import capabilities
from ..api import questions, service
from ..api.auth import DEMO_PRINCIPALS
from ..governance import policy as pol
from ..governance import service as gov
from ..graph.projection import Projector
from ..graph.view import GraphView
from ..twin import experiments, plans, scenario
from ..twin import forecast as fc
from . import main as cli

OPERATOR, APPROVER = DEMO_PRINCIPALS["demo-freight-operator"], DEMO_PRINCIPALS["demo-freight-approver"]


def _scenario(db, loader, tenant: str, name: str = "reference burst", overrides: dict | None = None, at: str | None = None) -> dict:
    now = loader.clock.now()
    snap = service.create_snapshot(db, tenant, name=None, as_of=at or now, known_at=at or now, now=now)
    return scenario.create(db, tenant, "cli", name=name, now=now, snapshot_id=snap["snapshot_id"], overrides=overrides or {})


def _history(db, tenant, sc) -> dict:
    return experiments.demand_history(db, tenant, sc["snapshot"], 15.0)


def _table(rows: list[list], header: list[str]) -> str:
    widths = [max(len(str(r[i])) for r in [header] + rows) for i in range(len(header))]
    line = lambda r: "  " + "  ".join(str(c).ljust(w) for c, w in zip(r, widths, strict=True)).rstrip()   # noqa: E731
    return "\n".join([line(header), "  " + "  ".join("-" * w for w in widths)] + [line(r) for r in rows])


def benchmark_table(result: dict) -> str:
    rows = []
    for e in result["summary"]:
        rows.append([e["controller"], f"{e['capacity_seconds']['mean']:.0f}", ("unknown" if e['modeled_cost']['mean'] is None else f"{e['modeled_cost']['mean']:.4f}"), f"{e['p50_ms']['mean']:.0f}",
                     f"{e['p95_ms']['mean']:.0f}", f"{e['p99_ms']['mean']:.0f}", f"{e['failed_request_fraction']['mean']:.2%}",
                     f"{e['time_outside_slo_s']['mean']:.0f}", f"{e['max_confirmation_queue_age_s']['mean']:.1f}",
                     "-" if e["time_to_recover_s"]["mean"] is None else f"{e['time_to_recover_s']['mean']:.0f}",
                     f"{e['scale_events']['mean']:.1f}", f"{e['accept_slo_met_runs']}/{e['runs']}", "yes" if e["meets_all_objectives"] else "NO"])
    return _table(rows, ["controller", "pod-s", "cost USD*", "P50 ms", "P95 ms", "P99 ms", "failed", "s outside SLO", "max queue age s",
                         "recover s", "scale events", "SLO runs", "all objectives"])


def plan_table(result: dict) -> str:
    rows = []
    for c in result["candidates"]:
        m = c.get("metrics") or {}
        reason = c["reasons"][0]["detail"] if c["reasons"] else ""
        rows.append([c["candidate"], c["status"], "" if "rank" not in c else c["rank"], "" if not m else f"{m['capacity_seconds']:.0f}",
                     "" if not m else f"{m['worst_p95_ms']:.0f}", "yes" if c.get("pareto_efficient") else "", reason[:96]])
    return _table(rows, ["candidate", "status", "rank", "pod-s", "worst P95 ms", "Pareto", "first reason"])


# ------------------------------------------------------------------------------- commands
def cmd_forecast(args) -> int:
    db, loader = cli.open_store(args)
    cli.ensure_loaded(db, loader)
    history = experiments.demand_history(db, args.tenant, {"as_of": "9999-01-01T00:00:00Z", "known_at": loader.clock.now()}, 15.0)
    if args.evaluate:
        out = fc.evaluate(history["values"], step_s=15.0)
        if args.json:
            cli.emit(out, args)
            return 0
        print(f"rolling-origin evaluation on {out['points']} synthetic points (train/validation/test = {out['windows']})")
        for h in out["horizons"]:
            scores = ", ".join(f"{m['model']} WAPE {m['test']['wape']:.3f} bias {m['test']['bias']:+.1f}" if m["test"]["defined"]
                               else f"{m['model']} WAPE undefined (MAE {m['test']['mae']})" for m in h["models"])
            print(f"  horizon {h['horizon_s'] // 60:>2} min: selected on validation = {h.get('selected')}; test: {scores}")
        print(f"  tree model: not trained — {out['tree_model']['reason']}")
        return 0
    out = fc.forecast(history["values"], step_s=15.0, horizon_s=float(args.horizon))
    if args.json:
        cli.emit(out | {"last_observation_at": history["last_ts"]}, args)
        return 0
    peak = max(out["points"], key=lambda p: p["point"])
    print(f"demand forecast from {history['last_ts']} over {args.horizon} s: model {out['model']} ({out['model_revision']}, {out['label']})")
    print(f"  at horizon: {out['points'][-1]['point']:.1f} requests/s [{out['points'][-1]['low']:.1f}, {out['points'][-1]['high']:.1f}]"
          f"; peak {peak['point']:.1f} requests/s at +{peak['offset_s']:.0f} s")
    print("  synthetic history; a demand forecast does not predict the effect of an action")
    return 0


def cmd_simulate(args) -> int:
    db, loader = cli.open_store(args)
    cli.ensure_loaded(db, loader)
    if args.replay:
        exp = experiments.get(db, args.tenant, args.replay)
        history = experiments.demand_history(db, args.tenant, exp["manifest"]["snapshot"], 15.0)
        out = experiments.replay(exp["manifest"], history["values"])
        cli.emit({"experiment_id": args.replay, "stored": exp["manifest"]["result_digest"], "replayed": out["result_digest"],
                  "matches": out["matches"], "tolerance": "exact"}, args)
        return 0 if out["matches"] else 1
    sc = _scenario(db, loader, args.tenant)
    runner = experiments.Runner(db, loader.clock, synchronous=True)
    interventions = [{"at_s": 0, "kind": args.intervention}] if args.intervention else []
    job = runner.submit(args.tenant, "cli", scenario_id=sc["scenario_id"], kind="run",
                        request={"controller": args.controller, "seed": args.seed, "interventions": interventions})
    if job["status"] != "succeeded":
        raise SystemExit(f"experiment {job['status']}: {job['error']}")
    if args.json:
        job["result"].pop("series", None)
        cli.emit(job, args)
        return 0
    s = job["result"]["summary"]
    print(f"experiment {job['experiment_id']} — scenario {sc['scenario_id']}, controller {args.controller}, seed {args.seed} (synthetic simulation)")
    print(f"  P50/P95/P99 {s['p50_ms']:.0f}/{s['p95_ms']:.0f}/{s['p99_ms']:.0f} ms; failed {s['failed_request_fraction']:.2%}; "
          f"{s['time_outside_slo_s']:.0f} s outside the objective; max confirmation queue age {s['max_confirmation_queue_age_s']:.1f} s")
    print(f"  {s['capacity_seconds']:.0f} pod-seconds; {s['scale_events']} scale events; accept objective met: {s['accept_slo_met']}; "
          f"confirmation objective met: {s['confirmation_slo_met']}")
    print(f"  replay: aci simulate --replay {job['experiment_id']} --data-dir {args.data_dir}")
    return 0


def cmd_compare(args) -> int:
    db, loader = cli.open_store(args)
    cli.ensure_loaded(db, loader)
    sc = _scenario(db, loader, args.tenant)
    out = plans.compare(sc["config"], history=_history(db, args.tenant, sc)["values"], seeds=list(range(1, args.seeds + 1)))
    if args.json:
        cli.emit(out, args)
        return 0
    print(plan_table(out))
    print(f"decision: {out['decision']}" + (recommendation_text(out) or f" — {out['infeasibility_report']['summary']}"))
    return 0


def why_ten(db, args) -> dict:
    loader = cli.FixtureLoader(db)
    sc = _scenario(db, loader, args.tenant)
    return capabilities.explain_replica_rejection(db, args.tenant, sc["scenario_id"], int(args.id or 10))


def explain_decision(db, args) -> dict:
    from ucio.temporal import FixedClock
    return gov.Governance(db, FixedClock("2026-01-01T10:40:00Z")).decision(DEMO_PRINCIPALS["demo-freight-analyst"], args.id)


def performance(scale: int = 12) -> dict:
    """Ingest, view and rebuild timings at two synthetic fixture sizes. Wall-clock on this machine; not a guarantee."""
    from ..connectors import kubernetes
    from ..ingestion.pipeline import IngestContext
    from ..store.db import open_database
    out = []
    for label, copies in (("demo fixtures", 0), (f"demo fixtures + {scale} synthetic cluster copies", scale)):
        db = open_database()
        loader = cli.FixtureLoader(db)
        t0 = time.perf_counter()
        loader.run()
        if copies:
            doc = json.loads((cli.Path(loader.root) / "raw/kubernetes/freight-cluster.json").read_text()) if hasattr(loader, "root") else None
            if doc is None:
                from ucio.paths import fixtures_dir
                doc = json.loads((fixtures_dir() / "raw/kubernetes/freight-cluster.json").read_text())
            ctx = IngestContext(tenant_id="perf-lab", actor="benchmark")
            for i in range(copies):
                text = json.dumps(doc).replace("c1a57e00-0000-4000-8000-00000000c001", f"c1a57e00-0000-4000-8000-0000000{i:02d}c01")
                text = text.replace("00000000-0000-4000-8000-0000000", f"000000{i:02d}-0000-4000-8000-0000000")
                copy = json.loads(text)
                envelopes, _ = kubernetes.map_objects(copy["objects"], tenant_id="perf-lab", cluster_uid=copy["cluster"]["uid"],
                                                      cluster_name=f"{copy['cluster']['name']}-{i}", cluster_version=copy["cluster"].get("version"),
                                                      observed_at=copy["observed_at"])
                loader.pipeline.ingest(ctx, envelopes)
            Projector(db, loader.clock).run()
        ingest_s = time.perf_counter() - t0
        tenant = "perf-lab" if copies else "demo-freight"
        now = loader.clock.now()
        # a past valid time that has data: the median start of validity of this tenant's statements, read with today's knowledge
        starts = [r["valid_from"] for r in db.query("SELECT valid_from FROM assertions WHERE tenant_id = ? ORDER BY valid_from", (tenant,))]
        earlier = starts[len(starts) // 2]
        tracemalloc.start()
        t0 = time.perf_counter()
        view = GraphView(db, tenant, now)
        view_s = time.perf_counter() - t0                      # cold: first read of this tenant in this process
        view_peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        current = _timed(partial(GraphView, db, tenant, now), REPEATS)
        historical = _timed(partial(GraphView, db, tenant, earlier, now), REPEATS)
        centers = sorted(view.nodes)
        step = max(1, len(centers) // REPEATS)
        hoods = _timed_each([partial(view.neighborhood, c, depth=2) for c in centers[::step][:REPEATS]])
        t0 = time.perf_counter()
        rebuilt = Projector(db, loader.clock).rebuild()
        rebuild_s = time.perf_counter() - t0
        out.append({"size": label, "tenant": tenant, "events": db.scalar("SELECT COUNT(*) FROM events"),
                    "assertions": db.scalar("SELECT COUNT(*) FROM assertions"), "view_nodes": len(view.nodes), "view_edges": len(view.edges),
                    "ingest_and_project_s": round(ingest_s, 3), "build_view_s": round(view_s, 4),
                    "build_view_cold_s": round(view_s, 4), "build_view_warm": current, "historical_view": historical,
                    "historical_valid_at": earlier, "historical_view_nodes": len(GraphView(db, tenant, earlier, now).nodes),
                    "neighborhood_depth2": hoods, "neighborhood_depth2_s": hoods["p50_s"],
                    "view_python_peak_mb": round(view_peak / 1e6, 2),
                    "projection_rebuild_s": round(rebuild_s, 3), "projection_rows": rebuilt["rows"]})
    import resource
    return {"store": "SQLite in memory", "note": "wall-clock on the machine that ran the benchmark; indicative only",
            "repeats": REPEATS,
            "definitions": {"cold": "first build of the view after ingestion, one sample",
                            "warm": f"the same build repeated {REPEATS} times in the same process (P50 and P95 by nearest rank)",
                            "historical": "the view at a past valid time (the median start of validity of the tenant's statements) with today's knowledge",
                            "view_python_peak_mb": "peak Python allocation while building one view (tracemalloc)",
                            "process_peak_rss_mb": "peak resident memory of the whole benchmark process, all sizes together"},
            "hardware": _hardware(), "process_peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
            "sizes": out}


REPEATS = 20


def _quantiles(samples: list[float]) -> dict:
    ordered = sorted(samples)

    def rank(q: float) -> float:
        return ordered[min(len(ordered) - 1, max(0, math.ceil(len(ordered) * q) - 1))]

    return {"samples": len(ordered), "p50_s": round(rank(0.50), 5), "p95_s": round(rank(0.95), 5), "max_s": round(ordered[-1], 5)}


def _timed(fn, repeats: int) -> dict:
    return _timed_each([fn] * repeats)


def _timed_each(fns: list) -> dict:
    samples = []
    for fn in fns:
        t0 = time.perf_counter()
        fn()
        samples.append(time.perf_counter() - t0)
    return _quantiles(samples)


def _hardware() -> dict:
    """What the numbers were measured on. No host name, user name or address is recorded."""
    import os
    import platform
    model, mem_gb = None, None
    try:
        for line in open("/proc/cpuinfo", encoding="utf-8"):
            if line.startswith("model name"):
                model = line.split(":", 1)[1].strip()
                break
        for line in open("/proc/meminfo", encoding="utf-8"):
            if line.startswith("MemTotal"):
                mem_gb = round(int(line.split()[1]) / 1e6, 1)
                break
    except OSError:
        pass
    return {"cpu_model": model, "logical_cpus": os.cpu_count(), "memory_gb": mem_gb, "machine": platform.machine(),
            "system": platform.system(), "python": platform.python_version()}


def recommendation_text(comparison: dict) -> str:
    """What a plan comparison recommends, in words. Empty when nothing is recommended; a recommendation to keep the
    current replicas has no first step."""
    rec = comparison.get("recommendation")
    if not rec:
        return ""
    step = rec.get("first_step")
    if not step:
        return f" — {rec['candidate']}; no step is needed."
    return f" — {rec['candidate']}; only the first step {step['from']}→{step['to']} may be proposed."


def experiment_report(bench: dict, comparison: dict, evaluation: dict, perf: dict | None, sc: dict) -> str:
    prices = bench.get("price_table") or {}
    lines = ["# Experiment report — four-controller benchmark", "",
             "Generated by `make benchmark`. **Every number below is output of a synthetic simulation with uncalibrated laboratory parameters. "
             "Nothing here is a measurement of a real system, and no cost is a billed amount.**", "",
             f"- Scenario `{sc['scenario_id']}` forked from snapshot `{sc['snapshot']['snapshot_id']}` (valid and known {sc['snapshot']['as_of']}).",
             f"- Configuration digest `{sc['config_digest']}`; model `{sc['model_version']}`; seeds {bench['seeds']} (matched across arms).",
             "- Workload: 50 requests/s, 140 requests/s from 300 s to 900 s, then 50 requests/s; 1,500 s; 60 s warm-up excluded.",
             "- Same initial replicas (4, except the fixed-peak baseline), observation delay (15 s), readiness delay (30 s), bounds [3, 8], "
             "step limit 1 and connection budget for every arm.", "", "## Results (mean over seeds)", "", "```", benchmark_table(bench), "```", "",
             "\\* cost = modelled pod-seconds × the hypothetical rate in the versioned price table "
             + (f"(`{prices.get('version')}`, {prices.get('api_pod_hour', 'no rate')} "
                f"{prices.get('currency', '(no currency)')} per pod-hour). API pods only." if bench.get("price_table")
                else "(no price table: cost is unknown, capacity-seconds are reported)."), "",
             f"**Finding:** {bench['finding']}.", "", "## Paired differences against the strongest no-scaling baseline (fixed-peak)", ""]
    rows = []
    for name, metrics in bench["paired_differences"]["vs_fixed-peak"].items():
        for key in ("capacity_seconds", "p95_ms", "time_outside_slo_s"):
            d = metrics[key]
            ci = "n/a" if not d["ci95"] else f"[{d['ci95'][0]:.1f}, {d['ci95'][1]:.1f}]"
            rows.append([name, key, f"{d['mean']:+.1f}" if d["mean"] is not None else "n/a", ci, d["n"]])
    lines += ["```", _table(rows, ["controller", "metric", "mean difference", "95% interval (paired bootstrap)", "seeds"]), "```", "",
              "## Controllers", ""]
    for name, d in bench["controllers"].items():
        extra = " — **a Python approximation of HPA behaviour, not Kubernetes HPA**" if d.get("is_real_hpa") is False else ""
        lines.append(f"- `{name}`: {d.get('kind')}{extra}; initial replicas {d['initial_replicas']}.")
    predicted = []
    for name, seed_rows in bench["runs"].items():
        res = [r["prediction_residuals"] for r in seed_rows if r.get("prediction_residuals", {}).get("samples")]
        if res:
            predicted.append([name, len(res), sum(r["samples"] for r in res), round(sum(r["bias"] for r in res) / len(res), 3),
                              round(sum(r["mean_absolute_error"] for r in res) / len(res), 3), round(max(r["p95_absolute_error"] for r in res), 3),
                              round(max(r["max_absolute_error"] for r in res), 3)])
    if predicted:
        lines += ["", "## Prediction residuals of the forecasting controllers", "", "```",
                  _table(predicted, ["controller", "seeds", "predictions", "mean bias rps", "mean abs error rps", "worst P95 abs error rps", "worst abs error rps"]),
                  "```", "", "Residual = demand later observed in the run minus the first prediction made for that control interval "
                  "(one interval or more ahead). Positive bias means demand was under-predicted. The reactive and fixed arms predict nothing.", ""]
    lines += ["", "## Plan comparison", "", "```", plan_table(comparison), "```", "",
              f"Decision: **{comparison['decision']}**" + recommendation_text(comparison),
              f"No-action baseline: {comparison['no_action_baseline']['candidate']} — meets objectives: {comparison['no_action_baseline']['meets_objectives']}.",
              f"Uncertainty scenarios: {', '.join(comparison['uncertainty_scenarios'])}. Weights: {comparison['weights']}.", "",
              "## Forecast baselines (rolling origin, untouched test window)", ""]
    for h in evaluation["horizons"]:
        scores = "; ".join(f"{m['model']} WAPE {m['test']['wape']:.3f}, bias {m['test']['bias']:+.2f}, interval coverage "
                           f"{m['interval']['test_coverage']:.2f}" for m in h["models"] if m["test"]["defined"])
        lines.append(f"- {h['horizon_s'] // 60} min: selected on validation `{h.get('selected')}`. Test: {scores}.")
    lines += [f"- Tree model: not trained ({evaluation['tree_model']['reason']}).", "",
              "The demand history repeats the same hourly surge, which is why the seasonal baseline is nearly exact. "
              "That flatters the forecast and receding-horizon controllers; an unprecedented burst is not forecast by any baseline (see tests).", ""]
    if perf:
        lines += ["## Store and graph timings at two fixture sizes", "", "```",
                  _table([[s["size"], s["events"], s["assertions"], s["view_nodes"], s["view_edges"], s["ingest_and_project_s"], s["build_view_s"],
                           s["neighborhood_depth2_s"], s["projection_rebuild_s"]] for s in perf["sizes"]],
                         ["size", "events", "assertions", "nodes", "edges", "ingest+project s", "build view s", "neighborhood s", "rebuild s"]),
                  "```", "", f"{perf['store']}; {perf['note']}.", ""]
        if "hardware" in perf:
            hw, d = perf["hardware"], perf["definitions"]
            lines += ["### Cold and warm reads, historical reads, memory", "", "```",
                      _table([[x["size"], x["build_view_cold_s"], x["build_view_warm"]["p50_s"], x["build_view_warm"]["p95_s"],
                               x["historical_view"]["p50_s"], x["historical_view"]["p95_s"], x["neighborhood_depth2"]["p50_s"],
                               x["neighborhood_depth2"]["p95_s"], x["view_python_peak_mb"]] for x in perf["sizes"]],
                             ["size", "view cold s", "warm P50 s", "warm P95 s", "historical P50 s", "historical P95 s", "neighborhood P50 s",
                              "neighborhood P95 s", "view peak MB"]),
                      "```", ""] + [f"- **{k}**: {v}." for k, v in d.items()] + [
                      f"- Measured on: {hw['cpu_model'] or 'unknown CPU'}, {hw['logical_cpus']} logical CPUs, {hw['memory_gb']} GB memory, "
                      f"{hw['system']} {hw['machine']}, Python {hw['python']}. Process peak resident memory: {perf['process_peak_rss_mb']} MB.",
                      "- Not measured: PostgreSQL, concurrent readers, the HTTP layer, and any size beyond these two. "
                      f"{perf['repeats']} samples give a rough P95, not a stable one.", ""]
    lines += ["## Limitations", ""] + [f"- {n}" for n in bench["notes"]] + [
        "- Service times, worker rate, cache behaviour and the price table are assumptions in `fixtures/twin/reference-workload.yaml`.",
        "- A few seeds of a short run: the intervals describe simulation noise only, not real-world uncertainty.",
        "- No annual availability is derived from these runs.", ""]
    return "\n".join(lines)


def cmd_benchmark(args) -> int:
    from ..store.db import open_database
    db = open_database()
    loader = cli.FixtureLoader(db)
    loader.run()
    sc = _scenario(db, loader, args.tenant)
    history = _history(db, args.tenant, sc)
    seeds = list(range(1, args.seeds + 1))
    started = time.perf_counter()
    bench = experiments.benchmark(sc["config"], history=history["values"], seeds=seeds)
    comparison = plans.compare(sc["config"], history=history["values"], seeds=seeds[:2])
    evaluation = fc.evaluate(history["values"] + [], step_s=15.0)
    perf = None if args.skip_performance else performance()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    doc = {"scenario": {k: sc[k] for k in ("scenario_id", "config_digest", "model_version", "snapshot", "config")}, "benchmark": bench,
           "plan_comparison": comparison, "forecast_evaluation": evaluation, "performance": perf,
           "result_digest": service.sha256({"benchmark": bench, "plan_comparison": comparison}), "data_label": "synthetic simulation output"}
    (out / "report.json").write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    (out / "report.md").write_text(experiment_report(bench, comparison, evaluation, perf, sc), encoding="utf-8")
    print(benchmark_table(bench))
    print(f"\n{bench['finding']} (synthetic simulation; {len(seeds)} matched seeds; {time.perf_counter() - started:.0f} s)")
    print(f"wrote {out / 'report.md'} and {out / 'report.json'} (digest {doc['result_digest']})")
    return 0


# ------------------------------------------------------------------------------------ demo
class Transcript:
    def __init__(self):
        self.lines: list[str] = []

    def say(self, text: str = "") -> None:
        self.lines.append(text)
        print(text)

    def step(self, n: int, title: str) -> None:
        self.say(f"\n=== Step {n}: {title} ===")

    def check(self, condition: bool, what: str) -> None:
        if not condition:
            self.say(f"  FAILED CHECK: {what}")
            raise SystemExit(1)
        self.say(f"  [ok] {what}")


def cmd_demo(args) -> int:
    """The mandatory demonstration (brief §15), with assertions. Everything is synthetic and local."""
    args.fresh = True
    db, loader = cli.open_store(args, fresh=True)
    t, tenant, clock = Transcript(), args.tenant, loader.clock
    t.say("Applied Insight Autonomous Cloud Intelligence — offline demonstration")
    t.say("All data is synthetic. No cloud, cluster, tenant or external model is contacted. Execution mode: simulated only.")

    t.step(1, "load the four provider fixtures and the fictional Kubernetes booking workload")
    result = loader.run()
    for row in db.query("SELECT tenant_id, source, COUNT(*) AS events FROM events GROUP BY tenant_id, source ORDER BY tenant_id, source"):
        origin = "derived by an inference rule from fixture telemetry" if row["source"].startswith("rule.") else "recorded synthetic fixture"
        t.say(f"  {row['tenant_id']:<13} {row['source']:<32} {row['events']:>4} events   provenance: {origin}")
    now = result["now"]
    view = GraphView(db, tenant, now)
    providers: dict[str, int] = {}
    for node in view.nodes.values():
        if node.present:
            providers[node.provider] = providers.get(node.provider, 0) + 1
    t.say(f"  {tenant} resources by provider: " + ", ".join(f"{p}={n}" for p, n in sorted(providers.items())))
    t.check({"aws", "azure", "gcp", "oci", "kubernetes"} <= set(providers), "all four clouds and the Kubernetes workload are present")

    t.step(2, "open the booking service: database requirement, cache fallback, trace-only analytics call")
    booking = questions._catalog(tenant, "Microservice", "booking-api")
    deps = [{**d, "provider_label": view.label(d["provider"])} for d in view.dependencies(booking)]
    for d in deps:
        fallback = f", fallback {view.label(d['fallback'])}" if d.get("fallback") else ""
        t.say(f"  declared: {view.label(booking)} —dependsOn→ {d['provider_label']} ({d['strength']}, needed for {d['condition']}{fallback})")
    then = GraphView(db, tenant, "2026-01-01T10:10:00Z", now)
    calls = [e for e in then.out_edges(booking) if e["predicate"] in ("calls", "candidateDependsOn")]
    for e in calls:
        t.say(f"  {e['evidence_kind']:<8}: {then.label(booking)} —{e['predicate']}→ {then.label(e['object_id'])} (at 10:10; telemetry, expires)")
    impact = {c["label"]: c["state"] for c in view.impact({questions.Ref(provider='aws', native_kind='AWS::ElastiCache::CacheCluster', native_id='rate-cache-0001', partition='aws', scope='111111111111/us-east-1').resource_id(tenant)})}
    t.say(f"  what-if cache unavailable: {impact}")
    t.check({(d["provider_label"], d["strength"]) for d in deps} == {("orders-db", "hard"), ("rate-cache-0001", "soft"), ("confirmations", "hard")},
            "orders-db is a hard requirement, rate-cache is soft with a database fallback, confirmations is required for confirmation only")
    t.check(any(e["predicate"] == "calls" and e["evidence_kind"] == "observed" for e in calls)
            and not any("analytics" in (d["provider_label"] or "").lower() for d in deps),
            "the analytics call is observed in traces only: no declared blocking path")

    t.step(3, "replay the late owner correction")
    story = cli.owner_story(db, tenant)
    for line in story:
        t.say("  " + line)
    t.check("team-dispatch-platform" in story[0] and "team-booking-core" in story[1], "both historically correct answers are preserved")

    observed_before = {x: db.scalar(f"SELECT COUNT(*) FROM {x}") for x in ("events", "assertions", "projection_edges")}
    digest_before = Projector(db, clock).digest()

    t.step(4, "fork a burst scenario, simulate four policies, explain the 72-connection budget, reject ten pods")
    sc = _scenario(db, loader, tenant)
    history = _history(db, tenant, sc)
    runner = experiments.Runner(db, clock, synchronous=True)
    t.say(f"  scenario {sc['scenario_id']} forked copy-on-write from snapshot {sc['snapshot']['snapshot_id']}")
    t.say("  inputs from the graph: " + ", ".join(f"{k}={v['value']}" for k, v in sorted(sc["graph_inputs"].items())))
    bench_job = runner.submit(tenant, OPERATOR.actor, scenario_id=sc["scenario_id"], kind="benchmark", request={"seeds": [1, 2, 3]})
    bench = bench_job["result"]
    t.say(benchmark_table(bench))
    t.say("  SYNTHETIC: every latency, failure, queue-age, capacity and cost figure above is simulation output, not a measurement.")
    t.say("  * cost is a hypothetical rate × modelled pod-seconds, not a billed amount. 'reactive' approximates HPA; it is not HPA.")
    t.say(f"  finding: {bench['finding']}")
    why = capabilities.explain_replica_rejection(db, tenant, sc["scenario_id"], 10)["facts"][0]
    for line in why["answer"]:
        t.say("  " + line)
    upper = capabilities.explain_replica_rejection(db, tenant, sc["scenario_id"], 10, workers_known=False)["facts"][0]
    t.check(why["within_budget"] is False and why["bound"] == 8 and upper["bound"] == 9,
            "ten pods are rejected: 80 − 8 = 72 connections, 9 pools at most for API pods alone, 8 once worker pools are counted")
    t.check(not next(e for e in bench["summary"] if e["controller"] == "fixed")["meets_all_objectives"], "the no-action arm is reported as missing the objective")

    t.step(5, "the winning feasible alternative, with an explicit no-op comparison")
    plan_job = runner.submit(tenant, OPERATOR.actor, scenario_id=sc["scenario_id"], kind="plan-comparison", request={"seeds": [1, 2]})
    comparison = plan_job["result"]
    t.say(plan_table(comparison))
    rec, base = comparison["recommendation"], comparison["no_action_baseline"]
    t.say(f"  no-op baseline: {base['candidate']} → {base['status']} (worst P95 {base['metrics']['worst_p95_ms']:.0f} ms, "
          f"failed {base['metrics']['worst_failed_request_fraction']:.1%})")
    t.say(f"  recommendation: {rec['candidate']}; {rec['why']}; only the first step {rec['first_step']['from']}→{rec['first_step']['to']} may be proposed")
    t.check(comparison["decision"] == "recommend" and rec["first_step"] == {"operation": "set_replicas", "from": 4, "to": 5}
            and base["meets_objectives"] is False, "a feasible plan exists (8 replicas); the first bounded step is 4→5; no-op does not meet the objective")

    t.step(6, "a governed 4→5 simulated proposal: two denials, then authorization and verification")
    t.say(f"  default mode: {gov.get_settings(db, tenant)['mode']} (recommendations only)")
    governance = gov.Governance(db, clock)
    gov.set_settings(db, OPERATOR, clock.now(), mode="simulated")
    t.say("  operator switched the tenant to simulated mode explicitly (isolated synthetic state only)")
    stale_sc = _scenario(db, loader, tenant, name="stale evidence", at="2026-01-01T10:20:00Z")
    stale_exp = runner.submit(tenant, OPERATOR.actor, scenario_id=stale_sc["scenario_id"], kind="plan-comparison", request={"seeds": [1]})
    stale = governance.propose(OPERATOR, gov.ProposalRequest(scenario_id=stale_sc["scenario_id"], experiment_id=stale_exp["experiment_id"], to=5))
    t.say(f"  proposal on a 20-minute-old snapshot → {stale['state']}: {[r['code'] for r in stale['reasons']]}")
    t.check(stale["state"] == "denied" and "stale_snapshot" in {r["code"] for r in stale["reasons"]} and governance.executor.calls == 0,
            "denied on stale evidence; executor calls = 0")
    outage = gov.Governance(db, clock, engine=pol.OpaPolicy("http://127.0.0.1:9", timeout=0.3), executor=governance.executor)
    down = outage.propose(OPERATOR, gov.ProposalRequest(scenario_id=sc["scenario_id"], experiment_id=plan_job["experiment_id"], to=5))
    t.say(f"  proposal while the policy engine is unreachable → {down['state']}: {[r['code'] for r in down['reasons']]} (failed closed)")
    t.check(down["state"] == "denied" and "policy_unavailable" in {r["code"] for r in down["reasons"]} and governance.executor.calls == 0,
            "denied on policy unavailability; executor calls = 0")
    fresh = governance.propose(OPERATOR, gov.ProposalRequest(scenario_id=sc["scenario_id"], experiment_id=plan_job["experiment_id"], to=5))
    plan = fresh["plan"]
    t.say(f"  fresh proposal {fresh['proposal_id']}: {plan['operation']} {plan['from']}→{plan['to']} on {plan['target_uid']} "
          f"(expected version {plan['expected_version']}, bounds {plan['bounds']}, expires {plan['expires_at']}, policy {plan['policy_version']})")
    t.say(f"  digest {fresh['digest']} → state {fresh['state']}")
    approved = governance.review(APPROVER, fresh["proposal_id"], decision="approve", digest=fresh["digest"])
    t.say(f"  independent approver {APPROVER.actor} approved that digest → {approved['state']}")
    done = governance.execute(OPERATOR, fresh["proposal_id"], idempotency_key="demo-exec-1")
    v = done["verification"]
    t.say(f"  executed in the simulated environment → {done['state']}; verification over {v['window_seconds']:.0f} s at {v['demand_rps']} requests/s: "
          f"P95 {v['p95_ms']:.0f} ms ≤ {v['p95_limit_ms']} ms, failed {v['failed_request_fraction']:.0%} (synthetic)")
    again = governance.execute(OPERATOR, fresh["proposal_id"], idempotency_key="demo-exec-1")
    t.check(done["state"] == "succeeded" and governance.executor.calls == 1 and again.get("idempotent_replay") is True,
            "authorized through the demo policy, applied once, verified; a repeated request did not dispatch again")

    t.step(7, "force a simulated regression: compensation, safe halt, audit history, observed graph unchanged")
    target = plan["target_uid"]
    clock.advance(90)
    gov.inject(db, OPERATOR, target, fault={"kind": "database_slowdown", "factor": 4})
    p2 = governance.propose(OPERATOR, gov.ProposalRequest(scenario_id=sc["scenario_id"], experiment_id=plan_job["experiment_id"], to=6))
    p2 = governance.review(APPROVER, p2["proposal_id"], decision="approve", digest=p2["digest"])
    p2 = governance.execute(OPERATOR, p2["proposal_id"], idempotency_key="demo-exec-2")
    state = gov.target_state(db, tenant, target)
    assert state is not None   # the demo seeded this synthetic target in the earlier steps
    t.say(f"  5→6 with an injected database slowdown → verification {p2['verification']['status']} (P95 {p2['verification']['p95_ms']:.0f} ms) → {p2['state']}; "
          f"synthetic target back at {state['replicas']} replicas")
    t.check(p2["state"] == "compensated" and state["replicas"] == 5, "the regression was compensated by a governed rollback and the restored state verified")
    clock.advance(90)
    gov.inject(db, OPERATOR, target, fault={"kind": "database_slowdown", "factor": 4, "concurrent_deployment": True})
    p3 = governance.propose(OPERATOR, gov.ProposalRequest(scenario_id=sc["scenario_id"], experiment_id=plan_job["experiment_id"], to=6))
    p3 = governance.review(APPROVER, p3["proposal_id"], decision="approve", digest=p3["digest"])
    p3 = governance.execute(OPERATOR, p3["proposal_id"], idempotency_key="demo-exec-3")
    d3 = governance.decision(OPERATOR, p3["proposal_id"])
    t.say(f"  5→6 again, with another deployment landing during verification → {p3['state']}: {d3['timeline'][-1]['detail']['reason']}")
    t.say(f"  runbook: {d3['timeline'][-1]['detail']['runbook']}")
    halted = gov.target_state(db, tenant, target)
    assert halted is not None
    t.check(p3["state"] == "halted" and halted["replicas"] == 6, "safe halt: the rollback was not forced over someone else's change")
    gov.inject(db, OPERATOR, target, fault={"kind": "none"})
    t.say("  audit history of the compensated decision:")
    d2 = governance.decision(OPERATOR, p2["proposal_id"])
    for row in d2["timeline"]:
        t.say(f"    {row['at'][11:19]}  {str(row['from_state'] or '—'):<17} → {row['to_state']:<17} by {row['actor']}")
    t.say("    policy decisions: " + ", ".join(f"{p['step']}={p['decision']}" for p in d2["policy_decisions"]))
    observed_after = {x: db.scalar(f"SELECT COUNT(*) FROM {x}") for x in ("events", "assertions", "projection_edges")}
    live = service.resource_detail(db, tenant, target, clock.now(), clock.now())["resource"]["attributes"]
    t.say(f"  observed store before {observed_before} / after {observed_after}; observed Deployment spec_replicas = {live['spec_replicas']}")
    t.check(observed_after == observed_before and Projector(db, clock).digest() == digest_before and live["spec_replicas"] == 4,
            "the observed graph is unchanged: scenarios, experiments and simulated actions wrote no event or assertion")

    t.step(8, "export the bundle and replay the experiment")
    out = Path(args.data_dir) / "export"
    manifest = cli.export_bundle(db, loader, tenant, out)
    groups: dict[str, int] = {}
    for name in manifest["files"]:
        groups[name.split("/")[0]] = groups.get(name.split("/")[0], 0) + 1
    t.say(f"  wrote {len(manifest['files'])} files to {out}: " + ", ".join(f"{k}={v}" for k, v in sorted(groups.items())))
    replayed = experiments.replay(bench_job["manifest"], history["values"])
    t.say(f"  benchmark {bench_job['experiment_id']}: stored {bench_job['manifest']['result_digest']}")
    t.say(f"  {'':<9} replayed {replayed['result_digest']}  (tolerance: exact)")
    cq17 = questions.answer(db, tenant, 17, now=clock.now(), decision_id=fresh["proposal_id"])["answer"]
    t.check(replayed["matches"] and cq17["reproducible"] and {"ontology", "graph", "evidence", "experiments", "decisions", "metrics"} <= set(groups),
            "deterministic replay matches exactly and the decision is reproducible from its id")
    t.say("\nDemonstration complete: all checks passed. No cloud or cluster was contacted and no real resource was changed.")
    (Path(args.data_dir) / "demo-transcript.txt").write_text("\n".join(t.lines) + "\n", encoding="utf-8")
    return 0


def exporter(db, loader, tenant) -> dict:
    """Experiment configurations and results, decision timelines and metric series for the reproducibility bundle."""
    from ucio.temporal import FixedClock
    files = {}
    for row in db.query("SELECT experiment_id FROM experiments WHERE tenant_id = ? AND status = 'succeeded' ORDER BY experiment_id", (tenant,)):
        exp = experiments.get(db, tenant, row["experiment_id"])
        files[f"experiments/{row['experiment_id']}/manifest.json"] = service.canonical_json(exp["manifest"])
        files[f"experiments/{row['experiment_id']}/result.json"] = service.canonical_json(exp["result"])
    governance = gov.Governance(db, FixedClock(loader.clock.now()))
    who = DEMO_PRINCIPALS["demo-freight-analyst"] if tenant == "demo-freight" else None
    if who is not None:
        for row in db.query("SELECT proposal_id FROM proposals WHERE tenant_id = ? ORDER BY created_at, proposal_id", (tenant,)):
            files[f"decisions/{row['proposal_id']}.json"] = service.canonical_json(governance.decision(who, row["proposal_id"]))
    series = []
    for s in db.query("SELECT series_id, resource_id, name, unit, origin, source FROM metric_series WHERE tenant_id = ? ORDER BY name, series_id", (tenant,)):
        pts = db.query("SELECT ts, value FROM metric_points WHERE tenant_id = ? AND series_id = ? ORDER BY ts", (tenant, s["series_id"]))
        series.append({**s, "points": [[p["ts"], p["value"]] for p in pts]})
    files["metrics/series.json"] = service.canonical_json({"data_label": "synthetic", "series": series})
    return files


def cmd_integrations(args) -> int:
    from ..integrations import matrix
    if args.markdown:
        print(matrix.as_markdown())
        return 0
    print(_table([[r["integration"], r["status"], r["capability"][:90]] for r in matrix.matrix()], ["integration", "status", "capability"]))
    print("\nno external system is contacted by any row; see docs/integrations/status.md")
    return 0


def cmd_score_labels(args) -> int:
    """Score the graph against a label file. The result is an acceptance result only if the labels are independent."""
    import json as _json
    from pathlib import Path

    from ..quality import corpus
    db, loader = cli.open_store(args)
    cli.ensure_loaded(db, loader)
    path = Path(args.labels)
    if not path.is_file() or path.stat().st_size > 50_000_000:
        print("label file not found or larger than 50 MB")
        return 2
    try:
        out = corpus.score(db, _json.loads(path.read_text()))
    except (corpus.LabelError, ValueError) as exc:
        print(f"label file refused: {exc}")
        return 2
    if args.json:
        cli.emit(out, args)
    else:
        inv, dep = out["inventory"], out["hard_dependencies"]
        pct = lambda v: "n/a (nothing labelled)" if v is None else f"{v:.1%}"  # noqa: E731
        print(out["claim_note"])
        print(f"labelled by: {out['provenance']['labelled_by'] or 'not stated'}; method: {out['provenance']['method'] or 'not stated'}")
        print(f"inventory: {inv['found']} of {inv['labelled']} labelled resources found, recall {pct(inv['recall'])}; "
              f"{inv['spurious_count']} unlabelled resources in scope (reported separately)")
        print(f"hard dependencies: precision {pct(dep['precision'])}, recall {pct(dep['recall'])} "
              f"({dep['true_positives']} of {dep['labelled']} labelled found; {len(dep['unresolved'])} unresolved)")
        print(_table([[name, f"{t['target']:.0%}", pct(t["measured"]), {True: "met", False: "NOT met", None: "n/a"}[t["met"]]]
                      for name, t in out["targets"].items()], ["target", "required", "measured", "result"]))
    return 0 if out["claimable"] else 3


def register(sub, common) -> None:
    p = sub.add_parser("score-labels", parents=[common], help="score inventory and hard dependencies against a labelled corpus")
    p.add_argument("labels", help="JSON label file (schema aci-labels-1); see docs/labelled-corpus.md")
    p.set_defaults(fn=cmd_score_labels)
    p = sub.add_parser("integrations", parents=[common], help="capability matrix of the optional integrations")
    p.add_argument("--markdown", action="store_true")
    p.set_defaults(fn=cmd_integrations)
    p = sub.add_parser("forecast", parents=[common], help="baseline demand forecast, or --evaluate for rolling-origin scores")
    p.add_argument("--horizon", type=int, default=900, choices=[300, 900, 3600])
    p.add_argument("--evaluate", action="store_true")
    p.set_defaults(fn=cmd_forecast)
    p = sub.add_parser("simulate", parents=[common], help="one seeded run of the reference scenario, or --replay <experiment id>")
    p.add_argument("--controller", default="fixed", choices=["fixed", "reactive", "forecast", "mpc"])
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--intervention", choices=["cache_down", "queue_down", "database_down"])
    p.add_argument("--replay")
    p.set_defaults(fn=cmd_simulate)
    p = sub.add_parser("compare", parents=[common], help="compare bounded replica plans for the reference scenario")
    p.add_argument("--seeds", type=int, default=2, choices=range(1, 6))
    p.set_defaults(fn=cmd_compare)
    p = sub.add_parser("benchmark", parents=[common], help="four-controller benchmark with matched seeds; writes the experiment report")
    p.add_argument("--out", default="experiments/benchmarks")
    p.add_argument("--seeds", type=int, default=5, choices=range(1, 21))
    p.add_argument("--skip-performance", action="store_true")
    p.set_defaults(fn=cmd_benchmark)
    p = sub.add_parser("demo", parents=[common], help="the full offline demonstration with assertions (simulated mode)")
    p.add_argument("--fresh", action="store_true")
    p.set_defaults(fn=cmd_demo)


cli.COMMANDS.append(register)
cli.EXPORTERS.append(exporter)
cli.EXPLAINERS["why-ten"] = why_ten
cli.EXPLAINERS["decision"] = explain_decision
