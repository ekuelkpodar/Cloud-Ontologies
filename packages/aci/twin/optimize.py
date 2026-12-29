"""Constrained planning over several kinds of resource at once (enterprise brief W09).

A problem states typed decision variables (replica counts, capacity tiers, placements), the stages a request passes
through with the capacity each variable gives them, demand scenarios, hard constraints and limits. The planner
returns a recommended assignment with the steps to reach it, the Pareto frontier, baselines and a decision record,
or a structured abstention saying why there is no plan.

Rules it keeps:

- Hard constraints are never weighed against cost and never relaxed. Reliability headroom, quotas, budget,
  forbidden options, approval limits and coupled limits are hard. An assignment that breaks one is not a candidate.
- Objectives are stated in their own units and only normalized for the final choice among frontier points.
- The search is exact where it says so. A small space is enumerated in full. A large one is handled by an exact
  mixed-integer solve for minimum cost (HiGHS through SciPy, MIT licence) plus an enumerated neighbourhood, and
  the result then says that the frontier is partial.
- The model is a capacity model that can be checked by hand: utilization is demand over capacity, and the latency
  figure is a queueing proxy. Neither is a measurement, and a saving is a model figure until measured.

A plan is advice. Nothing here changes a system, and a plan is not an approval.
"""

from __future__ import annotations

import itertools
import math
import time
from collections import deque
from collections.abc import Iterator

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from . import cascade

SCHEMA = "plan-problem/1"
VARIABLE_TYPES = ("replicas", "instances", "cpu_request", "memory_request", "db_capacity", "cache_capacity", "queue_throughput", "storage_tier", "traffic_share",
                  "schedule", "redundancy")
CONSTRAINT_CLASSES = ("reliability", "quota", "budget", "security", "approval", "coupling")
OBJECTIVES = {"cost_per_hour": "currency units per hour, as stated on the variables", "max_utilization": "demand ÷ capacity, worst stage and scenario",
              "latency_proxy_s": "sum over stages of service time ÷ (1 − utilization) at nominal demand; a queueing proxy, not a measurement",
              "one_loss_utilization": "worst-stage utilization after losing one unit, worst scenario; above 1 means the loss cannot be carried",
              "churn": "number of variables changed from the current assignment"}
DEFAULT_WEIGHTS = {"cost_per_hour": 1.0, "max_utilization": 1.0, "latency_proxy_s": 1.0, "one_loss_utilization": 1.0, "churn": 0.2}
SENSITIVITY = {"cost-heavy": {"cost_per_hour": 4.0}, "headroom-heavy": {"max_utilization": 4.0, "one_loss_utilization": 4.0}, "change-averse": {"churn": 2.0}}
ENUMERATION_MAX, NEIGHBOURHOOD_MAX, MAX_VARIABLES, MAX_LEVELS, ORDERING_STATES_MAX = 50_000, 20_000, 40, 200, 20_000
EPS = 1e-9


class Invalid(ValueError):
    """The problem is not well formed. The message says where."""


def check_problem(problem: dict) -> dict:
    if not isinstance(problem, dict) or problem.get("schema") != SCHEMA:
        raise Invalid(f"schema must be {SCHEMA!r}")
    variables: dict[str, dict] = {}
    for v in problem.get("variables") or []:
        vid = str(v.get("id", ""))
        if not vid or vid in variables or v.get("type") not in VARIABLE_TYPES:
            raise Invalid(f"variable {vid!r}: a unique id and a type from {VARIABLE_TYPES}")
        if "options" in v:
            options = v["options"]
            if not isinstance(options, dict) or not options or len(options) > MAX_LEVELS or v.get("current") not in options:
                raise Invalid(f"variable {vid}: options is a non-empty table and current is one of them")
            levels = [{"value": name, "attributes": {k: float(x) for k, x in attrs.items()}} for name, attrs in options.items()]
            if any("cost" not in level["attributes"] or level["attributes"]["cost"] < 0 for level in levels):
                raise Invalid(f"variable {vid}: every option states a non-negative cost")
        else:
            low, high, step, unit = float(v.get("min", 0)), float(v.get("max", 0)), float(v.get("step", 1)), float(v.get("unit_cost", 0))
            count = (high - low) / step if step > 0 else -1
            if step <= 0 or high < low or abs(count - round(count)) > 1e-9 or round(count) + 1 > MAX_LEVELS or unit < 0:
                raise Invalid(f"variable {vid}: min <= max on a positive step, at most {MAX_LEVELS} levels, unit_cost >= 0")
            levels = [{"value": low + i * step, "attributes": {"value": low + i * step, "cost": unit * (low + i * step)}} for i in range(round(count) + 1)]
            if not any(abs(level["value"] - float(v.get("current", math.nan))) < 1e-9 for level in levels):
                raise Invalid(f"variable {vid}: current is one of its levels")
        current = next(i for i, level in enumerate(levels) if level["value"] == v["current"] or (not isinstance(level["value"], str) and abs(level["value"] - float(v["current"])) < 1e-9))
        variables[vid] = {"id": vid, "type": v["type"], "levels": levels, "current": current, "max_step": int(v.get("max_step", len(levels))),
                          "requires_approval": bool(v.get("requires_approval", False)), "high_risk": bool(v.get("high_risk", False)), "unit": str(v.get("unit", ""))}
        if variables[vid]["max_step"] < 1:
            raise Invalid(f"variable {vid}: max_step >= 1")
    if not variables or len(variables) > MAX_VARIABLES:
        raise Invalid(f"between 1 and {MAX_VARIABLES} variables")

    def terms(raw, where: str) -> list[dict]:
        out = []
        for t in raw or []:
            var, attribute = variables.get(str(t.get("variable"))), str(t.get("attribute", "value"))
            if var is None or any(attribute not in level["attributes"] for level in var["levels"]):
                raise Invalid(f"{where}: each term names a variable and an attribute that every level of it states")
            out.append({"variable": var["id"], "attribute": attribute, "coef": float(t.get("coef", 1.0))})
        if not out:
            raise Invalid(f"{where}: at least one term")
        return out

    stages: dict[str, dict] = {}
    for s in problem.get("stages") or []:
        sid = str(s.get("id", ""))
        if not sid or sid in stages:
            raise Invalid(f"stage {sid!r}: a unique id")
        stage: dict = {"id": sid, "capacity": terms(s.get("capacity"), f"stage {sid}"), "demand_share": float(s.get("demand_share", 1.0)),
                 "service_time_s": float(s.get("service_time_s", 0.0)), "max_utilization": float(s.get("max_utilization", 0.8)),
                 "survive_one_loss": bool(s.get("survive_one_loss", False)), "unit": s.get("unit")}
        if stage["demand_share"] < 0 or stage["service_time_s"] < 0 or not 0 < stage["max_utilization"] < 1:
            raise Invalid(f"stage {sid}: demand_share >= 0, service_time_s >= 0, max_utilization strictly between 0 and 1")
        if stage["unit"] is not None:
            counted = next((t for t in stage["capacity"] if t["variable"] == stage["unit"] and t["attribute"] == "value"), None)
            if counted is None:
                raise Invalid(f"stage {sid}: unit names a variable whose value is a term of the stage's capacity")
        elif stage["survive_one_loss"]:
            raise Invalid(f"stage {sid}: survive_one_loss needs a unit, the variable that counts what can be lost")
        stages[sid] = stage
    if not stages:
        raise Invalid("at least one stage")
    demand = problem.get("demand") or {}
    rate = float(demand.get("rate", 0))
    scenarios: list[dict] = [{"name": str(s.get("name", "")), "factor": float(s.get("factor", 1.0))} for s in demand.get("scenarios") or [{"name": "nominal", "factor": 1.0}]]
    if rate <= 0 or not scenarios or any(s["factor"] <= 0 or not s["name"] for s in scenarios) or len({s["name"] for s in scenarios}) != len(scenarios):
        raise Invalid("demand: a positive rate and named scenarios with positive factors")
    constraints: list[dict] = []
    for c in problem.get("constraints") or []:
        cid = str(c.get("id", ""))
        if not cid or any(k["id"] == cid for k in constraints) or c.get("class") not in CONSTRAINT_CLASSES or c.get("op") not in ("<=", ">="):
            raise Invalid(f"constraint {cid!r}: a unique id, a class from {CONSTRAINT_CLASSES} and op <= or >=")
        constraints.append({"id": cid, "class": c["class"], "terms": terms(c.get("terms"), f"constraint {cid}"), "op": c["op"], "bound": float(c.get("bound", 0)),
                            "reason": str(c.get("reason", ""))})
    forbidden = []
    for f in problem.get("forbidden") or []:
        var = variables.get(str(f.get("variable")))
        if var is None or not any(level["value"] == f.get("option") for level in var["levels"]):
            raise Invalid("forbidden: names a variable and one of its levels")
        forbidden.append({"variable": var["id"], "option": f["option"], "reason": str(f.get("reason", "")), "class": f.get("class", "security")})
    limits = problem.get("limits") or {}
    evidence = problem.get("evidence") or {}
    weights = DEFAULT_WEIGHTS | {k: float(x) for k, x in (problem.get("weights") or {}).items()}
    if set(weights) != set(DEFAULT_WEIGHTS) or any(x < 0 for x in weights.values()):
        raise Invalid(f"weights are non-negative and named from {sorted(DEFAULT_WEIGHTS)}")
    return {"schema": SCHEMA, "variables": variables, "stages": stages, "rate": rate, "scenarios": scenarios, "constraints": constraints, "forbidden": forbidden,
            "limits": {"budget_per_hour": None if limits.get("budget_per_hour") is None else float(limits["budget_per_hour"]),
                       "max_changes": None if limits.get("max_changes") is None else int(limits["max_changes"]),
                       "approval_available": bool(limits.get("approval_available", True)),
                       "max_scenario_spread": None if limits.get("max_scenario_spread") is None else float(limits["max_scenario_spread"]),
                       "cooldown_s": float(limits.get("cooldown_s", 0.0))},
            "evidence": {"age_s": None if evidence.get("age_s") is None else float(evidence["age_s"]),
                         "max_age_s": None if evidence.get("max_age_s") is None else float(evidence["max_age_s"]),
                         "model_gate": evidence.get("model_gate")},
            "weights": weights, "currency": str(problem.get("currency", "units"))}


def _value(p: dict, assignment: tuple, terms: list[dict], order: dict) -> float:
    return sum(t["coef"] * p["variables"][t["variable"]]["levels"][assignment[order[t["variable"]]]]["attributes"][t["attribute"]] for t in terms)


def evaluate(p: dict, assignment: tuple) -> dict:
    """Objectives and every broken hard constraint of one assignment (a level index per variable, in the problem's order)."""
    order = {vid: i for i, vid in enumerate(p["variables"])}
    violated: list[dict] = []
    worst = max(s["factor"] for s in p["scenarios"])
    nominal = next((s["factor"] for s in p["scenarios"] if s["name"] == "nominal"), min(s["factor"] for s in p["scenarios"]))
    utilization: dict[str, dict] = {}
    max_util = one_loss = latency = 0.0
    for stage in p["stages"].values():
        capacity = _value(p, assignment, stage["capacity"], order)
        demand = p["rate"] * stage["demand_share"]
        per = {s["name"]: (demand * s["factor"] / capacity if capacity > EPS else math.inf) for s in p["scenarios"]}
        utilization[stage["id"]] = {"capacity": capacity, "by_scenario": per}
        top = max(per.values())
        max_util = max(max_util, top)
        if top > stage["max_utilization"] + EPS:
            violated.append({"id": f"headroom:{stage['id']}", "class": "reliability", "excess": top - stage["max_utilization"],
                             "detail": f"utilization {top:.3f} in the worst scenario is above the limit {stage['max_utilization']}"})
        rho = demand * nominal / capacity if capacity > EPS else math.inf
        latency += stage["service_time_s"] / (1 - rho) if rho < 1 else math.inf
        if stage["unit"] is not None:
            unit = next(t for t in stage["capacity"] if t["variable"] == stage["unit"] and t["attribute"] == "value")
            left = capacity - unit["coef"]
            after = demand * worst / left if left > EPS else math.inf
            utilization[stage["id"]]["after_one_loss"] = after
            one_loss = max(one_loss, after)
            if stage["survive_one_loss"] and after > 1 + EPS:
                violated.append({"id": f"one-loss:{stage['id']}", "class": "reliability", "excess": after - 1,
                                 "detail": "the remaining units cannot carry the worst-scenario demand after losing one"})
    for c in p["constraints"]:
        value = _value(p, assignment, c["terms"], order)
        if (c["op"] == "<=" and value > c["bound"] + EPS) or (c["op"] == ">=" and value < c["bound"] - EPS):
            violated.append({"id": c["id"], "class": c["class"], "excess": abs(value - c["bound"]), "detail": f"{value:g} {c['op']} {c['bound']:g} does not hold" + (f" ({c['reason']})" if c["reason"] else "")})
    cost = sum(v["levels"][assignment[order[vid]]]["attributes"]["cost"] for vid, v in p["variables"].items())
    if p["limits"]["budget_per_hour"] is not None and cost > p["limits"]["budget_per_hour"] + EPS:
        violated.append({"id": "budget", "class": "budget", "excess": cost - p["limits"]["budget_per_hour"], "detail": f"cost {cost:g} per hour is above the ceiling {p['limits']['budget_per_hour']:g}"})
    changed = [vid for vid, v in p["variables"].items() if assignment[order[vid]] != v["current"]]
    for f in p["forbidden"]:
        if p["variables"][f["variable"]]["levels"][assignment[order[f["variable"]]]]["value"] == f["option"] and f["variable"] in changed:
            violated.append({"id": f"forbidden:{f['variable']}={f['option']}", "class": f["class"], "excess": 1.0, "detail": f["reason"] or "this option is not allowed"})
    if p["limits"]["max_changes"] is not None and len(changed) > p["limits"]["max_changes"]:
        violated.append({"id": "max-changes", "class": "approval", "excess": float(len(changed) - p["limits"]["max_changes"]), "detail": f"{len(changed)} variables change; at most {p['limits']['max_changes']} may"})
    if not p["limits"]["approval_available"]:
        for vid in changed:
            if p["variables"][vid]["requires_approval"]:
                violated.append({"id": f"approval:{vid}", "class": "approval", "excess": 1.0, "detail": "changing this variable needs an approval that is not available"})
    return {"objectives": {"cost_per_hour": cost, "max_utilization": max_util, "latency_proxy_s": latency, "one_loss_utilization": one_loss, "churn": len(changed)},
            "violated": violated, "feasible": not violated, "stages": utilization, "changed": changed}


def _assignment_view(p: dict, assignment: tuple) -> dict:
    return {vid: v["levels"][assignment[i]]["value"] for i, (vid, v) in enumerate(p["variables"].items())}


def _dominates(a: dict, b: dict) -> bool:
    return all(a[k] <= b[k] + EPS for k in OBJECTIVES) and any(a[k] < b[k] - EPS for k in OBJECTIVES)


def _frontier(rows: list[dict]) -> list[dict]:
    ordered = sorted(rows, key=lambda r: tuple(r["objectives"][k] for k in OBJECTIVES))
    front: list[dict] = []
    for r in ordered:
        if not any(_dominates(f["objectives"], r["objectives"]) for f in front):
            front = [f for f in front if not _dominates(r["objectives"], f["objectives"])] + [r]
    return front


def _score(rows: list[dict], weights: dict) -> list[float]:
    spans = {k: (min(r["objectives"][k] for r in rows), max(r["objectives"][k] for r in rows)) for k in OBJECTIVES}
    return [sum(weights[k] * ((r["objectives"][k] - spans[k][0]) / (spans[k][1] - spans[k][0]) if spans[k][1] - spans[k][0] > EPS else 0.0) for k in OBJECTIVES) for r in rows]


def solve_min_cost(p: dict, *, time_limit_s: float = 5.0) -> dict:
    """Minimum cost subject to every linear hard constraint, as a mixed-integer program (one binary per level).
    Limits on the number of changes and forbidden options are included; the answer reports HiGHS's status and gap."""
    index: dict[tuple[str, int], int] = {}
    for vid, v in p["variables"].items():
        for i in range(len(v["levels"])):
            index[(vid, i)] = len(index)
    n = len(index)
    cost = np.zeros(n)
    rows: list[np.ndarray] = []
    lower: list[float] = []
    upper: list[float] = []

    def row(coefficients: np.ndarray, low: float, high: float) -> None:
        rows.append(coefficients)
        lower.append(low)
        upper.append(high)

    def linear(terms: list[dict]) -> np.ndarray:
        out = np.zeros(n)
        for t in terms:
            for i, level in enumerate(p["variables"][t["variable"]]["levels"]):
                out[index[(t["variable"], i)]] += t["coef"] * level["attributes"][t["attribute"]]
        return out

    upper_bounds = np.ones(n)
    for vid, v in p["variables"].items():
        pick = np.zeros(n)
        for i, level in enumerate(v["levels"]):
            pick[index[(vid, i)]] = 1
            cost[index[(vid, i)]] = level["attributes"]["cost"]
            if i != v["current"] and (any(f["variable"] == vid and f["option"] == level["value"] for f in p["forbidden"])
                                      or (v["requires_approval"] and not p["limits"]["approval_available"])):
                upper_bounds[index[(vid, i)]] = 0
        row(pick, 1.0, 1.0)
    worst = max(s["factor"] for s in p["scenarios"])
    for stage in p["stages"].values():
        demand = p["rate"] * stage["demand_share"] * worst
        row(linear(stage["capacity"]), demand / stage["max_utilization"], np.inf)
        if stage["survive_one_loss"]:
            unit = next(t for t in stage["capacity"] if t["variable"] == stage["unit"] and t["attribute"] == "value")
            row(linear(stage["capacity"]), demand + unit["coef"], np.inf)
    for c in p["constraints"]:
        row(linear(c["terms"]), -np.inf if c["op"] == "<=" else c["bound"], c["bound"] if c["op"] == "<=" else np.inf)
    if p["limits"]["budget_per_hour"] is not None:
        row(cost.copy(), -np.inf, p["limits"]["budget_per_hour"])
    if p["limits"]["max_changes"] is not None:
        stay = np.zeros(n)
        for vid, v in p["variables"].items():
            stay[index[(vid, v["current"])]] = 1
        row(stay, float(len(p["variables"]) - p["limits"]["max_changes"]), np.inf)
    started = time.perf_counter()
    result = milp(c=cost, constraints=LinearConstraint(np.array(rows), np.array(lower), np.array(upper)), integrality=np.ones(n), bounds=Bounds(np.zeros(n), upper_bounds),
                  options={"time_limit": time_limit_s, "disp": False})
    out = {"solver": "HiGHS via scipy.optimize.milp", "status": int(result.status), "message": str(result.message)[:120], "seconds": round(time.perf_counter() - started, 4),
           "binaries": n, "rows": len(rows), "assignment": None, "cost_per_hour": None, "gap": None, "proven_optimal": False, "proven_infeasible": int(result.status) == 2}
    if result.x is not None:
        chosen = tuple(int(np.argmax([result.x[index[(vid, i)]] for i in range(len(v["levels"]))])) for vid, v in p["variables"].items())
        gap = getattr(result, "mip_gap", None)
        out |= {"assignment": chosen, "cost_per_hour": float(result.fun), "gap": None if gap is None else float(gap), "proven_optimal": int(result.status) == 0}
    return out


def _steps(p: dict, target: tuple) -> dict:
    """An order of single-variable steps from the current assignment to the target in which no step breaks a hard
    constraint that held before it, and none makes a broken one worse. Breadth-first, so the order found is shortest."""
    ids = list(p["variables"])
    start = tuple(v["current"] for v in p["variables"].values())
    if start == target:
        return {"found": True, "steps": [], "states_explored": 1}
    broken = lambda a: {v["id"]: v["excess"] for v in evaluate(p, a)["violated"]}  # noqa: E731
    queue: deque[tuple[tuple, list[dict]]] = deque([(start, [])])
    seen = {start: broken(start)}
    while queue:
        state, path = queue.popleft()
        for i, vid in enumerate(ids):
            if state[i] == target[i]:
                continue
            move = max(-p["variables"][vid]["max_step"], min(p["variables"][vid]["max_step"], target[i] - state[i]))
            nxt = (*state[:i], state[i] + move, *state[i + 1:])
            if nxt in seen:
                continue
            now = broken(nxt)
            before = seen[state]
            if any(k not in before or x > before[k] + 1e-9 for k, x in now.items()):      # breaks what held, or makes a broken limit worse
                continue
            seen[nxt] = now
            step = {"variable": vid, "from": p["variables"][vid]["levels"][state[i]]["value"], "to": p["variables"][vid]["levels"][nxt[i]]["value"],
                    "requires_approval": p["variables"][vid]["requires_approval"], "still_broken_after": sorted(now)}
            if nxt == target:
                steps = [*path, step]
                return {"found": True, "states_explored": len(seen),
                        "steps": [s | {"step": n + 1, "not_before_s": n * p["limits"]["cooldown_s"]} for n, s in enumerate(steps)]}
            if len(seen) > ORDERING_STATES_MAX:
                return {"found": False, "steps": [], "states_explored": len(seen), "reason": "the search for an order was cut off"}
            queue.append((nxt, [*path, step]))
    return {"found": False, "steps": [], "states_explored": len(seen),
            "reason": "every order passes through a state that breaks a constraint which holds before the step, or makes a broken one worse"}


def cascade_check(p: dict, assignment: tuple) -> dict:
    """Run the loss of one unit per stage through the cascade engine with the overload mechanism: each stage with a
    unit becomes a capacity group carrying the worst-scenario demand. Says which stage losses stop the service."""
    order = {vid: i for i, vid in enumerate(p["variables"])}
    worst = max(s["factor"] for s in p["scenarios"])
    nodes, groups, deps, units = [{"id": "service", "weight": 1.0}], [], [], {}
    for stage in p["stages"].values():
        if stage["unit"] is None:
            continue
        term = next(t for t in stage["capacity"] if t["variable"] == stage["unit"] and t["attribute"] == "value")
        count = round(p["variables"][stage["unit"]]["levels"][assignment[order[stage["unit"]]]]["attributes"]["value"])
        other = _value(p, assignment, stage["capacity"], order) - term["coef"] * count
        load = p["rate"] * stage["demand_share"] * worst - other
        if count < 1 or count > 500 or load <= 0 or load / count > term["coef"] + EPS:
            continue
        members = [f"{stage['id']}#{i}" for i in range(count)]
        nodes += [{"id": m, "capacity": term["coef"], "weight": 0.0} for m in members]
        groups.append({"id": stage["id"], "mode": "capacity", "members": members, "load": load, "trip_factor": 1.0, "trip_delay_s": 1.0})
        deps.append({"from": "service", "to": stage["id"]})
        units[stage["id"]] = members[0]
    out = {}
    for stage_id, member in units.items():
        run = cascade.simulate({"schema": cascade.SCHEMA, "nodes": nodes, "groups": groups, "dependencies": deps},
                               {"horizon_s": 600, "mechanisms": ["reachability", "overload"], "shocks": [{"node": member}]})
        out[stage_id] = {"service_stops": "service" in run["detail"]["stopped"], "service_min_level": run["detail"]["nodes"].get("service", {}).get("min_level", 1.0)}
    return {"by_stage": out, "mechanisms": ["reachability", "overload"],
            "meaning": "One unit of the stage is lost and the rest carry the worst-scenario demand; a unit asked for more than its capacity stops."}


def _abstain(reason: str, detail: str, **more) -> dict:
    escalate = {"stale_evidence": "refresh the evidence, then plan again", "no_feasible_plan": "a person decides which requirement changes; no constraint was relaxed",
                "uncertainty_too_high": "narrow the demand forecast or decide by hand", "model_not_validated": "validate the model for this load, or decide by hand",
                "solver_timeout": "raise the compute budget or reduce the problem", "no_safe_ordering": "a person plans the transition; the target itself is feasible"}[reason]
    return {"schema": "plan-result/1", "status": "abstain", "abstention": {"reason": reason, "detail": detail, "escalate": escalate}, "recommended": None, **more,
            "hard_constraints_relaxed": False}


def _finite(value):
    """The same structure with every infinite or undefined number replaced by None, so that it can be written as JSON."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _finite(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite(v) for v in value]
    return value


def plan(problem: dict, *, time_budget_s: float = 10.0, frontier_max: int = 30) -> dict:
    """Plan or abstain. See the module docstring for what the result does and does not claim. A figure that is not
    finite (a stage with no capacity left, a difference from such a figure) is reported as null."""
    return _finite(_plan(problem, time_budget_s=time_budget_s, frontier_max=frontier_max))


def _plan(problem: dict, *, time_budget_s: float, frontier_max: int) -> dict:
    p = check_problem(problem)
    started = time.perf_counter()
    ids = list(p["variables"])
    current = tuple(v["current"] for v in p["variables"].values())
    record = {"objective_units": OBJECTIVES | {"cost_per_hour": f"{p['currency']} per hour, as stated on the variables"}, "weights": p["weights"],
              "hard_constraint_classes": sorted({c["class"] for c in p["constraints"]} | {"reliability"} | ({"budget"} if p["limits"]["budget_per_hour"] is not None else set())
                                                | {f["class"] for f in p["forbidden"]}),
              "assumptions": ["Capacity adds up linearly over the stated terms and demand splits by the stated shares.",
                              "Utilization and the latency proxy come from this capacity model, not from measurements.",
                              "Costs are the stated unit costs. A saving is a model figure until it is measured."],
              "scenarios": p["scenarios"]}
    ev = p["evidence"]
    if ev["age_s"] is not None and ev["max_age_s"] is not None and ev["age_s"] > ev["max_age_s"]:
        return _abstain("stale_evidence", f"the evidence is {ev['age_s']:g} s old; the limit is {ev['max_age_s']:g} s", decision_record=record)
    spread = max(s["factor"] for s in p["scenarios"]) / min(s["factor"] for s in p["scenarios"])
    if p["limits"]["max_scenario_spread"] is not None and spread > p["limits"]["max_scenario_spread"] + EPS:
        return _abstain("uncertainty_too_high", f"demand scenarios span a factor of {spread:.2f}; the limit is {p['limits']['max_scenario_spread']:g}", decision_record=record)

    sizes = [len(v["levels"]) for v in p["variables"].values()]
    space = math.prod(sizes)
    milp_result = solve_min_cost(p, time_limit_s=max(0.5, min(5.0, time_budget_s / 2)))
    if space <= ENUMERATION_MAX:
        method, exact = "full enumeration", True
        candidates: Iterator[tuple] = itertools.product(*[range(s) for s in sizes])
    else:
        method, exact = "minimum-cost mixed-integer solve plus an enumerated neighbourhood", False
        centre = milp_result["assignment"] or current
        radius = 3
        while radius > 0 and math.prod(min(s, 2 * radius + 1) for s in sizes) > NEIGHBOURHOOD_MAX:
            radius -= 1
        near = [sorted({*range(max(0, c - radius), min(s, c + radius + 1)), now}) for c, s, now in zip(centre, sizes, current, strict=True)]
        candidates = itertools.product(*near) if math.prod(len(x) for x in near) <= NEIGHBOURHOOD_MAX * 8 else iter([centre, current])
    feasible: list[dict] = []
    rejected: list[dict] = []
    reasons: dict[str, int] = {}
    evaluated, timed_out = 0, False
    for assignment in candidates:
        evaluated += 1
        if evaluated % 512 == 0 and time.perf_counter() - started > time_budget_s:
            timed_out = True
            break
        result = evaluate(p, assignment)
        if result["feasible"]:
            feasible.append({"assignment": assignment, "objectives": result["objectives"]})
        else:
            for v in result["violated"]:
                reasons[v["id"]] = reasons.get(v["id"], 0) + 1
            if len(rejected) < 2000:
                rejected.append({"assignment": assignment, "violated": result["violated"], "objectives": result["objectives"]})
    solver = {"method": method, "exact": exact and not timed_out, "space": space, "candidates_evaluated": evaluated, "seconds": round(time.perf_counter() - started, 3),
              "min_cost_milp": {k: v for k, v in milp_result.items() if k != "assignment"} | {
                  "assignment": None if milp_result["assignment"] is None else _assignment_view(p, milp_result["assignment"])},
              "gap": 0.0 if exact and not timed_out else None,
              "caveat": None if exact and not timed_out else "The frontier covers a neighbourhood of the minimum-cost solution, not the whole space; "
                        "the minimum cost itself is exact when the mixed-integer solve reports proven_optimal."}

    def view(row: dict) -> dict:
        return {"assignment": _assignment_view(p, row["assignment"]), "objectives": row["objectives"],
                "changes": {vid: {"from": p["variables"][vid]["levels"][current[i]]["value"], "to": p["variables"][vid]["levels"][row["assignment"][i]]["value"]}
                            for i, vid in enumerate(ids) if row["assignment"][i] != current[i]}}

    now = evaluate(p, current)
    top = tuple(s - 1 for s in sizes)
    nominal_only = dict(problem, demand={**problem["demand"], "scenarios": [{"name": "nominal", "factor": 1.0}]})
    reactive = None
    if space <= ENUMERATION_MAX and not timed_out:
        q = check_problem(nominal_only)
        fits = [a for a in itertools.product(*[range(s) for s in sizes]) if evaluate(q, a)["feasible"]]
        if fits:
            reactive = min(fits, key=lambda a: (sum(x != c for x, c in zip(a, current, strict=True)), sum(abs(x - c) for x, c in zip(a, current, strict=True)),
                                               evaluate(q, a)["objectives"]["cost_per_hour"], a))
    baselines = {"no_op": view({"assignment": current, "objectives": now["objectives"]}) | {"feasible": now["feasible"], "violated": now["violated"]},
                 "fixed_capacity": (lambda r: view({"assignment": top, "objectives": r["objectives"]}) | {"feasible": r["feasible"], "violated": r["violated"]})(evaluate(p, top)),
                 "reactive": None if reactive is None else (lambda r: view({"assignment": reactive, "objectives": r["objectives"]}) | {
                     "feasible": r["feasible"], "violated": r["violated"],
                     "note": "the smallest change that fits nominal demand only; judged here against every scenario"})(evaluate(p, reactive))}
    rejected_view = [view(r) | {"violated": r["violated"]} for r in sorted(rejected, key=lambda r: (len(r["violated"]), r["objectives"]["cost_per_hour"]))[:10]]
    common = {"solver": solver, "baselines": baselines, "rejected": rejected_view, "rejected_by_constraint": dict(sorted(reasons.items(), key=lambda kv: -kv[1])),
              "decision_record": record}
    if timed_out:
        return _abstain("solver_timeout", f"the compute budget of {time_budget_s:g} s ended after {evaluated} of {space} candidates", **common)
    if not feasible:
        never = sorted(k for k, n in reasons.items() if n == evaluated)
        detail = "no assignment satisfies every hard constraint" + (f"; broken by every assignment: {never}" if never else "; the constraints conflict with each other")
        if not exact and not milp_result["proven_infeasible"]:
            detail += " in the neighbourhood searched; the mixed-integer solve did not prove infeasibility"
        return _abstain("no_feasible_plan", detail, **common, infeasibility={"broken_by_every_assignment": never, "proven": exact or milp_result["proven_infeasible"]})

    frontier = _frontier(feasible)
    scores = _score(frontier, p["weights"])
    best = frontier[min(range(len(frontier)), key=lambda i: (scores[i], frontier[i]["assignment"]))]
    sensitivity = {}
    for name, change in SENSITIVITY.items():
        other = _score(frontier, p["weights"] | change)
        pick = frontier[min(range(len(frontier)), key=lambda i: (other[i], frontier[i]["assignment"]))]
        sensitivity[name] = {"same_choice": pick["assignment"] == best["assignment"], "assignment": _assignment_view(p, pick["assignment"])}
    gate = ev["model_gate"]
    risky = [vid for i, vid in enumerate(ids) if best["assignment"][i] != current[i] and p["variables"][vid]["high_risk"]]
    if risky and isinstance(gate, dict) and not gate.get("high_risk_recommendations_allowed", False):
        return _abstain("model_not_validated", f"the plan changes high-risk variables {risky} and the model gate does not allow that: {gate.get('reasons', [])}",
                        **common, frontier=[view(f) for f in frontier[:frontier_max]])
    ordering = _steps(p, best["assignment"])
    if not ordering["found"]:
        return _abstain("no_safe_ordering", ordering["reason"], **common, target=view(best), frontier=[view(f) for f in frontier[:frontier_max]])
    cheapest = min(feasible, key=lambda r: (r["objectives"]["cost_per_hour"], r["assignment"]))
    recommended = view(best) | {"steps": ordering["steps"], "stages": evaluate(p, best["assignment"])["stages"], "cascade_check": cascade_check(p, best["assignment"]),
                                "needs_approval": sorted(vid for vid in best_changes(p, best["assignment"], current) if p["variables"][vid]["requires_approval"]),
                                "compared_with_no_op": {k: (best["objectives"][k] - now["objectives"][k] if math.isfinite(now["objectives"][k]) else None)
                                                        for k in OBJECTIVES},
                                "is_advice_not_approval": True}
    return {"schema": "plan-result/1", "status": "plan", "abstention": None, "recommended": recommended,
            "frontier": [view(f) | {"score": round(s, 6)} for f, s in sorted(zip(frontier, scores, strict=True), key=lambda fs: fs[1])[:frontier_max]],
            "frontier_size": len(frontier), "feasible_candidates": len(feasible), "cheapest_feasible": view(cheapest), "sensitivity": sensitivity, **common,
            "hard_constraints_relaxed": False}


def best_changes(p: dict, assignment: tuple, current: tuple) -> list[str]:
    return [vid for i, vid in enumerate(p["variables"]) if assignment[i] != current[i]]
