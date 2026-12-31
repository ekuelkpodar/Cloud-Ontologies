"""One command for the enterprise benchmark roll-up (enterprise brief W14).

    .venv/bin/python scripts/enterprise_benchmarks.py            # writes docs/enterprise/benchmarks/report.{json,md}
    .venv/bin/python scripts/enterprise_benchmarks.py --quick    # fewer samples; used by the test suite

It gathers the committed results of the other benchmark commands, takes a few measurements itself on the offline
demo estate, and lists every target the brief proposes. A target without real measured data is written as
NOT EVALUATED, with what would be needed. Everything measured here is synthetic and says so. Nothing is contacted.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "docs/enterprise/benchmarks"
STATUSES = ("measured", "NOT EVALUATED", "blocked")
VERDICTS = ("pass", "fail", "NOT EVALUATED", "no target")
SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema", "title": "Enterprise benchmark report", "type": "object", "additionalProperties": False,
    "required": ["schema", "environment", "results", "summary", "notes"],
    "properties": {
        "schema": {"const": "enterprise-benchmark-report/1"},
        "environment": {"type": "object", "required": ["commit", "python", "platform", "cpus", "dependencies"], "additionalProperties": False,
                        "properties": {"commit": {"type": "string"}, "python": {"type": "string"}, "platform": {"type": "string"}, "cpus": {"type": ["integer", "null"]},
                                       "dependencies": {"type": "object", "additionalProperties": {"type": "string"}}, "quick": {"type": "boolean"}}},
        "results": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["id", "workstream", "metric", "formula", "denominator", "unit", "value", "classification", "scope", "uncertainty", "configuration", "status",
                         "target", "verdict", "source"],
            "properties": {"id": {"type": "string"}, "workstream": {"type": "string", "pattern": "^W[0-9]{2}$"}, "metric": {"type": "string"}, "formula": {"type": "string"},
                           "denominator": {"type": ["string", "null"]}, "unit": {"type": "string"}, "value": {"type": ["number", "null"]},
                           "classification": {"enum": ["synthetic", "lab", "production", "none"]}, "scope": {"type": "string"}, "uncertainty": {"type": "string"},
                           "configuration": {"type": "object"}, "status": {"enum": list(STATUSES)}, "target": {"type": ["string", "null"]}, "verdict": {"enum": list(VERDICTS)},
                           "source": {"type": "string"}, "needed": {"type": "string"},
                           "interval_95": {"type": "array", "items": {"type": "number", "minimum": 0, "maximum": 1}, "minItems": 2, "maxItems": 2,
                                           "description": "Wilson score interval for a proportion, treating the cases as independent draws from the generator"}}}},
        "summary": {"type": "object"}, "notes": {"type": "array", "items": {"type": "string"}}}}


def wilson(successes: float, n: int, z: float = 1.959964) -> list[float]:
    """The Wilson score interval for a proportion of n independent cases, at 95% by default."""
    if n <= 0:
        raise ValueError("an interval needs at least one case")
    p = successes / n
    centre, half = p + z * z / (2 * n), z * ((p * (1 - p) + z * z / (4 * n)) / n) ** 0.5
    return [round(max(0.0, (centre - half) / (1 + z * z / n)), 6), round(min(1.0, (centre + half) / (1 + z * z / n)), 6)]


def repeated(fn, runs: int = 7) -> tuple[float, str, object]:
    """The median wall time of `runs` calls in ms, a sentence giving the range, and the last call's return value."""
    samples, last = [], None
    for _ in range(runs):
        start = time.perf_counter()
        last = fn()
        samples.append((time.perf_counter() - start) * 1000)
    samples.sort()
    return samples[len(samples) // 2], f"median of {runs} runs on one machine, range {samples[0]:.3g} to {samples[-1]:.3g} ms", last


def result(id_, workstream, metric, *, formula, unit, value=None, denominator=None, classification="synthetic", scope, uncertainty, configuration=None,
           status="measured", target=None, verdict="no target", source, needed=None, proportion_of: int | None = None) -> dict:
    """`proportion_of` is the number of cases a ratio was counted over; with it the result carries a 95% Wilson interval."""
    out = {"id": id_, "workstream": workstream, "metric": metric, "formula": formula, "denominator": denominator, "unit": unit,
           "value": None if value is None else round(float(value), 6), "classification": classification, "scope": scope, "uncertainty": uncertainty,
           "configuration": configuration or {}, "status": status, "target": target, "verdict": verdict, "source": source}
    if proportion_of is not None and value is not None:
        out["interval_95"] = wilson(float(value) * proportion_of, proportion_of)
    return out | ({"needed": needed} if needed else {})


def not_evaluated(id_, workstream, metric, target, needed, *, formula, unit="ratio", synthetic_note=None) -> dict:
    return result(id_, workstream, metric, formula=formula, unit=unit, classification="none", scope="no dataset", uncertainty="not applicable", status="NOT EVALUATED",
                  target=target, verdict="NOT EVALUATED", source="none", needed=needed + (f" {synthetic_note}" if synthetic_note else ""))


def _percentiles(samples_ms: list[float]) -> dict:
    ordered = sorted(samples_ms)

    def at(q):
        return ordered[min(len(ordered) - 1, int(q * len(ordered)))]
    return {"p50": statistics.median(ordered), "p95": at(0.95), "p99": at(0.99)}


def from_committed() -> list[dict]:
    out: list[dict] = []
    anomalies = json.loads((OUT / "structural-anomalies.json").read_text())
    cfg = {"held_out_seeds": anomalies["seeds"], "steps_scored": anomalies["steps_scored"]}
    for name, d in sorted(anomalies["detectors"].items()):
        for metric in ("precision", "recall"):
            if d[metric] is None:                                          # no labelled case for this detector: nothing to divide by
                out.append(not_evaluated(f"anomaly.{name}.{metric}", "W06", f"{metric} of detector {name}", None, "A labelled case for this detector; the evaluation has none.",
                                         formula="tp / (tp + fp)" if metric == "precision" else "tp / (tp + fn)"))
                continue
            out.append(result(f"anomaly.{name}.{metric}", "W06", f"{metric} of detector {name}", formula="tp / (tp + fp)" if metric == "precision" else "tp / (tp + fn)",
                              denominator=str(d["tp"] + (d["fp"] if metric == "precision" else d["fn"])), unit="ratio", value=d[metric],
                              scope="generated estates with injected changes, held-out seeds", configuration=cfg, source="docs/enterprise/benchmarks/structural-anomalies.json",
                              proportion_of=d["tp"] + (d["fp"] if metric == "precision" else d["fn"]),
                              uncertainty="labels come from the generator that made the changes, so recall is high by construction; the interval treats the cases as "
                                          "independent draws from that generator and says nothing about a real estate"))
    out.append(result("anomaly.false_positives_per_asset_step", "W06", "false positives per asset and step", formula="false positives / (assets × steps)",
                      denominator=str(anomalies["asset_steps"]), unit="per asset-step", value=anomalies["false_positives_per_asset_step"], scope="as above", configuration=cfg,
                      uncertainty="synthetic change mix; a real estate's mix is unknown", source="docs/enterprise/benchmarks/structural-anomalies.json"))
    for name, row in anomalies["gradual"]["spreads"].items():
        slug = name.replace(" steps, ", "_steps.").replace(" earlier steps given", "").replace(" ", "_")
        out.append(result(f"anomaly.gradual.{slug}.reported", "W06", f"slowly built concentration reported before it was complete: over {name}",
                          formula="cases reported / cases", denominator=str(row["cases"]), unit="ratio", value=row["reported"] / row["cases"], proportion_of=row["cases"],
                          scope="generated estates, nine new callers of one database, held-out seeds of their own",
                          configuration={"median_step_first_reported": row["median_step_first_reported"], "median_callers_arrived_by_then": row["median_callers_arrived_by_then"],
                                         "reported_on_other_nodes": row["concentration_reported_on_other_nodes"]},
                          source="docs/enterprise/benchmarks/structural-anomalies.json",
                          uncertainty="one shape of gradual change, generated; the rule sees only the earlier steps it is given"))
    replay = json.loads((OUT / "incident-replay.json").read_text())
    src = "docs/enterprise/benchmarks/incident-replay.json"
    by_construction = "labels come from the generator that injected the condition, so agreement is high by construction; not evidence about real incidents"
    cfg = {"held_out_seeds": replay["seeds"], "case_kinds": sorted(replay["per_case"])}
    out.append(result("incident.replay.leading_accuracy", "W10", "generated incidents whose supported leading hypothesis is the injected condition",
                      formula="correct leading hypotheses / replayed incidents", denominator=str(replay["cases"]), unit="ratio", value=replay["leading_accuracy"], proportion_of=replay["cases"],
                      scope="generated incidents with one injected condition, held-out seeds", configuration=cfg, source=src, uncertainty=by_construction))
    out.append(result("incident.replay.outcome_accuracy", "W10", "generated incidents that end in the outcome the design calls for",
                      formula="expected outcomes / replayed incidents", denominator=str(replay["cases"]), unit="ratio", value=replay["outcome_accuracy"], proportion_of=replay["cases"],
                      scope="as above", configuration=cfg, source=src, uncertainty=by_construction))
    out.append(result("incident.replay.false_attributions", "W10", "incidents with no recorded cause in scope that did not end in abstention",
                      formula="count", denominator=str(replay["cases_without_a_cause_in_scope"]), unit="count", value=replay["false_attributions"],
                      scope="as above", configuration=cfg, source=src, uncertainty=by_construction))
    for name, spot in sorted(replay["known_blind_spots"].items()):
        out.append(result(f"incident.replay.blind_spot.{name}.missed", "W10", f"real cause missed when {spot['why']}", formula="causes not found / cases",
                          denominator=str(spot["cases"]), unit="ratio", value=spot["cause_missed"] / spot["cases"], proportion_of=spot["cases"], scope="generated incidents where the records cannot show the cause",
                          configuration={"abstained": spot["abstained"], "named_something_else": spot["named_something_else"]}, source=src,
                          uncertainty="a designed limit, shown on generated cases: the advice sees only recorded health within four steps"))
    scale = json.loads((OUT / "graph-scale.json").read_text())
    for tier, t in sorted(scale["tiers"].items(), key=lambda kv: int(kv[0])):
        if t.get("status") != "measured":
            out.append(result(f"graph.{tier}.status", "W05", f"graph tier {tier} nodes", formula="tier completed", unit="boolean", status="blocked", classification="none",
                              scope="not run", uncertainty="not applicable", source="docs/enterprise/benchmarks/graph-scale.json", needed=str(t.get("reason", "see file"))))
            continue
        for query, q in sorted(t["queries"].items()):
            out.append(result(f"graph.{tier}.{query}.p95", "W05", f"{query} at {int(tier):,} nodes, 95th percentile", formula="95th percentile of per-query wall time",
                              denominator=str(q["count"]), unit="ms", value=q["p95_ms"], scope=f"generated graph, {t['edges']:,} edges, one process, {scale['machine']['cpus']} CPUs",
                              uncertainty="one machine, one run; generated graph, not an observed estate", configuration={"seed": t["seed"], "truncated": q["truncated"]},
                              source="docs/enterprise/benchmarks/graph-scale.json"))
        for name, count in (("failure_domains", "failure_domains"), ("redundancy", "redundancy_sets")):
            whole = t.get("whole_graph", {})
            if f"{name}_s" in whole:
                out.append(result(f"graph.{tier}.{name}.wall", "W05", f"{name.replace('_', ' ')} query at {int(tier):,} nodes", formula="wall time of one whole-graph answer", unit="ms",
                                  value=whole[f"{name}_s"] * 1000, scope=f"generated graph, {t['edges']:,} edges, one process, {scale['machine']['cpus']} CPUs",
                                  uncertainty="one machine, one run; generated graph, not an observed estate; a runtime, not a statement about resilience",
                                  configuration={"seed": t["seed"], "truncated": whole[f"{name}_truncated"], "found": whole[count], "budget_s": whole["whole_graph_budget_s"]},
                                  source="docs/enterprise/benchmarks/graph-scale.json"))
        out.append(result(f"graph.{tier}.peak_rss", "W05", f"peak resident memory at {int(tier):,} nodes", formula="peak RSS of the benchmark process", unit="MiB",
                          value=t["peak_rss_mb"], scope="generation, adjacency and queries together", uncertainty="one run", source="docs/enterprise/benchmarks/graph-scale.json"))
    report = ROOT / "experiments/benchmarks/report.json"
    if report.exists():
        horizons = json.loads(report.read_text())["forecast_evaluation"]["horizons"]
        for h in horizons:
            evaluated = [m for m in h["models"] if m.get("test", {}).get("defined")]
            if evaluated:
                best = min(evaluated, key=lambda m: m["test"]["wape"])
                out.append(result(f"forecast.wape.{h['horizon_s']}s", "W04", f"forecast WAPE at {h['horizon_s']} s, best simple model ({best['model']})",
                                  formula="sum |actual − forecast| / sum |actual| on the test split", denominator=str(best["test"]["n"]), unit="ratio", value=best["test"]["wape"],
                                  scope="synthetic demand series of the demo scenario", uncertainty="one synthetic series; says nothing about real demand", target="≤ 0.15 on meaningful held-out data",
                                  verdict="NOT EVALUATED", source="experiments/benchmarks/report.json (make benchmark)",
                                  needed="The target is about real held-out demand. The synthetic value is reported and is not a verdict."))
    else:
        out.append(result("forecast.wape", "W04", "forecast WAPE of the simple models", formula="sum |actual − forecast| / sum |actual| on the test split", unit="ratio",
                          status="blocked", classification="none", scope="not run", uncertainty="not applicable", source="experiments/benchmarks/report.json",
                          needed="The report of `make benchmark` was not found here (a container image may leave `experiments/` out). Run `make benchmark` first."))
    return out


def ingestion(quick: bool) -> list[dict]:
    """Envelopes through the HTTP ingestion route into a fresh store: accepted per second, and a repeat of the same batches."""
    from fastapi.testclient import TestClient

    from aci.api.app import create_app
    from tests.conftest import T, auth
    from tests.integration.test_ingest_log import pod
    api, operator = TestClient(create_app(load_demo=True)), auth("demo-freight-operator")      # its own store: this writes inventory
    batches, size = (3, 20) if quick else (20, 50)
    sent = [{"envelopes": [pod(f"bench-{b}-{i}", T("10:00")) for i in range(size)], "classification": "inventory"} for b in range(batches)]
    scope = "in-process test client, one writer, a fresh SQLite store holding the demo estate; generated pod observations"
    caveat = "one run on one machine; no network, no broker, no concurrent writers and not PostgreSQL, so this is not a throughput figure for a deployment"
    out, total = [], batches * size
    for name, metric, expect in (("first", "new envelopes logged and applied", "published"), ("repeat", "the same envelopes sent again and recognized as repeats", "repeated")):
        start, counted, waiting = time.perf_counter(), 0, 0
        for batch in sent:
            body = api.post("/v1/ingest/events", json=batch, headers=operator)
            assert body.status_code == 202, body.text
            counted, waiting = counted + body.json()[expect], body.json()["health"]["waiting"]
        seconds = time.perf_counter() - start
        assert counted == total and waiting == 0, (name, counted, waiting)                  # every envelope is accounted for, and none is left waiting
        out.append(result(f"ingest.http.{name}.rate", "W02", f"{metric}, per second", formula="envelopes / wall seconds, each batch logged and applied before the reply",
                          denominator=str(total), unit="envelopes/s", value=total / seconds, scope=scope, configuration={"batches": batches, "batch_size": size},
                          uncertainty=caveat, source="this script"))
    return out


def measured_here(quick: bool) -> list[dict]:
    from fastapi.testclient import TestClient

    from aci.api.app import create_app
    from aci.twin import cascade, optimize
    from tests.conftest import Ids, auth
    out: list[dict] = []
    api, analyst, operator, ids = TestClient(create_app(load_demo=True)), auth("demo-freight-analyst"), auth("demo-freight-operator"), Ids()
    n = 15 if quick else 100
    routes = {"inventory": ("/v1/resources", analyst), "resource": (f"/v1/resources/{ids.booking}", analyst), "posture_rules": ("/v1/posture/rules", operator),
              "runbooks": ("/v1/runbooks", analyst)}
    for name, (url, headers) in routes.items():
        assert api.get(url, headers=headers).status_code == 200, url                              # warm, and proves the route answers
        samples = []
        for _ in range(n):
            start = time.perf_counter()
            api.get(url, headers=headers)
            samples.append((time.perf_counter() - start) * 1000)
        for q, v in _percentiles(samples).items():
            out.append(result(f"api.{name}.{q}", "W15", f"GET {url.replace(ids.booking, '{id}')} {q}, warm", formula=f"{q} of wall time per request", denominator=str(n), unit="ms",
                              value=v, scope="in-process test client on the demo estate (SQLite, no network, no concurrency)", configuration={"samples": n},
                              uncertainty="in-process timing excludes network, TLS and a real server; not a service-level measurement", source="this script"))
    took, spread, response = repeated(lambda: api.post("/v1/posture/evaluations", json={}, headers=operator))
    evaluation = response.json()
    out.append(result("posture.evaluation.wall", "W11", "posture evaluation of the demo estate", formula="median wall time of one evaluation", unit="ms",
                      value=took, scope="demo estate, nine rules", uncertainty=spread, configuration={"runs": 7}, source="this script"))
    out.append(result("posture.decided_share", "W11", "share of applicable checks that reached pass or fail", formula="(pass + fail) / (pass + fail + unknown + stale)",
                      denominator=str(evaluation["total"]), unit="ratio", value=evaluation["summary"]["decided_share"], scope="demo estate",
                      uncertainty="a coverage figure for the fixtures; the rest is unknown because the fact is not recorded", source="this script"))
    out += ingestion(quick)
    width = 30 if quick else 200
    nodes = [{"id": f"n{i}"} for i in range(width)]
    model = {"schema": cascade.SCHEMA, "nodes": nodes, "groups": [], "dependencies": [{"from": f"n{i}", "to": f"n{i // 2}", "delay_s": 1} for i in range(1, width)]}
    took, spread, sim = repeated(lambda: cascade.simulate(model, {"horizon_s": 600, "mechanisms": ["reachability"], "shocks": [{"node": "n0", "at_s": 10}]}))
    out.append(result("cascade.simulate.wall", "W08", f"cascade simulation of a {width}-node dependency tree", formula="median wall time of one deterministic run", unit="ms",
                      value=took, scope="generated tree, root failure, reachability only", configuration={"nodes": width, "runs": sim["runs"], "timed_runs": 7},
                      uncertainty=f"{spread}; a runtime, not an accuracy figure", source="this script"))
    problem = {"schema": optimize.SCHEMA, "currency": "USD",
               "variables": [{"id": "api.replicas", "type": "replicas", "current": 6, "min": 2, "max": 14, "step": 1, "unit_cost": 0.10, "max_step": 4}],
               "stages": [{"id": "api", "capacity": [{"variable": "api.replicas", "coef": 50}], "service_time_s": 0.02, "max_utilization": 0.8, "unit": "api.replicas"}],
               "demand": {"rate": 300, "scenarios": [{"name": "nominal", "factor": 1.0}, {"name": "+20%", "factor": 1.2}]}, "constraints": []}
    try:
        took, spread, plan = repeated(lambda: optimize.plan(problem))
        out.append(result("planner.plan.wall", "W09", "resource plan for a one-variable problem", formula="median wall time of one plan", unit="ms", value=took,
                          scope="hand-written problem", configuration={"status": plan["status"], "timed_runs": 7}, uncertainty=f"{spread}; a runtime, not a savings figure", source="this script"))
    except optimize.Invalid as exc:
        out.append(result("planner.plan.wall", "W09", "resource plan for a one-variable problem", formula="wall time of one plan", unit="ms", status="blocked", classification="none",
                          scope="hand-written problem", uncertainty="not applicable", source="this script", needed=f"the benchmark problem was refused: {exc}"))
    return out


def targets() -> list[dict]:
    return [
        not_evaluated("target.inventory_recall", "W01", "inventory recall", "≥ 0.99 on an independent in-scope corpus", formula="resources found / resources independently listed",
                      needed="An independently labeled inventory of an authorized estate. Fixture replays measure the mapper against its own fixtures only."),
        not_evaluated("target.dependency_precision", "W05", "hard-dependency precision", "≥ 0.95", formula="true dependency edges reported / edges reported",
                      needed="Dependency labels created independently of the mapper, on authorized or permissively licensed data."),
        not_evaluated("target.dependency_recall", "W05", "hard-dependency recall", "≥ 0.90", formula="true dependency edges reported / true dependency edges",
                      needed="The same independent labels."),
        not_evaluated("target.twin_p95_error", "W04", "95th-percentile relative error of the twin", "≤ 0.20", formula="95th percentile of |modeled − measured| / measured",
                      needed="Measured latency and throughput from an authorized system. The calibration code runs on synthetic series only."),
        not_evaluated("target.cost_improvement", "W09", "cost improvement over a feasible reactive baseline", "≥ 0.15 with no worse service objectives",
                      formula="(baseline cost − plan cost) / baseline cost", needed="Measured cost and service data. `make benchmark` compares controllers on one simulated scenario, which is not a savings claim."),
        not_evaluated("target.security_finding_accuracy", "W11", "posture finding precision and recall", None, formula="against independently labeled findings",
                      needed="An independently labeled posture corpus. The rules are tested for correct answers on fixtures, not for accuracy on an estate."),
        not_evaluated("target.incident_recommendation_accuracy", "W10", "share of incidents with an acceptable recommendation or abstention", None,
                      formula="acceptable outcomes / replayed incidents", needed="A reviewed incident replay corpus.",
                      synthetic_note="The replay of generated incidents is reported separately and is not scored against this."),
        not_evaluated("target.unauthorized_mutations", "W13", "unauthorized mutations observed", "0", unit="count", formula="mutations without a passed admission",
                      needed="A lab run. In the test suite every refused case dispatches nothing, which is a property of the tests, not an observation of a system."),
        not_evaluated("target.ingestion_throughput", "W02", "ingestion throughput and recovery time", None, unit="events/s", formula="events committed / second under load",
                      needed="A load run against a deployed store and broker; none is deployed.",
                      synthetic_note="The in-process, single-writer rate on SQLite is reported separately and is not scored against this."),
    ]


def environment(quick: bool) -> dict:
    try:
        commit = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        commit = "unknown"
    deps = {}
    for name in ("numpy", "scipy", "networkx", "fastapi", "pydantic", "rdflib"):
        try:
            deps[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            deps[name] = "not installed"
    return {"commit": commit, "python": platform.python_version(), "platform": platform.platform(), "cpus": os.cpu_count(), "dependencies": deps, "quick": quick}


def build(quick: bool = False) -> dict:
    results = from_committed() + measured_here(quick) + targets()
    by_status = {s: sum(r["status"] == s for r in results) for s in STATUSES}
    with_target = [r for r in results if r["target"]]
    return {"schema": "enterprise-benchmark-report/1", "environment": environment(quick), "results": results,
            "summary": {"results": len(results), "by_status": by_status, "by_classification": {c: sum(r["classification"] == c for r in results) for c in ("synthetic", "lab", "production", "none")},
                        "targets": len(with_target), "targets_passed": sum(r["verdict"] == "pass" for r in with_target),
                        "targets_not_evaluated": sum(r["verdict"] == "NOT EVALUATED" for r in with_target)},
            "notes": ["Every measured value here is synthetic: generated graphs, generated changes, a simulated scenario or the offline demo estate.",
                      "No target proposed in the brief is evaluated, because each needs independent or measured data that does not exist here.",
                      "Figures from other benchmark commands are copied from their committed result files, at the commit those files were made; rerun those commands to refresh them.",
                      "Where a ratio was counted over generated cases it carries a 95% Wilson interval. The interval describes sampling from the generator only.",
                      "Timings are from one machine and are not service-level measurements. Three are medians of 7 runs with their range; the scale and ingestion timings are single runs."]}


def markdown(report: dict) -> str:
    env, s = report["environment"], report["summary"]
    lines = ["<!-- GENERATED by scripts/enterprise_benchmarks.py — do not edit -->", "", "# Enterprise benchmark roll-up", "",
             f"Commit `{env['commit'][:12]}` · Python {env['python']} · {env['cpus']} CPUs · " + ", ".join(f"{k} {v}" for k, v in sorted(env["dependencies"].items())), "",
             f"{s['results']} results: {s['by_status']['measured']} measured (all synthetic), {s['by_status']['NOT EVALUATED']} not evaluated, {s['by_status']['blocked']} blocked. "
             f"Targets with a verdict: {s['targets_passed']} passed, {s['targets_not_evaluated']} of {s['targets']} NOT EVALUATED.", ""]
    lines += [f"- {n}" for n in report["notes"]] + ["", "## Targets", "", "| Workstream | Metric | Target | Verdict | What is needed |", "|---|---|---|---|---|"]
    for r in report["results"]:
        if r["verdict"] == "NOT EVALUATED":
            value = f" (synthetic value {r['value']:g})" if r["value"] is not None else ""
            lines.append(f"| {r['workstream']} | {r['metric']}{value} | {r['target'] or 'none set'} | **NOT EVALUATED** | {r.get('needed', '')} |")
    lines += ["", "## Measured (synthetic)", "", "| Workstream | Metric | Value | Unit | n | Scope | Source |", "|---|---|---|---|---|---|---|"]
    for r in report["results"]:
        if r["status"] == "measured" and r["verdict"] != "NOT EVALUATED":
            interval = f" (95% interval {r['interval_95'][0]:.3g} to {r['interval_95'][1]:.3g})" if "interval_95" in r else ""
            lines.append(f"| {r['workstream']} | {r['metric']} | {r['value']:g}{interval} | {r['unit']} | {r['denominator'] or ''} | {r['scope']} | {r['source']} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    report = build(args.quick)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "report.json").write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    (args.out / "report.md").write_text(markdown(report))
    (args.out / "result.schema.json").write_text(json.dumps(SCHEMA, indent=1) + "\n")
    print(json.dumps(report["summary"]))


if __name__ == "__main__":
    main()
