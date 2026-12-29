"""Cascading failure simulation over a network of services (enterprise brief W08).

A scenario asks: *if* this happened, what would the stated model do? It runs on a model given in the request or
derived from a snapshot, never on live systems, and its results are conditional on the scenario. They are not a
forecast that the outage will happen, and no probability in them is the probability of a real outage.

The mechanisms are separate and chosen per scenario; none is applied because it is fashionable:

- reachability  always on. A node works as well as what it needs: hard dependencies multiply, a soft one removes
                its stated share, a fallback replaces its primary at a stated quality, a k-of-n group needs k members.
- threshold     a node whose level falls below its threshold stops altogether.
- overload      a capacity group splits its load evenly over working members; a member asked for more than its trip
                factor times its capacity stops after the trip delay, which moves its share onto the others.
- probabilistic a dependency bites with its stated probability. Without it every dependency bites (the worst case).
- recovery      shocks end after their duration or a drawn repair time, and tripped members return after the reset time.

Every node has a level between 0 (stopped) and 1 (working fully). All levels start at 1. Changes travel along a
dependency after its delay. Randomness is drawn per (seed, thing), so two variants of a model run with the same seed
see the same draws wherever they share the thing.
"""

from __future__ import annotations

import hashlib
import heapq
import math
import statistics
from copy import deepcopy

SCHEMA = "cascade-model/1"
MECHANISMS = ("reachability", "threshold", "overload", "probabilistic", "recovery")
MAX_NODES, MAX_DEPENDENCIES, MAX_RUNS, MAX_EVENTS_PER_RUN, MAX_HORIZON_S = 5_000, 50_000, 2_000, 200_000, 30 * 86_400
EPS = 1e-9
INTERVENTIONS = ("add_member", "raise_capacity", "add_fallback", "defer_load", "faster_repair", "remove_dependency")


class Invalid(ValueError):
    """The model, scenario or intervention is not well formed. The message says where."""


def _u(seed: int, *key) -> float:
    """A uniform draw in [0, 1) that depends only on the seed and the thing it is for."""
    digest = hashlib.blake2b("\x1f".join(map(str, (seed, *key))).encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big") / 2 ** 64


def _duration(spec: dict, u: float) -> float:
    dist, mean = spec.get("dist", "fixed"), float(spec["mean_s"])
    if dist == "fixed":
        return mean
    if dist == "exponential":
        return -mean * math.log(1.0 - u)
    sigma = float(spec.get("sigma", 0.5))                      # lognormal with the stated mean
    return math.exp(math.log(mean) - sigma * sigma / 2 + sigma * statistics.NormalDist().inv_cdf(min(max(u, 1e-12), 1 - 1e-12)))


def check_model(model: dict) -> dict:
    """Validate a model and return it with defaults filled in. Raises Invalid with the first problem found."""
    if not isinstance(model, dict) or model.get("schema") != SCHEMA:
        raise Invalid(f"schema must be {SCHEMA!r}")
    nodes, groups, deps = model.get("nodes") or [], model.get("groups") or [], model.get("dependencies") or []
    if not nodes or len(nodes) + len(groups) > MAX_NODES or len(deps) > MAX_DEPENDENCIES:
        raise Invalid(f"a model has 1 to {MAX_NODES} nodes and groups and at most {MAX_DEPENDENCIES} dependencies")
    out_nodes: dict[str, dict] = {}
    for n in nodes:
        node: dict = {"id": str(n.get("id", "")), "kind": str(n.get("kind", "node")), "weight": float(n.get("weight", 1.0)), "threshold": float(n.get("threshold", 0.0)),
                "capacity": None if n.get("capacity") is None else float(n["capacity"]), "domains": [str(d) for d in n.get("domains", [])],
                "slo_min_level": None if n.get("slo_min_level") is None else float(n["slo_min_level"])}
        if not node["id"] or node["id"] in out_nodes:
            raise Invalid(f"node ids are non-empty and unique: {node['id']!r}")
        if node["weight"] < 0 or not 0 <= node["threshold"] <= 1 or (node["capacity"] is not None and node["capacity"] <= 0):
            raise Invalid(f"node {node['id']}: weight >= 0, threshold in [0, 1], capacity > 0")
        out_nodes[node["id"]] = node
    out_groups: dict[str, dict] = {}
    for g in groups:
        group: dict = {"id": str(g.get("id", "")), "members": [str(m) for m in g.get("members", [])], "mode": g.get("mode", "k_of_n"), "weight": float(g.get("weight", 0.0))}
        if not group["id"] or group["id"] in out_nodes or group["id"] in out_groups:
            raise Invalid(f"group ids are non-empty and distinct from every other id: {group['id']!r}")
        if not group["members"] or len(set(group["members"])) != len(group["members"]) or any(m not in out_nodes for m in group["members"]):
            raise Invalid(f"group {group['id']}: members are distinct nodes of the model")
        if group["mode"] == "k_of_n":
            group["k"] = int(g.get("k", 1))
            if not 1 <= group["k"] <= len(group["members"]):
                raise Invalid(f"group {group['id']}: k is between 1 and the number of members")
        elif group["mode"] == "capacity":
            group |= {"load": float(g.get("load", 0)), "trip_factor": float(g.get("trip_factor", 1.0)), "trip_delay_s": float(g.get("trip_delay_s", 0.0)),
                      "reset_s": None if g.get("reset_s") is None else float(g["reset_s"])}
            if group["load"] <= 0 or group["trip_factor"] < 1 or group["trip_delay_s"] < 0 or (group["reset_s"] is not None and group["reset_s"] <= 0):
                raise Invalid(f"group {group['id']}: load > 0, trip_factor >= 1, trip_delay_s >= 0, reset_s > 0")
            if any(out_nodes[m]["capacity"] is None for m in group["members"]):
                raise Invalid(f"group {group['id']}: every member of a capacity group states a capacity")
            share = group["load"] / len(group["members"])
            if any(share > out_nodes[m]["capacity"] + EPS for m in group["members"]):
                raise Invalid(f"group {group['id']}: the load does not fit when every member works; the model starts overloaded")
        else:
            raise Invalid(f"group {group['id']}: mode is k_of_n or capacity")
        out_groups[group["id"]] = group
    known = set(out_nodes) | set(out_groups)
    out_deps, seen = [], set()
    for d in deps:
        dep = {"from": str(d.get("from", "")), "to": str(d.get("to", "")), "type": d.get("type", "hard"), "weight": float(d.get("weight", 1.0)),
               "delay_s": float(d.get("delay_s", 0.0)), "probability": float(d.get("probability", 1.0)), "quality": float(d.get("quality", 1.0)),
               "fallback_for": None if d.get("fallback_for") is None else str(d["fallback_for"]), "reviewed": bool(d.get("reviewed", True)),
               "origin": d.get("origin", "declared")}
        where = f"dependency {dep['from']} -> {dep['to']}"
        if dep["from"] not in out_nodes or dep["to"] not in known or dep["from"] == dep["to"]:
            raise Invalid(f"{where}: from is a node, to is another node or a group")
        if (dep["from"], dep["to"]) in seen:
            raise Invalid(f"{where}: stated twice")
        seen.add((dep["from"], dep["to"]))
        if dep["type"] not in ("hard", "soft", "fallback") or dep["origin"] not in ("declared", "observed", "inferred"):
            raise Invalid(f"{where}: type is hard, soft or fallback; origin is declared, observed or inferred")
        if not (0 <= dep["weight"] <= 1 and 0 <= dep["probability"] <= 1 and 0 <= dep["quality"] <= 1 and dep["delay_s"] >= 0):
            raise Invalid(f"{where}: weight, probability and quality are in [0, 1]; delay_s >= 0")
        if dep["type"] == "hard" and dep["origin"] == "inferred" and not dep["reviewed"]:
            raise Invalid(f"{where}: an inferred dependency that nobody reviewed cannot be hard; state it as soft, or review it")
        if (dep["type"] == "fallback") != (dep["fallback_for"] is not None):
            raise Invalid(f"{where}: a fallback names the primary it stands in for, and only a fallback does")
        out_deps.append(dep)
    for dep in out_deps:
        if dep["type"] == "fallback" and not any(p["from"] == dep["from"] and p["to"] == dep["fallback_for"] and p["type"] != "fallback" for p in out_deps):
            raise Invalid(f"dependency {dep['from']} -> {dep['to']}: its primary {dep['fallback_for']} is not a dependency of {dep['from']}")
    return {"schema": SCHEMA, "nodes": list(out_nodes.values()), "groups": list(out_groups.values()), "dependencies": out_deps}


def check_scenario(model: dict, scenario: dict) -> dict:
    horizon = float(scenario.get("horizon_s", 3600))
    if not 0 < horizon <= MAX_HORIZON_S:
        raise Invalid(f"horizon_s is positive and at most {MAX_HORIZON_S}")
    mechanisms = tuple(scenario.get("mechanisms", ("reachability",)))
    if "reachability" not in mechanisms or any(m not in MECHANISMS for m in mechanisms) or len(set(mechanisms)) != len(mechanisms):
        raise Invalid(f"mechanisms are chosen from {MECHANISMS} and always include reachability")
    ids = {n["id"] for n in model["nodes"]}
    domains = {d for n in model["nodes"] for d in n["domains"]}
    shocks = []
    for index, s in enumerate(scenario.get("shocks") or []):
        shock = {"at_s": float(s.get("at_s", 0.0)), "node": s.get("node"), "domain": s.get("domain"), "to": float(s.get("to", 0.0)),
                 "duration_s": None if s.get("duration_s") is None else float(s["duration_s"]), "repair": s.get("repair"),
                 "probability": float(s.get("probability", 1.0)), "member_probability": float(s.get("member_probability", 1.0))}
        if (shock["node"] is None) == (shock["domain"] is None):
            raise Invalid(f"shock {index}: names a node or a failure domain, not both")
        if shock["node"] is not None and shock["node"] not in ids or shock["domain"] is not None and shock["domain"] not in domains:
            raise Invalid(f"shock {index}: unknown node or failure domain")
        if not (0 <= shock["at_s"] < horizon and 0 <= shock["to"] < 1 and 0 <= shock["probability"] <= 1 and 0 <= shock["member_probability"] <= 1):
            raise Invalid(f"shock {index}: at_s within the horizon, to in [0, 1), probabilities in [0, 1]")
        if shock["duration_s"] is not None and shock["repair"] is not None or shock["duration_s"] is not None and shock["duration_s"] <= 0:
            raise Invalid(f"shock {index}: a positive duration_s or a repair distribution, not both")
        if shock["repair"] is not None and (shock["repair"].get("dist", "fixed") not in ("fixed", "exponential", "lognormal") or float(shock["repair"].get("mean_s", 0)) <= 0):
            raise Invalid(f"shock {index}: repair has dist fixed, exponential or lognormal and a positive mean_s")
        shocks.append(shock)
    if not shocks:
        raise Invalid("a scenario has at least one shock")
    return {"horizon_s": horizon, "mechanisms": mechanisms, "shocks": shocks, "include_unreviewed": bool(scenario.get("include_unreviewed", False))}


def _run(model: dict, scenario: dict, seed: int) -> dict:
    """One run. Returns per-node timelines and causes."""
    mech = set(scenario["mechanisms"])
    horizon = scenario["horizon_s"]
    nodes = {n["id"]: n for n in model["nodes"]}
    groups = {g["id"]: g for g in model["groups"]}
    deps = [d for d in model["dependencies"] if d["reviewed"] or d["origin"] != "inferred" or scenario["include_unreviewed"]]
    left_out = len(model["dependencies"]) - len(deps)
    bites = [("probabilistic" not in mech) or _u(seed, "edge", d["from"], d["to"]) < d["probability"] for d in deps]
    of_node: dict[str, list[int]] = {}
    into: dict[str, list[int]] = {}
    for i, d in enumerate(deps):
        of_node.setdefault(d["from"], []).append(i)
        into.setdefault(d["to"], []).append(i)
    member_of: dict[str, list[str]] = {}
    for g in groups.values():
        for m in g["members"]:
            member_of.setdefault(m, []).append(g["id"])

    level = dict.fromkeys([*nodes, *groups], 1.0)
    observed = [1.0] * len(deps)
    active: dict[str, dict[int, float]] = {n: {} for n in nodes}       # shocks in force per node
    tripped: dict[str, set[str]] = {n: set() for n in nodes}           # groups in which the node has tripped
    timeline: dict[str, list[tuple[float, float]]] = {k: [(0.0, 1.0)] for k in level}
    cause: dict[str, dict] = {}
    heap: list[tuple] = []
    counter = [0]

    def push(t: float, kind: str, *payload):
        if t <= horizon:
            counter[0] += 1
            heapq.heappush(heap, (t, counter[0], kind, payload))

    def node_level(i: str) -> float:
        own = min(active[i].values(), default=1.0) if not tripped[i] else 0.0
        factor = own
        mine = of_node.get(i, [])
        value = {deps[e]["to"]: (observed[e] if bites[e] else 1.0) for e in mine}
        for e in mine:
            d = deps[e]
            if d["type"] == "fallback":
                continue
            v = value[d["to"]]
            for f in mine:                                            # a fallback stands in for its primary at its quality
                if deps[f]["type"] == "fallback" and deps[f]["fallback_for"] == d["to"]:
                    v = max(v, deps[f]["quality"] * observed[f])
            factor *= v if d["type"] == "hard" else 1.0 - d["weight"] * (1.0 - v)
        if "threshold" in mech and factor < nodes[i]["threshold"] - EPS:
            return 0.0
        return max(0.0, min(1.0, factor))

    def group_level(g: dict, t: float) -> float:
        if g["mode"] == "k_of_n":
            return min(1.0, sum(level[m] for m in g["members"]) / g["k"])
        alive = [m for m in g["members"] if level[m] > EPS]
        if not alive:
            return 0.0
        share = g["load"] / len(alive)
        if "overload" in mech:
            for m in alive:
                if share > g["trip_factor"] * nodes[m]["capacity"] * level[m] + EPS:
                    push(t + g["trip_delay_s"], "trip", g["id"], m)
        return min(1.0, sum(min(share, nodes[m]["capacity"] * level[m]) for m in alive) / g["load"])

    def settle(start: list[str], t: float, why: dict):
        work = list(start)
        while work:
            i = work.pop()
            new = group_level(groups[i], t) if i in groups else node_level(i)
            if abs(new - level[i]) <= 1e-12:
                continue
            if new < level[i] and i not in cause:
                cause[i] = why.get(i) or {"via": "member", "of": i}
            level[i] = new
            timeline[i].append((t, new))
            for e in into.get(i, []):
                push(t + deps[e]["delay_s"], "observe", e, new)
            work.extend(member_of.get(i, []))

    for index, s in enumerate(scenario["shocks"]):
        if _u(seed, "shock", index) >= s["probability"]:
            continue
        hit = [s["node"]] if s["node"] is not None else sorted(n for n in nodes if s["domain"] in nodes[n]["domains"]
                                                                and _u(seed, "shock-member", index, n) < s["member_probability"])
        for n in hit:
            push(s["at_s"], "shock", index, n, s["to"])
            if "recovery" in mech and (s["duration_s"] is not None or s["repair"] is not None):
                length = s["duration_s"] if s["duration_s"] is not None else _duration(s["repair"], _u(seed, "repair", index, n))
                push(s["at_s"] + length, "repair", index, n)

    events = 0
    truncated = False
    while heap:
        t, _, kind, payload = heapq.heappop(heap)
        events += 1
        if events > MAX_EVENTS_PER_RUN:
            truncated = True
            break
        if kind == "shock":
            index, n, to = payload
            active[n][index] = to
            settle([n], t, {n: {"via": "shock", "shock": index}})
        elif kind == "repair":
            index, n = payload
            active[n].pop(index, None)
            settle([n], t, {})
        elif kind == "observe":
            e, value = payload
            observed[e] = value
            settle([deps[e]["from"]], t, {deps[e]["from"]: {"via": "dependency", "on": deps[e]["to"], "type": deps[e]["type"]}})
        elif kind == "trip":
            gid, m = payload
            g = groups[gid]
            alive = [x for x in g["members"] if level[x] > EPS]
            if m in alive and g["load"] / len(alive) > g["trip_factor"] * nodes[m]["capacity"] * level[m] + EPS:      # still overloaded when the delay ends
                tripped[m].add(gid)
                settle([m], t, {m: {"via": "overload", "group": gid}})
                if "recovery" in mech and g["reset_s"] is not None:
                    push(t + g["reset_s"], "reset", gid, m)
        elif kind == "reset":
            gid, m = payload
            tripped[m].discard(gid)
            settle([m], t, {})
    return {"timeline": timeline, "cause": cause, "truncated": truncated, "events": events, "dependencies_left_out": left_out}


def _measure(model: dict, scenario: dict, run: dict) -> dict:
    horizon = scenario["horizon_s"]
    nodes = {n["id"]: n for n in model["nodes"]}
    weights = {n["id"]: n["weight"] for n in model["nodes"]} | {g["id"]: g["weight"] for g in model["groups"]}
    per = {}
    for i, points in run["timeline"].items():
        loss = below = 0.0
        slo = nodes[i]["slo_min_level"] if i in nodes else None
        for (t0, v), (t1, _) in zip(points, [*points[1:], (horizon, 0.0)], strict=True):
            loss += (1.0 - v) * (t1 - t0)
            if slo is not None and v < slo - EPS:
                below += t1 - t0
        lowest = min(v for _, v in points)
        first = next((t for t, v in points if v < 1.0 - EPS), None)
        per[i] = {"min_level": round(lowest, 9), "loss_s": round(loss, 6), "first_degraded_s": first, "impacted": lowest < 1.0 - EPS, "stopped": lowest <= EPS,
                  "final_level": round(points[-1][1], 9), "recovered_s": points[-1][0] if first is not None and points[-1][1] >= 1.0 - EPS else None,
                  "slo_breach_s": None if slo is None else round(below, 6), "cause": run["cause"].get(i)}
    shocked = {i for i, p in per.items() if (p["cause"] or {}).get("via") == "shock"}
    impacted = sorted(i for i, p in per.items() if p["impacted"] and i in nodes)
    total_weight = sum(weights.values())
    weighted = sum(weights[i] * p["loss_s"] for i, p in per.items())
    recovered = all(p["final_level"] >= 1.0 - EPS for p in per.values())
    return {"nodes": per, "impacted": impacted, "blast_radius": len(impacted), "indirect_blast_radius": len([i for i in impacted if i not in shocked]),
            "stopped": sorted(i for i in impacted if per[i]["stopped"]), "weighted_loss_s": round(weighted, 6),
            "loss_fraction": round(weighted / (horizon * total_weight), 9) if total_weight > 0 else None,
            "recovered": recovered, "time_to_recovery_s": max((p["recovered_s"] or 0.0 for p in per.values()), default=0.0) if recovered and impacted else (0.0 if recovered else None),
            "truncated": run["truncated"], "events": run["events"], "dependencies_left_out": run["dependencies_left_out"]}


def path_to(measured: dict, node: str, groups: dict[str, tuple]) -> list[dict]:
    """How the disturbance reached `node` in one run: the chain of first causes back to a shock."""
    chain: list[dict] = []
    seen: set[str] = set()
    current: str | None = node
    while current is not None and current not in seen:
        seen.add(current)
        why = measured["nodes"][current]["cause"]
        if why is None:
            break
        chain.append({"node": current, "at_s": measured["nodes"][current]["first_degraded_s"], **why})
        if why["via"] == "dependency":
            current = why["on"]
        elif why["via"] == "member":                                 # a group fell because of a member: follow the first member that fell
            fell = sorted((measured["nodes"][m]["first_degraded_s"], m) for m in groups.get(current, ()) if measured["nodes"][m]["first_degraded_s"] is not None)
            current = fell[0][1] if fell else None
        elif why["via"] == "overload":                               # tripped by load that moved: follow the first member of its group that fell
            fell = sorted((measured["nodes"][m]["first_degraded_s"], m) for m in groups.get(why["group"], ())
                          if measured["nodes"][m]["first_degraded_s"] is not None and m != current)
            current = fell[0][1] if fell and fell[0][0] <= measured["nodes"][current]["first_degraded_s"] else None
        else:
            current = None
    return list(reversed(chain))


def _quantile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(q * len(ordered)) - 1))]


def _wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [0.0, 1.0]
    p = k / n
    centre, half = (p + z * z / (2 * n)) / (1 + z * z / n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(max(0.0, centre - half), 6), round(min(1.0, centre + half), 6)]


def is_stochastic(model: dict, scenario: dict) -> bool:
    mech = set(scenario["mechanisms"])
    return any(s["probability"] < 1 or (s["domain"] is not None and s["member_probability"] < 1) or
               ("recovery" in mech and s["repair"] is not None and s["repair"].get("dist", "fixed") != "fixed") for s in scenario["shocks"]) \
        or ("probabilistic" in mech and any(d["probability"] < 1 for d in model["dependencies"]))


def simulate(model: dict, scenario: dict, *, seeds: int | list[int] = 200, detail_seed: int | None = None) -> dict:
    """Run the scenario for each seed and summarize. A scenario with nothing random in it is run once."""
    model, scenario = check_model(model), check_scenario(check_model(model), scenario)
    stochastic = is_stochastic(model, scenario)
    seed_list = list(range(seeds)) if isinstance(seeds, int) else list(seeds)
    if not seed_list or len(seed_list) > MAX_RUNS:
        raise Invalid(f"between 1 and {MAX_RUNS} seeds")
    if not stochastic:
        seed_list = seed_list[:1]
    groups = {g["id"]: tuple(g["members"]) for g in model["groups"]}
    runs = []
    for seed in seed_list:
        measured = _measure(model, scenario, _run(model, scenario, seed))
        runs.append(measured)
    n = len(runs)
    node_ids = [x["id"] for x in model["nodes"]]
    impact = {i: sum(i in r["impacted"] for r in runs) for i in node_ids}
    first = {i: [r["nodes"][i]["first_degraded_s"] for r in runs if r["nodes"][i]["first_degraded_s"] is not None] for i in node_ids}
    radius, loss = [r["blast_radius"] for r in runs], [r["weighted_loss_s"] for r in runs]
    recovery = [r["time_to_recovery_s"] for r in runs if r["time_to_recovery_s"] is not None]
    detail = runs[seed_list.index(detail_seed)] if detail_seed in seed_list else runs[0]
    paths = {i: path_to(detail, i, groups) for i in detail["impacted"][:200]}
    mech = set(scenario["mechanisms"])
    used = {"threshold": any(x["threshold"] > 0 for x in model["nodes"]), "overload": any(g["mode"] == "capacity" for g in model["groups"]),
            "probabilistic": any(d["probability"] < 1 for d in model["dependencies"]),
            "recovery": any(s["duration_s"] is not None or s["repair"] is not None for s in scenario["shocks"]) or any(g.get("reset_s") for g in model["groups"])}
    notes = [f"{m} is selected, and nothing in the model or scenario uses it" for m in MECHANISMS[1:] if m in mech and not used[m]]
    notes += [f"the model states what {m} needs, and {m} is not selected: " + {
        "threshold": "thresholds are ignored", "overload": "capacity groups degrade and never trip", "probabilistic": "every dependency bites (the worst case)",
        "recovery": "nothing is repaired within the horizon"}[m] for m in MECHANISMS[1:] if m not in mech and used[m]]
    if runs[0]["dependencies_left_out"]:
        notes.append(f"{runs[0]['dependencies_left_out']} inferred dependencies that nobody reviewed are left out; include_unreviewed runs the scenario with them")
    return {
        "schema": "cascade-result/1", "conditional_on_scenario": True, "mechanisms": list(scenario["mechanisms"]), "horizon_s": scenario["horizon_s"],
        "stochastic": stochastic, "runs": n, "seeds": seed_list if n <= 20 else {"first": seed_list[0], "last": seed_list[-1], "count": n},
        "blast_radius": {"mean": statistics.fmean(radius), "p50": _quantile(radius, 0.5), "p90": _quantile(radius, 0.9), "p99": _quantile(radius, 0.99), "max": max(radius)},
        "weighted_loss_s": {"mean": statistics.fmean(loss), "p50": _quantile(loss, 0.5), "p90": _quantile(loss, 0.9), "p99": _quantile(loss, 0.99), "max": max(loss)},
        "loss_fraction_mean": None if runs[0]["loss_fraction"] is None else statistics.fmean(r["loss_fraction"] for r in runs),
        "recovery": {"recovered_share": sum(r["recovered"] for r in runs) / n, "recovered_interval": _wilson(sum(r["recovered"] for r in runs), n) if stochastic else None,
                     "time_to_recovery_s": None if not recovery else {"mean": statistics.fmean(recovery), "p50": _quantile(recovery, 0.5), "p90": _quantile(recovery, 0.9),
                                                                     "max": max(recovery)}},
        "nodes": sorted(({"id": i, "impact_share": impact[i] / n, "impact_interval": _wilson(impact[i], n) if stochastic else None,
                          "time_to_degradation_s": None if not first[i] else {"min": min(first[i]), "p50": _quantile(first[i], 0.5)},
                          "mean_loss_s": statistics.fmean(r["nodes"][i]["loss_s"] for r in runs),
                          "slo_breach_share": None if detail["nodes"][i]["slo_breach_s"] is None else sum(r["nodes"][i]["slo_breach_s"] > 0 for r in runs) / n}
                         for i in node_ids if impact[i]), key=lambda x: (-x["impact_share"], -x["mean_loss_s"], x["id"])),
        "detail": {"seed": detail_seed if detail_seed in seed_list else seed_list[0], "impacted": detail["impacted"], "stopped": detail["stopped"], "paths": paths,
                   "weighted_loss_s": detail["weighted_loss_s"], "time_to_recovery_s": detail["time_to_recovery_s"], "recovered": detail["recovered"],
                   "nodes": {i: detail["nodes"][i] for i in [*detail["impacted"][:200], *[g for g in groups if detail["nodes"][g]["impacted"]][:50]]}},
        "truncated_runs": sum(r["truncated"] for r in runs), "notes": notes,
        "meaning": ["The result is what the stated model does under the stated scenario. It is not a forecast that the scenario will happen.",
                    "Shares and intervals describe the runs of this model, not the frequency of real outages.",
                    "A dependency missing from the model cannot propagate anything: an unlisted node is not thereby safe."],
    }


def criticality(model: dict, *, horizon_s: float = 3600.0, mechanisms=("reachability", "threshold", "overload"), top: int = 20) -> dict:
    """What stops or degrades when each node alone stops for the whole horizon, every dependency biting."""
    model = check_model(model)
    if len(model["nodes"]) > 1_000:
        raise Invalid("criticality by single failures is offered up to 1,000 nodes")
    rows = []
    for node in model["nodes"]:
        scenario = check_scenario(model, {"horizon_s": horizon_s, "mechanisms": [m for m in mechanisms if m != "probabilistic"], "shocks": [{"node": node["id"]}]})
        measured = _measure(model, scenario, _run(model, scenario, 0))
        rows.append({"id": node["id"], "indirect_blast_radius": measured["indirect_blast_radius"], "stopped": len(measured["stopped"]),
                     "weighted_loss_s": measured["weighted_loss_s"], "loss_fraction": measured["loss_fraction"]})
    rows.sort(key=lambda r: (-r["weighted_loss_s"], -r["indirect_blast_radius"], r["id"]))
    return {"horizon_s": horizon_s, "mechanisms": [m for m in mechanisms if m != "probabilistic"], "ranking": rows[:top], "nodes": len(rows),
            "meaning": "Each row is one single-node failure held for the whole horizon. Joint failures are not covered by this ranking."}


def apply(model: dict, intervention: dict) -> dict:
    """A changed copy of the model. Each intervention is a typed change to the model, never to a system."""
    out = deepcopy(check_model(model))
    kind = intervention.get("type")
    nodes = {n["id"]: n for n in out["nodes"]}
    groups = {g["id"]: g for g in out["groups"]}
    if kind == "add_member":
        g = groups.get(intervention.get("group"))
        if g is None:
            raise Invalid("add_member names a group")
        like = nodes[g["members"][0]]
        new_id = f"{g['id']}+{len(g['members']) + 1}"
        out["nodes"].append({**like, "id": new_id, "capacity": float(intervention["capacity"]) if intervention.get("capacity") else like["capacity"],
                             "domains": [str(d) for d in intervention.get("domains", [])], "weight": 0.0})
        g["members"].append(new_id)
        out["dependencies"] += [{**d, "from": new_id} for d in out["dependencies"] if d["from"] == like["id"]]
    elif kind == "raise_capacity":
        node = nodes.get(intervention.get("node"))
        if node is None or node["capacity"] is None or float(intervention.get("capacity", 0)) < node["capacity"]:
            raise Invalid("raise_capacity names a node with a capacity and a capacity not below it")
        node["capacity"] = float(intervention["capacity"])
    elif kind == "defer_load":
        g = groups.get(intervention.get("group"))
        if g is None or g["mode"] != "capacity" or not 0 < float(intervention.get("load", 0)) <= g["load"]:
            raise Invalid("defer_load names a capacity group and a positive load not above the present one")
        g["load"] = float(intervention["load"])
    elif kind == "add_fallback":
        out["dependencies"].append({"from": intervention.get("from"), "to": intervention.get("to"), "type": "fallback", "fallback_for": intervention.get("primary"),
                                    "quality": intervention.get("quality", 1.0), "delay_s": intervention.get("delay_s", 0.0)})
    elif kind == "remove_dependency":
        kept = [d for d in out["dependencies"] if not (d["from"] == intervention.get("from") and d["to"] == intervention.get("to"))]
        if len(kept) == len(out["dependencies"]):
            raise Invalid("remove_dependency names an existing dependency")
        out["dependencies"] = [d for d in kept if not (d["from"] == intervention.get("from") and d["fallback_for"] == intervention.get("to"))]
    elif kind != "faster_repair":
        raise Invalid(f"intervention type is one of {INTERVENTIONS}")
    return check_model(out)


def _apply_scenario(scenario: dict, intervention: dict) -> dict:
    if intervention.get("type") != "faster_repair":
        return scenario
    out = deepcopy(scenario)
    index = int(intervention.get("shock", 0))
    if not 0 <= index < len(out["shocks"]) or float(intervention.get("mean_s", 0)) <= 0:
        raise Invalid("faster_repair names a shock of the scenario and a positive mean_s")
    shock = out["shocks"][index]
    if shock.get("duration_s") is not None:
        shock["duration_s"] = min(float(shock["duration_s"]), float(intervention["mean_s"]))
    else:
        shock["repair"] = {**(shock.get("repair") or {"dist": "fixed"}), "mean_s": float(intervention["mean_s"])}
    return out


def compare(model: dict, scenario: dict, interventions: list[dict], *, seeds: int = 200) -> dict:
    """The scenario with and without each intervention, on the same seeds. Differences are paired run by run."""
    if not 1 <= len(interventions) <= 20:
        raise Invalid("between 1 and 20 interventions")
    model = check_model(model)
    base_scenario = check_scenario(model, scenario)
    variants = [(apply(model, i), check_scenario(apply(model, i), _apply_scenario(scenario, i))) for i in interventions]
    stochastic = is_stochastic(model, base_scenario) or any(is_stochastic(m, s) for m, s in variants)
    seed_list = list(range(seeds if stochastic else 1))
    if not seed_list or len(seed_list) > MAX_RUNS:
        raise Invalid(f"between 1 and {MAX_RUNS} seeds")
    base = [_measure(model, base_scenario, _run(model, base_scenario, s)) for s in seed_list]
    rows = []
    for intervention, (m, sc) in zip(interventions, variants, strict=True):
        runs = [_measure(m, sc, _run(m, sc, s)) for s in seed_list]
        original = {n["id"] for n in model["nodes"]}
        d_loss = [r["weighted_loss_s"] - b["weighted_loss_s"] for r, b in zip(runs, base, strict=True)]
        d_radius = [len([i for i in r["impacted"] if i in original]) - b["blast_radius"] for r, b in zip(runs, base, strict=True)]

        def paired(values: list[float]) -> dict:
            mean = statistics.fmean(values)
            if len(values) < 2:
                return {"mean": mean, "interval": None}
            half = 1.96 * statistics.stdev(values) / math.sqrt(len(values))
            return {"mean": mean, "interval": [mean - half, mean + half]}
        rows.append({"intervention": intervention, "weighted_loss_s": statistics.fmean(r["weighted_loss_s"] for r in runs), "loss_change_s": paired(d_loss),
                     "blast_radius_change": paired(d_radius), "recovered_share": sum(r["recovered"] for r in runs) / len(runs),
                     "runs_better": sum(d < -EPS for d in d_loss), "runs_worse": sum(d > EPS for d in d_loss)})
    return {"schema": "cascade-comparison/1", "conditional_on_scenario": True, "runs": len(seed_list), "paired_seeds": True, "stochastic": stochastic,
            "baseline": {"weighted_loss_s": statistics.fmean(b["weighted_loss_s"] for b in base), "blast_radius": statistics.fmean(b["blast_radius"] for b in base),
                         "recovered_share": sum(b["recovered"] for b in base) / len(base)},
            "interventions": rows,
            "assumptions": ["An intervention is a change to the model. Whether it can be made, what it costs and who approves it are not considered here.",
                            "An added member behaves like the group's first member and carries its dependencies.",
                            "A negative change is a reduction under this scenario only; another scenario can rank the interventions differently."]}


# ---------------------------------------------------------------------------------- a model from the recorded graph
REPLICATED_PARTS = frozenset({"Pod", "ReplicaSet", "Replica"})           # a whole needs any one of these parts
CONTAINERS = frozenset({"Cluster", "Namespace", "Subnet", "VirtualNetwork", "FunctionApp", "DatabaseService", "StorageAccount"})   # a part needs its container
DOMAIN_PREDICATES = ("inFailureDomain", "inZone", "locatedIn")
SERVICE_CLASSES = frozenset({"Microservice", "Service", "BusinessCapability", "BusinessService"})
DERIVATION = [
    "dependsOn: a hard, declared dependency",
    "candidateDependsOn: a soft dependency weighted by its confidence, marked inferred and unreviewed (left out unless the scenario includes unreviewed ones)",
    "realizedBy and hostedOn: hard dependencies",
    "a RedundancyGroup with members: a group that needs one member",
    f"partOf from a {sorted(REPLICATED_PARTS)} part: the whole needs any one of those parts",
    f"partOf into a {sorted(CONTAINERS)}: the part needs its container",
    "supports: the supported capability needs each service that supports it",
    f"{list(DOMAIN_PREDICATES)}: the target is a failure domain of the source",
    f"loss is weighted 1 for {sorted(SERVICE_CLASSES)} and 0 for everything else",
    "no capacities, delays, probabilities or repair times are recorded in the graph: none are assumed, so overload does not apply and propagation is immediate",
]


def from_snapshot(snapshot) -> dict:
    """A cascade model from one tenant's snapshot, by the stated rules in DERIVATION. Nodes with no part in any rule are left out."""
    names = [snapshot.name(i) for i in range(snapshot.n)]
    cls = [snapshot.classes[int(c)] for c in snapshot.cls]
    rows = [(names[a], snapshot.predicates[p], names[b], float(w), cls[a], cls[b])
            for a, b, p, w in zip(snapshot.src.tolist(), snapshot.dst.tolist(), snapshot.predicate.tolist(), snapshot.weight.tolist(), strict=True)]
    deps: dict[tuple[str, str], dict] = {}
    members: dict[str, list[str]] = {}
    domains: dict[str, set[str]] = {}
    declared_groups: set[str] = set()

    def add(source: str, target: str, **spec):
        if source != target:
            deps.setdefault((source, target), {"from": source, "to": target, **spec})

    for a, p, b, _w, ca, cb in rows:
        if p == "dependsOn":
            deps[(a, b)] = {"from": a, "to": b, "type": "hard", "origin": "declared"}
        elif p in ("realizedBy", "hostedOn"):
            add(a, b, type="hard", origin="declared")
        elif p == "member" and ca == "RedundancyGroup":
            declared_groups.add(a)
            members.setdefault(a, []).append(b)
        elif p == "partOf" and ca in REPLICATED_PARTS:
            members.setdefault(f"{b}#parts", []).append(a)
            add(b, f"{b}#parts", type="hard", origin="declared")
        elif p == "partOf" and cb in CONTAINERS:
            add(a, b, type="hard", origin="declared")
        elif p == "supports":
            add(b, a, type="hard", origin="declared")
        elif p in DOMAIN_PREDICATES:
            domains.setdefault(a, set()).add(b)
    for a, p, b, w, _, _ in rows:
        if p == "candidateDependsOn" and (a, b) not in deps:
            add(a, b, type="soft", weight=max(0.0, min(1.0, w)), origin="inferred", reviewed=False)
    used = ({x for pair in deps for x in pair} | {m for ms in members.values() for m in ms}) - set(members)
    used -= declared_groups
    class_of = dict(zip(names, cls, strict=True))
    nodes = [{"id": i, "kind": class_of.get(i, "node"), "weight": 1.0 if class_of.get(i) in SERVICE_CLASSES else 0.0, "domains": sorted(domains.get(i, ()))} for i in sorted(used)]
    groups = [{"id": g, "members": sorted(set(ms)), "mode": "k_of_n", "k": 1} for g, ms in sorted(members.items())]
    kept = [d for d in deps.values() if d["from"] in used and (d["to"] in used or d["to"] in members)]
    if not nodes:
        raise Invalid("the graph holds no relationship a cascade model can be derived from")
    return check_model({"schema": SCHEMA, "nodes": nodes, "groups": groups, "dependencies": kept})
