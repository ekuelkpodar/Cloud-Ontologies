"""Adapter towards the sibling Network Dynamics Engine (`unde`), see docs/integrations/inspection-2026-12-20.md.

Local interface names: export_snapshot, validate_capabilities, run_experiment, import_results.

Only two models have matching semantics with the local queueing reference (an M/M/1 cross-check and an Erlang-B loss
cross-check). Everything else returns ``unsupported``. When `unde` is not importable the analytic *local reference* is
returned and labelled as such; it is never presented as an `unde` result. Network statistics are exploratory and are
kept apart from intervention predictions.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any

ADAPTER_VERSION = "unde-adapter-0.1"
INSPECTED_UNDE = {"package": "unde", "version": "0.1.0", "commit": "1588dfdc84063fc3b31226ce82ebac772f381cec"}
SUPPORTED = {
    "mm1-sojourn": "mean time in system of one M/M/1 queue (UNDE analytic.supermarket_expected_time with choices=1)",
    "erlang-b": "blocking probability of an M/M/c/c loss system (UNDE analytic.erlang_b)",
}
EXPLORATORY = {"reverse-reachability": "which consumers can reach a provider over declared dependencies; "
                                       "connectivity is not evidence of service availability"}


class Unsupported(ValueError):
    pass


def _installed():
    try:
        import unde  # type: ignore
    except Exception:
        return None
    return unde


def export_snapshot(view, predicate: str = "dependsOn") -> dict:
    """Integer-indexed edge list for `StaticGraph.from_edges(n, src, dst, directed=True)`.

    Stored direction is consumer → provider. ``impact_*`` arrays are the same edges reversed (provider → consumer), which is
    the direction to traverse when examining downstream effects of a provider failure. The id ↔ index map stays here: the
    engine only sees integers, so no identifier, name or tenant leaves the adapter.
    """
    ids = sorted(view.nodes)
    index = {rid: i for i, rid in enumerate(ids)}
    pairs: dict[tuple[int, int], list[dict]] = {}
    alternatives: list[dict] = []
    for e in view.edges:
        if e["predicate"] != predicate or e["subject_id"] not in index or e["object_id"] not in index:
            continue
        key = (index[e["subject_id"]], index[e["object_id"]])
        pairs.setdefault(key, []).append(e)
        fallback = e["value"].get("fallback_id")
        if fallback:
            alternatives.append({"consumer": key[0], "primary": key[1], "fallback": index.get(fallback),
                                 "condition": e["value"].get("condition"), "assertion_id": e["assertion_id"]})
    keys = sorted(pairs)
    body: dict[str, Any] = {
        "adapter": ADAPTER_VERSION, "directed": True, "n_nodes": len(ids), "predicate": predicate,
        "direction": "consumer_to_provider", "src": [k[0] for k in keys], "dst": [k[1] for k in keys],
        "impact_direction": "provider_to_consumer", "impact_src": [k[1] for k in keys], "impact_dst": [k[0] for k in keys],
        "edge_assertions": [[c["assertion_id"] for c in pairs[k]] for k in keys],
        "merged_parallel_claims": sum(len(v) - 1 for v in pairs.values()),
        "alternative_groups": alternatives,
        # dependency semantics per edge, aligned with src/dst: every strength the parallel statements give (more than one
        # value means the sources disagree; the engine must not pick one silently) and whether any is conditional
        "edge_strengths": [sorted({str(c["value"].get("strength") or "unspecified") for c in pairs[k]}) for k in keys],
        "edge_conditional": [any(bool(c["value"].get("condition")) for c in pairs[k]) for k in keys],
        "valid_at": view.valid_at, "known_at": view.known_at,
        "units": {"time": "UTC, ISO 8601", "trace_offset": "s since the trace's start", "edges": "unweighted (presence of a statement)",
                  "values": "each trace states its own unit; none is converted"},
        "workload_trace": workload_trace(view, index),
    }
    body["digest"] = "sha256:" + hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return {**body, "index_to_id": ids}


MAX_TRACE_POINTS = 500


def workload_trace(view, index: dict[str, int]) -> list[dict]:
    """Measured series of the nodes in the export, as known at the view's knowledge time and up to its valid time.
    A node is named by its index only. Values keep the unit the source reported; nothing is resampled or filled."""
    from ucio.temporal import parse_ts
    out = []
    series = view.db.query("SELECT series_id, resource_id, name, unit, origin FROM metric_series WHERE tenant_id = ? ORDER BY name, series_id",
                           (view.tenant_id,))
    for s in series:
        node = index.get(view.canonical(s["resource_id"]))
        if node is None:
            continue
        rows = view.db.query("SELECT ts, value FROM metric_points WHERE tenant_id = ? AND series_id = ? AND ts <= ? AND received_at <= ? ORDER BY ts",
                             (view.tenant_id, s["series_id"], view.valid_at, view.known_at))
        if not rows:
            continue
        truncated = len(rows) > MAX_TRACE_POINTS
        rows = rows[-MAX_TRACE_POINTS:]
        start = parse_ts(rows[0]["ts"])
        out.append({"node": node, "name": s["name"], "unit": s["unit"], "origin": s["origin"], "start": rows[0]["ts"],
                    "truncated_to_last": MAX_TRACE_POINTS if truncated else None,
                    "points": [[round((parse_ts(r["ts"]) - start).total_seconds(), 3), r["value"]] for r in rows]})
    return sorted(out, key=lambda t: (t["node"], t["name"]))


def static_graph_arguments(export: dict, *, impact: bool = False) -> dict:
    """Arguments for StaticGraph.from_edges. Refuses when fallback groups would be flattened into plain edges."""
    if export["alternative_groups"]:
        raise Unsupported("the snapshot has primary/fallback dependency groups; a plain edge list would lose them "
                          f"({len(export['alternative_groups'])} group(s)). Refusing a lossy transformation.")
    a, b = ("impact_src", "impact_dst") if impact else ("src", "dst")
    return {"n_nodes": export["n_nodes"], "src": export[a], "dst": export[b], "directed": True}


def validate_capabilities(model: str | None = None) -> dict:
    unde = _installed()
    out = {"adapter": ADAPTER_VERSION, "inspected": INSPECTED_UNDE, "installed": unde is not None,
           "installed_version": getattr(unde, "__version__", None) if unde else None,
           "supported_models": SUPPORTED, "exploratory": EXPLORATORY,
           "unsupported_examples": {"jackson-network": "blocked upstream (PM-038)", "mmc-delay": "no M/M/c delay model upstream",
                                    "service-availability": "graph connectivity is not evidence of availability"}}
    if unde is not None and getattr(unde, "__version__", INSPECTED_UNDE["version"]) != INSPECTED_UNDE["version"]:
        out["version_mismatch"] = True
    if model is not None:
        out["model"] = model
        out["status"] = "supported" if model in SUPPORTED else "unsupported"
    return out


def _mm1(arrival: float, service: float) -> float:
    if not 0 < arrival < service:
        raise Unsupported("M/M/1 needs 0 < arrival rate < service rate (stable queue)")
    return 1.0 / (service - arrival)


def _erlang_b(offered: float, circuits: int) -> float:
    if offered <= 0 or circuits < 1:
        raise Unsupported("Erlang-B needs offered load > 0 and at least one server")
    b = 1.0
    for k in range(1, circuits + 1):
        b = offered * b / (k + offered * b)
    return b


def run_experiment(model: str, params: dict, *, seed: int = 0) -> dict:
    """Returns a result envelope. ``engine`` says who computed it: ``unde`` or ``local-reference``."""
    if model not in SUPPORTED:
        return {"status": "unsupported", "model": model, "adapter": ADAPTER_VERSION,
                "reason": "no model with matching semantics in the inspected UNDE revision"}
    try:
        if model == "mm1-sojourn":
            arrival, service = float(params["arrival_rps"]), float(params["service_rps"])
            reference = {"mean_sojourn_s": _mm1(arrival, service)}
        else:
            offered, circuits = float(params["offered_erlangs"]), int(params["servers"])
            reference = {"blocking_probability": _erlang_b(offered, circuits)}
    except (KeyError, TypeError) as exc:
        return {"status": "invalid", "model": model, "adapter": ADAPTER_VERSION, "reason": f"missing or malformed parameter: {exc}"}
    except Unsupported as exc:
        return {"status": "unsupported", "model": model, "adapter": ADAPTER_VERSION, "reason": str(exc)}
    out = {"status": "ok", "model": model, "adapter": ADAPTER_VERSION, "seed": seed, "params": dict(params),
           "engine": "local-reference", "label": "local analytic reference — NOT an UNDE result", "result": reference}
    unde = _installed()
    if unde is not None:
        try:
            if model == "mm1-sojourn":
                rho = arrival / service  # UNDE time unit is 1/service-rate
                value = {"mean_sojourn_s": float(unde.analytic.supermarket_expected_time(rho, 1)) / service}
            else:
                value = {"blocking_probability": float(unde.analytic.erlang_b(offered, circuits))}
            key = next(iter(value))
            out.update(engine="unde", label=f"UNDE {getattr(unde, '__version__', '?')} analytic helper", result=value,
                       reference=reference, relative_difference=abs(value[key] - reference[key]) / max(abs(reference[key]), 1e-12))
        except Exception as exc:  # the installed API differs from the inspected one
            out["unde_error"] = f"{type(exc).__name__}: {exc}"[:200]
    out["provenance"] = {"inspected": INSPECTED_UNDE, "digest": "sha256:" + hashlib.sha256(
        json.dumps([model, params, seed, out["engine"]], sort_keys=True, default=str).encode()).hexdigest()}
    return out


def import_results(envelope: dict, export: dict | None = None) -> dict:
    """Validate a result envelope and translate node indices back to resource ids. Results are simulated evidence only."""
    if not isinstance(envelope, dict) or envelope.get("adapter") != ADAPTER_VERSION:
        raise Unsupported(f"result was not produced through {ADAPTER_VERSION} (adapter version mismatch)")
    if envelope.get("status") != "ok":
        raise Unsupported(f"result status is '{envelope.get('status')}', nothing to import")
    for value in envelope["result"].values():
        if not isinstance(value, (int, float)) or not math.isfinite(value):
            raise Unsupported("non-finite or non-numeric result value")
    out = {"evidence_kind": "simulated", "engine": envelope["engine"], "label": envelope["label"], "model": envelope["model"],
           "result": envelope["result"], "provenance": envelope.get("provenance"), "writes_observed_state": False}
    if "node" in envelope:
        if export is None:
            raise Unsupported("per-node results need the export that produced the index map")
        ids = export["index_to_id"]
        out["node"] = {ids[int(i)]: v for i, v in envelope["node"].items()}
    return out


def reverse_reachability(export: dict, provider_index: int) -> dict:
    """Exploratory only: consumers that transitively declare a dependency on the provider."""
    incoming: dict[int, list[int]] = {}
    for s, d in zip(export["impact_src"], export["impact_dst"], strict=True):
        incoming.setdefault(s, []).append(d)
    seen, stack = set(), [provider_index]
    while stack:
        for nxt in incoming.get(stack.pop(), []):
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    return {"kind": "exploratory-network-statistic", "not_an_intervention_prediction": True,
            "consumers": sorted(export["index_to_id"][i] for i in seen)}
