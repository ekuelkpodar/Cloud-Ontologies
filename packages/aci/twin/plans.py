"""Plan comparison (brief §9): enumerate bounded candidates including no-op, reject hard violations, rank the
feasible ones, show the Pareto frontier, the rejected candidates with reasons and the sensitivity to weights.

Hard gates are never traded against cost: replica bounds, the connection budget and the two required service
objectives (accept P95 and confirmation queue age) in every uncertainty scenario and seed.
Only a replica change can ever become an executable proposal; cache and pool alternatives are simulation-only.
"""

from __future__ import annotations

import statistics
from typing import Any

from . import config as cfg
from .des import simulate

PLAN_WEIGHTS = {"compute": 1.0, "latency": 2.0, "failed": 6.0, "churn": 0.2, "uncertainty": 1.0}
PLAN_WEIGHT_UNITS = {
    "compute": "pod-seconds ÷ (maximum replicas × workload seconds)",
    "latency": "worst-scenario P95 ÷ the P95 objective",
    "failed": "worst-scenario failed-request fraction",
    "churn": "governed one-replica steps needed ÷ (maximum − minimum replicas)",
    "uncertainty": "(worst-scenario P95 − nominal P95) ÷ the P95 objective",
}
SENSITIVITY = {"cost-heavy": {"compute": 3.0}, "latency-heavy": {"latency": 6.0}, "churn-averse": {"churn": 2.0}}
UNCERTAINTY: list[dict[str, Any]] = [
    {"name": "nominal", "overrides": {}, "demand_factor": 1.0},
    {"name": "demand +10%", "overrides": {}, "demand_factor": 1.1},
    {"name": "cache hit rate 0.6", "overrides": {"cache.hit_rate": 0.6}, "demand_factor": 1.0},
]
MAX_CANDIDATES = 16


def default_candidates(config: dict) -> list[dict]:
    api = config["api"]
    out = [{"kind": "replicas", "replicas": r} for r in range(api["min_replicas"], api["max_replicas"] + 3)]
    out.append({"kind": "cache", "replicas": api["ready_pods"], "overrides": {"cache.hit_rate": 0.95},
                "label": f"keep {api['ready_pods']} replicas, raise cache hit rate to 0.95"})
    out.append({"kind": "pool", "replicas": api["max_replicas"] + 2, "overrides": {"api.pool_size_per_pod": 6},
                "label": f"{api['max_replicas'] + 2} replicas with 6-connection pools"})
    return out


def _scaled(config: dict, factor: float) -> dict:
    if factor == 1.0:
        return config
    return cfg.apply_overrides(config, {"workload.segments": [{"start_s": s["start_s"], "rate_rps": s["rate_rps"] * factor}
                                                              for s in config["workload"]["segments"]]})


def explain_budget(config: dict, replicas: int, workers_known: bool = True) -> dict:
    """Deterministic answer to "why was N replicas rejected?": connection-budget arithmetic with its inputs."""
    budget = cfg.connection_budget(config, api_pods=replicas, workers_known=workers_known)
    return {"replicas": replicas, "within_budget": budget.within_budget, "arithmetic": budget.explain(),
            "bound": budget.max_api_pods if workers_known else budget.max_api_pods_api_only,
            "bound_kind": "exact for the modelled consumers" if workers_known else "upper bound (worker reservations unknown: API pods only)",
            "inputs": {"database.connection_limit": config["database"]["connection_limit"],
                       "database.reserved_connections": config["database"]["reserved_connections"],
                       "api.pool_size_per_pod": config["api"]["pool_size_per_pod"],
                       "workers.count": config["workers"]["count"] if workers_known else None,
                       "workers.pool_size_per_pod": config["workers"]["pool_size_per_pod"] if workers_known else None}}


def check_request(config: dict, weights: dict | None, candidates: list[dict] | None) -> None:
    """Everything about a plan comparison that can be refused before a simulation runs: the same rules `compare`
    applies, so a request is refused when it is made and not after its job was queued."""
    merged = {**PLAN_WEIGHTS, **(weights or {})} if weights is None or isinstance(weights, dict) else None
    if merged is None or set(merged) != set(PLAN_WEIGHTS) or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not (0 <= v <= 1000) for v in merged.values()):
        raise cfg.ConfigError(f"weights must be numbers in [0, 1000] for exactly {sorted(PLAN_WEIGHTS)}")
    if candidates is None:
        return
    if not isinstance(candidates, list) or not (1 <= len(candidates) <= MAX_CANDIDATES):
        raise cfg.ConfigError(f"between 1 and {MAX_CANDIDATES} candidates are required")
    for cand in candidates:
        if not isinstance(cand, dict) or set(cand) - {"kind", "replicas", "overrides", "label"} or cand.get("kind") not in ("replicas", "cache", "pool") \
                or not isinstance(cand.get("overrides") or {}, dict) or not isinstance(cand.get("label") or "", str):
            raise cfg.ConfigError(f"malformed candidate: {cand!r}")
        replicas = cand.get("replicas", config["api"]["ready_pods"])
        if isinstance(replicas, bool) or not isinstance(replicas, int) or not (0 <= replicas <= 50):
            raise cfg.ConfigError("candidate replicas must be an integer in [0, 50]")
        extra = cand.get("overrides") or {}
        allowed = {"cache": {"cache.hit_rate", "cache.hit_ms"}, "pool": {"api.pool_size_per_pod"}, "replicas": set()}[cand["kind"]]
        if set(extra) - allowed:
            raise cfg.ConfigError(f"a {cand['kind']} candidate may only change {sorted(allowed)}")
        cfg.apply_overrides(config, extra | {"api.ready_pods": replicas})


def compare(config: dict, *, history=None, seeds: list[int] | None = None, interventions=(), weights: dict | None = None,
            candidates: list[dict] | None = None, should_stop=None, progress=None) -> dict:
    seeds = seeds or [1, 2]
    check_request(config, weights, candidates)
    weights = {**PLAN_WEIGHTS, **(weights or {})}
    if set(weights) != set(PLAN_WEIGHTS) or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not (0 <= v <= 1000) for v in weights.values()):
        raise cfg.ConfigError(f"weights must be numbers in [0, 1000] for exactly {sorted(PLAN_WEIGHTS)}")
    api, current = config["api"], config["api"]["ready_pods"]
    lo, hi, slo = api["min_replicas"], api["max_replicas"], config["slo"]
    candidates = candidates if candidates is not None else default_candidates(config)
    if not isinstance(candidates, list) or not (1 <= len(candidates) <= MAX_CANDIDATES):
        raise cfg.ConfigError(f"between 1 and {MAX_CANDIDATES} candidates are required")
    duration = float(config["workload"]["duration_s"])
    rows = []
    for index, cand in enumerate(candidates):
        if progress:
            progress(index, len(candidates))   # candidates settled so far; a candidate stops at its first violation, so runs cannot be counted ahead
        if not isinstance(cand, dict) or set(cand) - {"kind", "replicas", "overrides", "label"} or cand.get("kind") not in ("replicas", "cache", "pool"):
            raise cfg.ConfigError(f"malformed candidate: {cand!r}")
        replicas = cand.get("replicas", current)
        if isinstance(replicas, bool) or not isinstance(replicas, int) or not (0 <= replicas <= 50):
            raise cfg.ConfigError("candidate replicas must be an integer in [0, 50]")
        extra = cand.get("overrides") or {}
        allowed = {"cache": {"cache.hit_rate", "cache.hit_ms"}, "pool": {"api.pool_size_per_pod"}, "replicas": set()}[cand["kind"]]
        if set(extra) - allowed:
            raise cfg.ConfigError(f"a {cand['kind']} candidate may only change {sorted(allowed)}")
        plan = cfg.apply_overrides(config, extra | {"api.ready_pods": replicas})
        row = {"candidate": cand.get("label") or (f"keep {replicas} replicas (no action)" if replicas == current and not extra
                                                  else f"set replicas to {replicas}"),
               "kind": cand["kind"], "replicas": replicas, "overrides": extra, "is_no_op": replicas == current and not extra,
               "executable_as_proposal": cand["kind"] == "replicas" and replicas != current,
               "steps_required": abs(replicas - current), "reasons": [], "scenarios": []}
        if not row["executable_as_proposal"] and not row["is_no_op"]:
            row["note"] = "simulation-only alternative: no executable operation exists for it in this release"
        if replicas < lo or replicas > hi:
            row["reasons"].append({"gate": "replica bounds", "detail": f"{replicas} is outside the policy bounds [{lo}, {hi}]"})
        budget = cfg.connection_budget(plan, api_pods=replicas)
        if not budget.within_budget:
            row["reasons"].append({"gate": "connection budget", "detail": budget.explain()[-1], "arithmetic": budget.explain()})
        if row["reasons"]:
            row["status"] = "rejected"
            row["evaluated"] = False
            row["executable_as_proposal"] = False      # outside a hard gate: policy would deny it
            rows.append(row)
            continue
        ok = True
        for scen in UNCERTAINTY:
            scen_config = _scaled(cfg.apply_overrides(plan, {k: v for k, v in scen["overrides"].items() if k not in extra}), scen["demand_factor"])
            per_seed = []
            for seed in seeds:
                m = simulate(scen_config, seed=seed, interventions=list(interventions), should_stop=should_stop)["metrics"]
                per_seed.append({"seed": seed, "p95_ms": m["latency_ms"]["p95"], "failed_request_fraction": m["failed_request_fraction"],
                                 "max_confirmation_queue_age_s": m["max_confirmation_queue_age_s"], "time_outside_slo_s": m["time_outside_slo_s"],
                                 "capacity_seconds": m["capacity_seconds"], "modeled_cost": m["modeled_cost"]["amount"],
                                 "accept_slo_met": m["accept_slo_met"], "confirmation_slo_met": m["confirmation_slo_met"]})
                if not (m["accept_slo_met"] and m["confirmation_slo_met"]):
                    ok = False
                    which = "accept P95 / failed requests" if not m["accept_slo_met"] else "confirmation queue age"
                    row["reasons"].append({"gate": "required service objective",
                                           "detail": f"{which} objective missed in scenario '{scen['name']}' (seed {seed}): P95 "
                                                     f"{m['latency_ms']['p95']:.0f} ms, failed {m['failed_request_fraction']:.2%}, "
                                                     f"{m['time_outside_slo_s']:.0f} s outside the objective"})
                    break
            row["scenarios"].append({"scenario": scen["name"], "runs": per_seed})
            if not ok:
                break            # first violation settles it: the remaining scenarios are not simulated
        runs = [r for s in row["scenarios"] for r in s["runs"]]
        nominal = row["scenarios"][0]["runs"]
        row["evaluated"] = True
        row["metrics"] = {"capacity_seconds": statistics.fmean(r["capacity_seconds"] for r in nominal),
                          "modeled_cost": (statistics.fmean(r["modeled_cost"] for r in nominal)
                                           if all(r["modeled_cost"] is not None for r in nominal) else None),   # unknown price: not zero
                          "nominal_p95_ms": statistics.fmean(r["p95_ms"] for r in nominal),
                          "worst_p95_ms": max(r["p95_ms"] for r in runs),
                          "worst_failed_request_fraction": max(r["failed_request_fraction"] for r in runs),
                          "worst_confirmation_queue_age_s": max(r["max_confirmation_queue_age_s"] for r in runs),
                          "runs": len(runs), "scenarios_completed": len(row["scenarios"]) if ok else len(row["scenarios"]) - 1}
        row["status"] = "feasible" if ok else "rejected"
        rows.append(row)

    def cost(row: dict, w: dict) -> float:
        m = row["metrics"]
        return (w["compute"] * m["capacity_seconds"] / (hi * duration) + w["latency"] * m["worst_p95_ms"] / slo["accept_p95_ms"]
                + w["failed"] * m["worst_failed_request_fraction"] + w["churn"] * row["steps_required"] / max(1, hi - lo)
                + w["uncertainty"] * max(0.0, m["worst_p95_ms"] - m["nominal_p95_ms"]) / slo["accept_p95_ms"])

    feasible = [r for r in rows if r["status"] == "feasible"]
    for r in feasible:
        r["cost"] = round(cost(r, weights), 6)
    feasible.sort(key=lambda r: (r["cost"], r["steps_required"], r["replicas"]))
    for rank, r in enumerate(feasible, 1):
        r["rank"] = rank
    evaluated = [r for r in rows if r.get("evaluated")]
    for r in evaluated:    # Pareto over (pod-seconds, worst P95, worst failed fraction); rejected rows are shown but marked
        dominated = any(o is not r and o["metrics"]["capacity_seconds"] <= r["metrics"]["capacity_seconds"]
                        and o["metrics"]["worst_p95_ms"] <= r["metrics"]["worst_p95_ms"]
                        and o["metrics"]["worst_failed_request_fraction"] <= r["metrics"]["worst_failed_request_fraction"]
                        and (o["metrics"]["capacity_seconds"], o["metrics"]["worst_p95_ms"], o["metrics"]["worst_failed_request_fraction"])
                        != (r["metrics"]["capacity_seconds"], r["metrics"]["worst_p95_ms"], r["metrics"]["worst_failed_request_fraction"])
                        for o in evaluated)
        r["pareto_efficient"] = not dominated
    sensitivity = {}
    for name, change in SENSITIVITY.items():
        w = {**weights, **change}
        order = sorted(feasible, key=lambda r: (cost(r, w), r["steps_required"], r["replicas"]))
        sensitivity[name] = {"weights": w, "best": order[0]["candidate"] if order else None,
                             "changes_recommendation": bool(order and feasible and order[0] is not feasible[0])}
    no_op = next((r for r in rows if r["is_no_op"]), None)
    executable = [r for r in feasible if r["kind"] == "replicas"]
    best = executable[0] if executable else None
    out = {"kind": "plan-comparison", "current_replicas": current, "bounds": {"minimum": lo, "maximum": hi, "maximum_step": api["max_step"]},
           "seeds": seeds, "uncertainty_scenarios": [s["name"] for s in UNCERTAINTY], "weights": weights, "weight_units": PLAN_WEIGHT_UNITS,
           "hard_gates": ["replica bounds", "connection budget", "accept P95 objective", "confirmation queue-age objective",
                          "tenant boundary and authorization (enforced when a proposal is made)"],
           "candidates": rows, "feasible": [r["candidate"] for r in feasible],
           "rejected": [{"candidate": r["candidate"], "reasons": r["reasons"]} for r in rows if r["status"] == "rejected"],
           "pareto_frontier": [r["candidate"] for r in evaluated if r["pareto_efficient"]],
           "sensitivity": sensitivity,
           "no_action_baseline": None if no_op is None else {"candidate": no_op["candidate"], "status": no_op["status"],
                                                             "meets_objectives": no_op["status"] == "feasible",
                                                             "reasons": no_op["reasons"], "metrics": no_op.get("metrics")},
           "data_label": "synthetic simulation output (not a measurement)",
           "notes": ["A rejected candidate stops being simulated at its first violation; its metrics cover the runs made.",
                     "Modelled cost is a hypothetical rate × modelled pod-seconds, not a billed amount.",
                     "Replica counts are held for the whole scenario: this compares end states, not scaling trajectories."]}
    if best is None:
        out["decision"] = "infeasible"
        out["infeasibility_report"] = {
            "summary": "No executable candidate meets every hard gate in every uncertainty scenario.",
            "closest": min(evaluated, key=lambda r: (r["metrics"]["worst_failed_request_fraction"], r["metrics"]["worst_p95_ms"]))["candidate"] if evaluated else None,
            "binding_gates": sorted({reason["gate"] for r in rows for reason in r["reasons"]}),
            "simulation_only_alternatives_that_pass": [r["candidate"] for r in feasible if r["kind"] != "replicas"],
            "escalation": "review required: no action is recommended and the no-action baseline is not reported as meeting the objective"}
        out["recommendation"] = None
    else:
        step = max(-api["max_step"], min(api["max_step"], best["replicas"] - current))
        out["decision"] = "no-action" if best["is_no_op"] else "recommend"
        out["recommendation"] = {"candidate": best["candidate"], "target_replicas": best["replicas"], "cost": best["cost"],
                                 "first_step": {"operation": "set_replicas", "from": current, "to": current + step} if step else None,
                                 "steps_required": best["steps_required"],
                                 "why": f"lowest weighted cost among {len(executable)} executable candidates that pass every hard gate",
                                 "note": "Only the first bounded step may be proposed; later steps are re-evaluated on new telemetry."}
    return out
