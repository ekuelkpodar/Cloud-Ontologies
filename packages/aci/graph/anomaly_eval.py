"""Labelled evaluation of the structural anomaly engine on generated estates (enterprise brief W06, W14).

Each case starts from the same generated estate after a run of ordinary steps, applies ordinary scaling plus at
most one labelled change, and asks the engine about that one step. A finding is a true positive when it comes from
the detector the case is labelled with and names a node the injected change touched; a finding that names no such
node is a false positive, whatever the case. Cases with no injected change, with a declared change, and with a
partial scan (declared and undeclared) are part of the same totals.

The estate, the ordinary churn and the injected changes are all generated. The figures say how the rules behave on
these cases; they are not a detection rate for a real estate.
"""

from __future__ import annotations

import numpy as np

from . import anomaly, sparse, spectral
from .sparse import Snapshot

CASES = ("unexpected_relationship_type", "new_dependency", "vanished_dependency", "dependency_cycle", "dependency_concentration", "redundancy_loss",
         "privilege_relationship", "ownership_change", "fragmentation", "layer_mismatch",
         "normal_scaling", "scale_down_to_two", "ordinary_rewiring", "declared_change",
         "partial_scan_declared", "partial_scan_undeclared", "small_partial_scan_undeclared")
DEVELOPMENT_SEEDS = tuple(range(5))       # looked at while the rules were written
GRADUAL_HELD_OUT_SEEDS = tuple(range(200, 220))   # for the gradual cases, added later; run once after their rule was fixed
GRADUAL_SPREADS = (1, 3, 9, 18)           # nine new callers of one quiet database, arriving over this many steps
HELD_OUT_SEEDS = tuple(range(100, 120))   # not looked at until the rules were fixed


class _Estate:
    def __init__(self, snapshot: Snapshot, rng: np.random.Generator):
        self.s, self.rng = snapshot, rng

    def of(self, name: str) -> np.ndarray:
        return np.flatnonzero(self.s.cls == self.s.classes.index(name))

    def edges(self, predicate: str) -> list[tuple[int, int]]:
        code = self.s.predicates.index(predicate)
        keep = self.s.predicate == code
        return list(zip(self.s.src[keep].tolist(), self.s.dst[keep].tolist(), strict=True))

    def pods_by_workload(self) -> dict[int, list[int]]:
        out: dict[int, list[int]] = {}
        for pod, workload in self.edges("partOf"):
            out.setdefault(workload, []).append(pod)
        return out

    def scale(self, up: int = 6, down: int = 4, spare: int | None = None) -> tuple[list, list, list]:
        """Ordinary scaling: new pods join workloads, and some pods leave workloads that keep at least two.
        `spare` names a workload that scaling leaves alone, so that a labelled change to it is the only change to it."""
        workloads, nodes = self.of("Workload"), self.of("Node")
        workloads = workloads[workloads != spare] if spare is not None else workloads
        add_nodes, add, remove = ["Pod"] * up, [], []
        for i in range(up):
            pod = self.s.n + i
            add += [(pod, int(self.rng.choice(workloads)), "partOf"), (pod, int(self.rng.choice(nodes)), "hostedOn")]
        hosted = dict(self.edges("hostedOn"))
        roomy = [(w, pods) for w, pods in sorted(self.pods_by_workload().items()) if len(pods) >= 4 and w != spare]
        for index in self.rng.permutation(len(roomy))[:down].tolist():
            workload, pods = roomy[index]
            pod = pods[int(self.rng.integers(len(pods)))]
            remove.append((pod, workload, "partOf"))
            if pod in hosted:
                remove.append((pod, hosted[pod], "hostedOn"))
        return add_nodes, add, remove


def baseline(seed: int, *, n: int = 1500, steps: int = 8) -> list[Snapshot]:
    """An estate and `steps` ordinary steps after it: scaling, plus one small undeclared rewiring of a role per step,
    so that the tenant's usual churn is not zero."""
    rng = np.random.default_rng(seed)
    out = [sparse.synthetic(n, seed=seed)]
    for _ in range(steps):
        estate = _Estate(out[-1], rng)
        add_nodes, add, remove = estate.scale()
        assumed = estate.edges("assumes")
        workload, role = assumed[int(rng.integers(len(assumed)))]
        other = int(rng.choice(estate.of("Role")))
        if other != role and (workload, other) not in set(assumed):
            remove.append((workload, role, "assumes"))
            add.append((workload, other, "assumes"))
        out.append(sparse.edit(out[-1], add_edges=add, remove_edges=remove, add_nodes=add_nodes))
    return out


def make_case(kind: str, current: Snapshot, rng: np.random.Generator) -> dict:
    """One step from `current`: ordinary scaling plus the labelled change. Returns the next snapshot, the context a
    well-run estate would supply, the detector expected to fire (or None) and the nodes the change touched."""
    estate = _Estate(current, rng)
    add_nodes, add, remove = estate.scale()
    services, databases, roles, teams, workloads = (estate.of(c) for c in ("Service", "Database", "Role", "Team", "Workload"))
    depends = estate.edges("dependsOn")
    service_set = set(services.tolist())
    between = [(a, b) for a, b in depends if a in service_set and b in service_set]
    have = set(depends)
    touched: set[int] = set()
    expected_nodes: frozenset = frozenset()
    incomplete: frozenset = frozenset()
    primary: str | None = kind

    def fresh_pair() -> tuple[int, int]:
        while True:
            a, b = sorted(rng.choice(services, 2, replace=False).tolist(), reverse=True)     # later depends on earlier: no loop is created
            if (a, b) not in have:
                return int(a), int(b)

    if kind == "unexpected_relationship_type":
        w, d = int(rng.choice(workloads)), int(rng.choice(databases))
        add.append((w, d, "canAccess"))
        touched = {w, d}
    elif kind == "new_dependency":
        a, b = fresh_pair()
        add += [(a, b, "dependsOn"), (a, b, "routesTo")]
        touched = {a, b}
    elif kind == "vanished_dependency":
        a, b = between[int(rng.integers(len(between)))]
        remove += [(a, b, "dependsOn"), (a, b, "routesTo")]
        touched = {a, b}
    elif kind == "dependency_cycle":
        a, b = between[int(rng.integers(len(between)))]
        add.append((b, a, "dependsOn"))
        touched = {a, b}
    elif kind == "dependency_concentration":
        counts = np.bincount([b for _, b in depends], minlength=current.n)
        quiet = [int(d) for d in databases if counts[d] <= 2]
        target = quiet[int(rng.integers(len(quiet)))]
        callers = [int(c) for c in rng.permutation(services).tolist() if (int(c), target) not in have][:9]
        add += [(c, target, "dependsOn") for c in callers]
        touched = {target, *callers}
    elif kind in ("redundancy_loss", "scale_down_to_two"):
        hosted = dict(estate.edges("hostedOn"))
        groups = [(w, pods) for w, pods in sorted(estate.pods_by_workload().items()) if len(pods) >= 4]
        workload, pods = groups[int(rng.integers(len(groups)))]
        add_nodes, add, remove = estate.scale(spare=workload)      # nothing else happens to this workload in the step
        keep = 1 if kind == "redundancy_loss" else 2                # two members left is a scale-down, not a loss of redundancy
        for pod in pods[keep:]:
            remove += [(pod, workload, "partOf")] + ([(pod, hosted[pod], "hostedOn")] if pod in hosted else [])
        touched = {workload, *pods} if kind == "redundancy_loss" else set()
        primary = kind if kind == "redundancy_loss" else None
    elif kind == "ordinary_rewiring":                               # what every ordinary step of this estate does: a workload takes another role
        assumed = estate.edges("assumes")
        workload, role = assumed[int(rng.integers(len(assumed)))]
        other = int(rng.choice([r for r in roles.tolist() if r != role and (workload, r) not in set(assumed)]))
        remove.append((workload, role, "assumes"))
        add.append((workload, other, "assumes"))
        primary = None
    elif kind == "privilege_relationship":
        granted = set(estate.edges("canAccess"))
        while True:
            r, d = int(rng.choice(roles)), int(rng.choice(databases))
            if (r, d) not in granted:
                break
        add.append((r, d, "canAccess"))
        touched = {r, d}
    elif kind == "ownership_change":
        owned = estate.edges("ownedBy")
        s, team = owned[int(rng.integers(len(owned)))]
        other = int(rng.choice([t for t in teams.tolist() if t != team]))
        remove.append((s, team, "ownedBy"))
        add.append((s, other, "ownedBy"))
        touched = {s, team, other}
    elif kind == "fragmentation":
        bridges = {tuple(b) for b in spectral.topology(current, layers=("service",), max_listed=10**6)["bridges"]}
        cuts = [(a, b) for a, b in between if (min(a, b), max(a, b)) in bridges]
        a, b = cuts[int(rng.integers(len(cuts)))]
        remove += [(a, b, "dependsOn"), (a, b, "routesTo")]
        touched = {a, b}
    elif kind == "layer_mismatch":
        a, b = fresh_pair()
        add.append((a, b, "routesTo"))
        touched = {a, b}
    elif kind == "normal_scaling":
        primary = None
    elif kind == "declared_change":
        a, b = fresh_pair()
        add += [(a, b, "dependsOn"), (a, b, "routesTo")]
        expected_nodes, primary = frozenset({a}), None
    elif kind in ("partial_scan_declared", "partial_scan_undeclared", "small_partial_scan_undeclared"):
        unseen = set(rng.choice(databases, 2 if kind.startswith("small") else max(2, len(databases) // 3), replace=False).tolist())
        for s, d, p in zip(current.src.tolist(), current.dst.tolist(), current.predicate.tolist(), strict=True):
            if s in unseen or d in unseen:
                remove.append((s, d, current.predicates[p]))
        touched = set(unseen)
        if kind == "partial_scan_declared":
            incomplete, primary = frozenset({"Database"}), "coverage_gap"
        elif kind == "partial_scan_undeclared":
            primary = "coverage_gap"                                # the engine should suspect it; anything else it reports is a false positive
            touched = set()
        else:
            primary = None                                         # too small to suspect: whatever is reported is a false positive
            touched = set()
    else:
        raise ValueError(f"unknown case {kind!r}")
    return {"kind": kind, "after": sparse.edit(current, add_edges=add, remove_edges=remove, add_nodes=add_nodes), "primary": primary, "touched": touched,
            "context": anomaly.Context(expected_nodes=expected_nodes, incomplete_classes=incomplete)}


def _names(finding: dict) -> set[str]:
    out = set(finding["subject"].split("|"))
    for item in finding["evidence"]:
        out |= {str(v) for k, v in item.items() if k in ("from", "to")}
        out |= {str(x) for x in item.get("former_peers", [])}
    return out


def evaluate(seeds=HELD_OUT_SEEDS, *, n: int = 1500, repeats: int = 2, spectral_checks: bool = True) -> dict:
    """Run every case kind `repeats` times per seed and score the findings."""
    per: dict[str, dict[str, int]] = {d: {"tp": 0, "fp": 0, "fn": 0} for d in anomaly.DETECTORS}
    by_case: dict[str, dict[str, int]] = {k: {"cases": 0, "detected": 0, "false_positives": 0} for k in CASES}
    false_by_detector_and_case: dict[str, int] = {}
    misses: list[dict] = []
    steps = assets = 0
    for seed in seeds:
        history = baseline(seed, n=n)
        current = history[-1]
        for kind in CASES:
            for repeat in range(repeats):
                case = make_case(kind, current, np.random.default_rng([seed, CASES.index(kind), repeat]))
                result = anomaly.compare(current, case["after"], history=history, context=case["context"], spectral_checks=spectral_checks)
                touched = {str(t) for t in case["touched"]}
                steps, assets = steps + 1, assets + case["after"].n
                by_case[kind]["cases"] += 1
                hit = False
                for finding in result["findings"]:
                    explained = bool(_names(finding) & touched) or (finding["detector"] in ("topology_churn", "spectral_drift") and bool(touched)) \
                        or (finding["detector"] == "coverage_gap" and case["primary"] == "coverage_gap")
                    if finding["detector"] == case["primary"] and explained:
                        hit = True
                    if not explained:
                        per[finding["detector"]]["fp"] += 1
                        by_case[kind]["false_positives"] += 1
                        key = f"{finding['detector']} in {kind}"
                        false_by_detector_and_case[key] = false_by_detector_and_case.get(key, 0) + 1
                if case["primary"] is not None:
                    per[case["primary"]]["tp" if hit else "fn"] += 1
                    by_case[kind]["detected"] += hit
                    if not hit and len(misses) < 20:
                        misses.append({"seed": seed, "case": kind, "repeat": repeat, "other_findings": sorted({f["detector"] for f in result["findings"]})})

    def score(c: dict) -> dict:
        precision = c["tp"] / (c["tp"] + c["fp"]) if c["tp"] + c["fp"] else None
        recall = c["tp"] / (c["tp"] + c["fn"]) if c["tp"] + c["fn"] else None
        f1 = 2 * precision * recall / (precision + recall) if precision and recall else (0.0 if precision is not None and recall is not None else None)
        return c | {"precision": precision, "recall": recall, "f1": f1, "false_positives_per_asset_step": c["fp"] / assets}
    total_fp = sum(c["fp"] for c in per.values())
    return {"engine_version": anomaly.ENGINE_VERSION, "generated_not_observed": True, "seeds": list(seeds), "nodes_per_estate": n, "steps_scored": steps,
            "asset_steps": assets, "repeats_per_case_and_seed": repeats,
            "detectors": {d: score(c) for d, c in per.items()}, "cases": by_case,
            "false_positives_total": total_fp, "false_positives_per_asset_step": total_fp / assets,
            "false_positives_by_detector_and_case": dict(sorted(false_by_detector_and_case.items(), key=lambda kv: -kv[1])),
            "missed": misses,
            "detection_delay_steps": {"value": 0, "note": "every case here is a change within one step and is judged at that step; see `gradual` for a change spread over several steps"},
            "not_evaluated": ["symmetry_break (no labelled case)", "gradual drift other than the slowly built concentration scored under `gradual`", "seasonality", "real estates"]}


def gradual_case(seed: int, spread: int, *, n: int = 1500, total: int = 9, window: int | None = None) -> dict:
    """Nine services start to rely on one quiet database, spread evenly over `spread` steps of ordinary scaling (with
    18 steps, one arrives every second step). Each step is compared with the one before, given the earlier steps as
    history; `window` limits how many earlier steps are given. Returns the first step at which the concentration was
    reported for that database, and how many concentration findings named some other node."""
    history = baseline(seed, n=n)
    rng = np.random.default_rng([seed, 9_001, spread])
    estate = _Estate(history[-1], rng)
    depends = estate.edges("dependsOn")
    counts = np.bincount([b for _, b in depends], minlength=history[-1].n)
    quiet = [int(d) for d in estate.of("Database") if counts[d] <= 2]
    target = quiet[int(rng.integers(len(quiet)))]
    callers = [int(c) for c in rng.permutation(estate.of("Service")).tolist() if (int(c), target) not in set(depends)][:total]
    arrivals: list[list[int]] = [[] for _ in range(spread)]
    for i, caller in enumerate(callers):
        arrivals[(i * spread) // total if spread > total else i % spread].append(caller)
    steps, first, elsewhere, arrived, arrived_at_first = list(history), None, 0, 0, None
    for index, chunk in enumerate(arrivals, start=1):
        add_nodes, add, remove = _Estate(steps[-1], rng).scale()
        after = sparse.edit(steps[-1], add_edges=[*add, *((c, target, "dependsOn") for c in chunk)], remove_edges=remove, add_nodes=add_nodes)
        given = steps if window is None else steps[-(window + 1):]
        result = anomaly.compare(steps[-1], after, history=given, spectral_checks=False)
        arrived += len(chunk)
        for finding in result["findings"]:
            if finding["detector"] == "dependency_concentration":
                if finding["subject"] == str(after.name(target)):
                    if first is None:
                        first, arrived_at_first = index, arrived
                else:
                    elsewhere += 1
        steps.append(after)
    return {"seed": seed, "spread": spread, "first_reported_at_step": first, "callers_arrived_by_then": arrived_at_first, "reported_elsewhere": elsewhere}


def evaluate_gradual(seeds=GRADUAL_HELD_OUT_SEEDS, *, n: int = 1500, windows=(None, 4)) -> dict:
    """How late a slowly built concentration is reported, with all earlier steps given and with only a few."""
    out: dict = {"what": "nine new callers of one quiet database arriving over several steps of ordinary scaling", "generated_not_observed": True,
                 "seeds": [int(seeds[0]), int(seeds[-1])], "nodes_per_estate": n, "engine_version": anomaly.ENGINE_VERSION, "spreads": {}}
    for window in windows:
        for spread in GRADUAL_SPREADS:
            cases = [gradual_case(seed, spread, n=n, window=window) for seed in seeds]
            found = [c for c in cases if c["first_reported_at_step"] is not None]
            out["spreads"][f"{spread} steps, {'all earlier steps' if window is None else f'{window} earlier steps'} given"] = {
                "cases": len(cases), "reported": len(found), "missed": len(cases) - len(found),
                "median_step_first_reported": float(np.median([c["first_reported_at_step"] for c in found])) if found else None,
                "median_callers_arrived_by_then": float(np.median([c["callers_arrived_by_then"] for c in found])) if found else None,
                "concentration_reported_on_other_nodes": sum(c["reported_elsewhere"] for c in cases)}
    out["limits"] = ["The comparison sees only the earlier steps it is given: growth slower than that window is missed, as the rows with 4 earlier steps show.",
                     "One shape of gradual change, on generated estates. Seasonality and real estates are not evaluated.",
                     "Reported means reported at some step before the growth ended; the median step says how late."]
    return out
