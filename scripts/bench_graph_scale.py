"""Measure the sparse graph queries on generated estates of several sizes (enterprise brief W05, W14).

    .venv/bin/python scripts/bench_graph_scale.py --tiers 10000 100000 1000000 --out docs/enterprise/benchmarks/graph-scale.json

Each tier runs in its own process, so its peak memory is its own. The graph is generated (aci.graph.sparse.synthetic),
not observed: the figures describe this code on this machine on that shape, nothing else. A tier that fails or is
skipped is recorded as such and is never replaced by a smaller tier's result.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import subprocess
import sys
import time
from pathlib import Path


def percentiles(samples: list[float]) -> dict:
    import numpy as np
    a = np.array(samples) * 1000.0
    return {"count": len(samples), "p50_ms": round(float(np.percentile(a, 50)), 3), "p95_ms": round(float(np.percentile(a, 95)), 3),
            "p99_ms": round(float(np.percentile(a, 99)), 3), "max_ms": round(float(a.max()), 3)}


def one_tier(n: int, seed: int, queries: int) -> dict:
    import numpy as np

    from aci.graph import sparse
    from aci.graph.sparse import Budget

    t = time.perf_counter()
    s = sparse.synthetic(n, seed=seed)
    generate_s = time.perf_counter() - t
    t = time.perf_counter()
    for direction in ("out", "in", "both"):
        s.adjacency(direction)
    s.adjacency("out", ("service",))
    s.adjacency("in", ("service",))
    index_s = time.perf_counter() - t
    rng = np.random.default_rng(seed + 1)
    services = np.flatnonzero(s.cls == s.classes.index("Service"))
    budget = Budget(max_nodes=50_000, max_seconds=2.0)
    timings: dict[str, list[float]] = {k: [] for k in ("neighborhood_2_hops_any_layer", "relied_on_by_service_layer", "relies_on_all_layers", "shortest_path_service_layer",
                                                             "relied_on_by_top_hubs_all_layers")}
    truncated = dict.fromkeys(timings, 0)
    sizes: dict[str, list[int]] = {k: [] for k in timings}

    def record(name, result, size):
        timings[name].append(result["seconds"])
        truncated[name] += result["truncated"]
        sizes[name].append(size)
    for node in rng.integers(0, s.n, queries).tolist():
        r = sparse.reach(s, node, direction="both", depth=2, budget=budget)
        record("neighborhood_2_hops_any_layer", r, r["count"])
    for node in rng.choice(services, queries).tolist():
        r = sparse.reach(s, node, direction="in", layers=("service",), budget=budget)
        record("relied_on_by_service_layer", r, r["count"])
        r = sparse.reach(s, node, direction="out", budget=budget)
        record("relies_on_all_layers", r, r["count"])
    found = 0
    for a in rng.choice(services, queries).tolist():
        relied = sparse.reach(s, a, direction="out", layers=("service",), budget=budget)["nodes"]
        b = relied[-1] if relied else int(rng.choice(services))                                  # a farthest thing it relies on, so a path exists
        r = sparse.shortest_path(s, a, b, layers=("service",), budget=budget)
        record("shortest_path_service_layer", r, r["visited"])
        found += r["found"]
    hubs = [row["node"] for row in sparse.dependents_ranking(s, top=min(50, queries))["ranking"]]
    for node in hubs:
        r = sparse.reach(s, node, direction="in", budget=budget)                                 # everything that relies on a hub, through every layer
        record("relied_on_by_top_hubs_all_layers", r, r["count"])
    t = time.perf_counter()
    parts = sparse.components(s)
    components_s = time.perf_counter() - t
    t = time.perf_counter()
    ranking = sparse.dependents_ranking(s, top=10)
    ranking_s = time.perf_counter() - t
    whole = Budget(max_nodes=s.n, max_seconds=60.0)                                              # whole-graph answers get a minute, and say if that cut them short
    t = time.perf_counter()
    domains = sparse.failure_domains(s, budget=whole)
    domains_s = time.perf_counter() - t
    t = time.perf_counter()
    copies = sparse.redundancy(s, member_classes=("Pod",), budget=whole)                           # the generator's interchangeable members are its pods
    copies_s = time.perf_counter() - t
    try:
        sparse.bottlenecks(s)
        betweenness = "offered"
    except sparse.Unsupported as exc:
        betweenness = f"unsupported: {exc}"
    summary = s.summary()
    return {"status": "measured", "nodes": s.n, "edges": s.m, "mean_out_degree": summary["mean_out_degree"], "max_in_degree": summary["max_in_degree"],
            "edge_density": s.m / (s.n * (s.n - 1)), "edges_by_layer": summary["edges_by_layer"], "seed": seed, "snapshot_key": s.key,
            "generate_s": round(generate_s, 3), "build_adjacency_s": round(index_s, 3),
            "array_bytes": int(sum(a.nbytes for a in (s.src, s.dst, s.predicate, s.layer, s.weight, s.cls))),
            "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
            "queries": {name: percentiles(values) | {"truncated": truncated[name], "mean_result_size": round(sum(sizes[name]) / len(sizes[name]), 1)}
                        for name, values in timings.items()},
            "paths_found": found, "budget": {"max_nodes": budget.max_nodes, "max_seconds": budget.max_seconds},
            "whole_graph": {"components_s": round(components_s, 3), "components": parts["components"], "cycles": parts["cycles"],
                            "dependents_ranking_s": round(ranking_s, 3), "top_direct_dependents": ranking["ranking"][0]["direct_dependents"],
                            "failure_domains_s": round(domains_s, 3), "failure_domains": domains["domains"], "failure_domains_truncated": domains["truncated"],
                            "redundancy_s": round(copies_s, 3), "redundancy_sets": copies["sets"], "redundancy_truncated": copies["truncated"],
                            "whole_graph_budget_s": whole.max_seconds},
            "betweenness": betweenness, "exactness": "all queries exact unless counted under truncated; betweenness as stated"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tiers", type=int, nargs="+", default=[10_000, 100_000, 1_000_000])
    parser.add_argument("--queries", type=int, default=300)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--one", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.one:
        print(json.dumps(one_tier(args.one, args.seed, args.queries)))
        return 0
    import numpy
    import scipy
    report = {"what": "sparse graph queries on generated estates", "generated_not_observed": True, "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "machine": {"cpus": os.cpu_count(), "memory_gb": round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1),
                          "platform": platform.platform(), "python": platform.python_version(), "numpy": numpy.__version__, "scipy": scipy.__version__},
              "queries_per_kind": args.queries, "tiers": {}}
    for n in args.tiers:
        run = subprocess.run([sys.executable, __file__, "--one", str(n), "--seed", str(args.seed), "--queries", str(args.queries)], capture_output=True, text=True)
        report["tiers"][str(n)] = json.loads(run.stdout) if run.returncode == 0 else {"status": "failed", "nodes": n, "error": run.stderr.strip().splitlines()[-1][:300] if run.stderr.strip() else f"exit {run.returncode}"}
        print(n, report["tiers"][str(n)]["status"], file=sys.stderr)
    text = json.dumps(report, indent=1) + "\n"
    if args.out:
        args.out.write_text(text)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
