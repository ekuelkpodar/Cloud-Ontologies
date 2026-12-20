#!/usr/bin/env python3
"""Cross-check the network-dynamics adapter against a really installed `unde` package.

Run by scripts/unde-crosscheck.sh inside an isolated environment that has `unde` but none of this project's
dependencies, so the adapter module is loaded by file path (it needs only the standard library).
Usage: unde_live_check.py <adapter .py> <export .json>
"""
import importlib.util
import json
import sys

import numpy as np
import unde

spec = importlib.util.spec_from_file_location("unde_adapter", sys.argv[1])
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)

caps = adapter.validate_capabilities()
assert caps["installed"], "unde is not importable in this environment"
print(f"unde {caps['installed_version']} installed; adapter inspected {caps['inspected']['version']}; "
      f"version mismatch: {caps.get('version_mismatch', False)}")
cases = [("mm1-sojourn", {"arrival_rps": 20, "service_rps": 25}), ("mm1-sojourn", {"arrival_rps": 5, "service_rps": 25}),
         ("erlang-b", {"offered_erlangs": 2.0, "servers": 2}), ("erlang-b", {"offered_erlangs": 7.5, "servers": 10})]
for model, params in cases:
    r = adapter.run_experiment(model, params)
    assert r["engine"] == "unde", r.get("unde_error")
    assert r["relative_difference"] < 1e-9, r
    assert adapter.import_results(r)["engine"] == "unde"
    print(f"  {model} {params}: unde {r['result']} vs local reference {r['reference']} (relative difference {r['relative_difference']:.1e})")
export = json.load(open(sys.argv[2]))
if export["alternative_groups"]:
    try:
        adapter.static_graph_arguments(export)
        raise SystemExit("lossy flattening was not refused")
    except adapter.Unsupported:
        print(f"  refused to flatten {len(export['alternative_groups'])} primary/fallback group(s) into plain edges")
args = adapter.static_graph_arguments({**export, "alternative_groups": []}, impact=True)
graph = unde.StaticGraph.from_edges(args["n_nodes"], np.array(args["src"]), np.array(args["dst"]), directed=True)
assert graph.n_edges == len(set(zip(args["src"], args["dst"], strict=True)))
print(f"  StaticGraph.from_edges accepted the integer export: {args['n_nodes']} nodes, {graph.n_edges} directed edges (provider → consumer)")
print("cross-check passed")
