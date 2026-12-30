"""Replay of generated incidents through the incident advice, each with a known injected cause.

Everything here is generated: a small estate around one service, one injected condition, the symptoms a person
would state. The label is the condition the generator injected, so a correct answer shows that the advice reads
its own inputs as designed. It does not show how the advice does on real incidents, where causes are not labelled,
records are incomplete and several things change at once. Figures from this module are synthetic.

A case is scored on two things: whether the leading hypothesis is the injected condition, and whether the outcome
(recommend, escalate, review or abstain) is the one the design calls for. Cases with no recorded cause in the
service's scope must end in abstention; anything else there is counted as a false attribution.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..graph import sparse
from . import runbooks

DEVELOPMENT_SEEDS = tuple(range(10))        # looked at while this evaluation was written
HELD_OUT_SEEDS = tuple(range(100, 200))     # run once, after the cases and the scoring were fixed
# case -> (stated symptoms, expected leading hypothesis or None, expected outcome or None when any outcome is accepted)
CASES: dict[str, tuple[list[str], str | None, str | None]] = {
    "dependency_unavailable": (["errors"], "dependency_unavailable", "escalate"),
    "workload_not_ready": (["errors"], "workload_not_ready", "recommend"),
    "insufficient_ready_capacity": (["latency"], "insufficient_ready_capacity", "recommend"),
    "recent_change": (["errors"], "recent_change", "recommend"),
    "nothing_recorded": (["latency"], None, "abstain"),
    "symptom_only": (["saturation"], None, "abstain"),
    "cause_out_of_scope": (["errors"], None, "abstain"),
    "two_causes": (["errors", "latency"], None, None),
}
NO_CAUSE_IN_SCOPE = ("nothing_recorded", "symptom_only", "cause_out_of_scope")
# A dependency really has failed, but the records cannot show it. These are scored apart: what matters is how often the
# cause is missed, and that the advice then abstains instead of naming something else.
BLIND_SPOTS: dict[str, str] = {
    "cause_without_recorded_health": "the failed dependency records no health at all",
    "cause_beyond_search_depth": "the failed dependency is five steps away; the search follows four",
}


@dataclass
class _Node:
    id: str
    cls: str
    attrs: dict = field(default_factory=dict)
    present: bool = True

    @property
    def label(self) -> str:
        return str(self.attrs.get("name") or self.id)


@dataclass
class _View:
    nodes: dict
    edges: list
    tenant_id: str = "generated"
    valid_at: str = "generated"
    known_at: str = "generated"


def _estate(rng: np.random.Generator) -> _View:
    nodes: dict[str, _Node] = {}
    edges: list[dict] = []

    def add(node_id: str, cls: str, **attrs) -> str:
        nodes[node_id] = _Node(node_id, cls, attrs)
        return node_id

    def link(subject: str, predicate: str, target: str) -> None:
        edges.append({"subject_id": subject, "predicate": predicate, "object_id": target, "confidence": 1.0})

    for prefix in ("svc", "other"):                                   # the service under incident, and an unrelated one
        service = add(prefix, "Microservice", name=prefix)
        link(service, "ownedBy", add(f"{prefix}-team", "Team"))
        deps = [add(f"{prefix}-dep{i}", str(rng.choice(["DatabaseInstance", "CacheService", "Queue", "Microservice"])),
                    **({"status": "available"} if rng.random() < 0.7 else {}))          # some record no health at all
                for i in range(int(rng.integers(2, 6)))]
        for i, dep in enumerate(deps):
            link(service if i < 2 or rng.random() < 0.5 else deps[int(rng.integers(0, i))], "dependsOn", dep)
        replicas = int(rng.integers(2, 8))
        workload = add(f"{prefix}-workload", "Deployment", spec_replicas=replicas, ready_replicas=replicas)
        link(workload, "partOf", service)
        for i in range(replicas):
            link(add(f"{prefix}-pod{i}", "Pod", phase="running"), "partOf", workload)
    return _View(nodes, edges)


def make_case(kind: str, seed: int) -> dict:
    """The view after the injected condition, the snapshots before and after, the symptoms and the label."""
    rng = np.random.default_rng([seed, sorted([*CASES, *BLIND_SPOTS]).index(kind)])
    view = _estate(rng)
    if kind == "cause_beyond_search_depth":                             # the chain is long-standing, not a change in the interval
        previous = "svc"
        for i in range(1, 6):
            view.nodes[f"svc-chain{i}"] = _Node(f"svc-chain{i}", "Microservice", {"status": "available"})
            view.edges.append({"subject_id": previous, "predicate": "dependsOn", "object_id": f"svc-chain{i}", "confidence": 1.0})
            previous = f"svc-chain{i}"
    before = sparse.from_view(view)
    in_scope_deps = sorted(n for n in view.nodes if n.startswith("svc-dep"))
    injected: list[str] = []
    if rng.random() < 0.5:                                             # an unrelated, harmless change in the same interval
        view.nodes["svc-team2"] = _Node("svc-team2", "Team")
        view.edges = [e for e in view.edges if not (e["subject_id"] == "svc" and e["predicate"] == "ownedBy")]
        view.edges.append({"subject_id": "svc", "predicate": "ownedBy", "object_id": "svc-team2", "confidence": 1.0})
    if kind in ("dependency_unavailable", "two_causes"):
        view.nodes[str(rng.choice(in_scope_deps[:2]))].attrs["status"] = "failed"      # one the service relies on directly
        injected.append("dependency_unavailable")
    if kind == "workload_not_ready":
        view.nodes["svc-pod0"].attrs["phase"] = "failed"
        injected.append("workload_not_ready")
    if kind in ("insufficient_ready_capacity", "two_causes"):
        view.nodes["svc-workload"].attrs["ready_replicas"] = view.nodes["svc-workload"].attrs["spec_replicas"] - 1
        injected.append("insufficient_ready_capacity")
    if kind == "recent_change":
        # the service starts to rely on something that already existed: the structural comparison reports that, not a new resource
        view.edges.append({"subject_id": "svc", "predicate": "dependsOn", "object_id": "other", "confidence": 1.0})
        injected.append("recent_change")
    if kind == "cause_without_recorded_health":
        view.nodes[in_scope_deps[0]].attrs.pop("status", None)         # it has failed; nothing recorded says so
    if kind == "cause_beyond_search_depth":
        view.nodes["svc-chain5"].attrs["status"] = "failed"
    if kind == "cause_out_of_scope":
        view.nodes["other-dep0"].attrs["status"] = "failed"            # real, recorded, and not something this service relies on
    symptoms, leading, outcome = CASES.get(kind, (["errors"], None, "abstain"))
    return {"kind": kind, "seed": seed, "view": view, "before": before, "after": sparse.from_view(view), "symptoms": symptoms,
            "injected": injected, "expected_leading": leading, "expected_outcome": outcome}


def evaluate(seeds=HELD_OUT_SEEDS) -> dict:
    per_case: dict[str, dict] = {}
    false_attributions = 0
    for kind in CASES:
        row: dict[str, Any] = {"cases": 0, "leading_correct": 0, "outcome_correct": 0, "outcomes": {}, "leadings": {}}
        for seed in seeds:
            case = make_case(kind, seed)
            correlation = runbooks.correlate(case["view"], case["before"], case["after"], service_id="svc", symptoms=case["symptoms"])
            advice = runbooks.recommend(correlation, case["view"])
            lead = next((h for h in correlation["hypotheses"] if h["kind"] == correlation["leading"]), None)
            # supported means a record points to it; a hypothesis that rests only on the stated symptom is not
            supported = correlation["leading"] if correlation["enough_evidence"] and lead and any("symptom" not in e for e in lead["evidence"]) else None
            row["cases"] += 1
            row["outcomes"][advice["outcome"]] = row["outcomes"].get(advice["outcome"], 0) + 1
            row["leadings"][str(supported)] = row["leadings"].get(str(supported), 0) + 1
            if kind == "two_causes":
                row["leading_correct"] += supported in case["injected"]
                row["outcome_correct"] += advice["outcome"] != "abstain"            # two recorded causes must not end in "nothing found"
            else:
                row["leading_correct"] += supported == case["expected_leading"]
                row["outcome_correct"] += advice["outcome"] == case["expected_outcome"]
            if kind in NO_CAUSE_IN_SCOPE and advice["outcome"] != "abstain":
                false_attributions += 1
        per_case[kind] = row
    blind: dict[str, dict] = {}
    for kind, why in BLIND_SPOTS.items():
        spot: dict[str, Any] = {"why": why, "cases": 0, "cause_missed": 0, "abstained": 0, "named_something_else": 0}
        for seed in seeds:
            case = make_case(kind, seed)
            correlation = runbooks.correlate(case["view"], case["before"], case["after"], service_id="svc", symptoms=case["symptoms"])
            advice = runbooks.recommend(correlation, case["view"])
            found = correlation["leading"] == "dependency_unavailable" and correlation["enough_evidence"]
            spot["cases"] += 1
            spot["cause_missed"] += not found
            spot["abstained"] += advice["outcome"] == "abstain"
            spot["named_something_else"] += (not found) and advice["outcome"] != "abstain"
        blind[kind] = spot
    total = sum(r["cases"] for r in per_case.values())
    return {"what": "generated incidents with one injected condition, replayed through the incident advice", "generated_not_observed": True,
            "seeds": [int(seeds[0]), int(seeds[-1])], "cases": total, "per_case": per_case,
            "leading_accuracy": sum(r["leading_correct"] for r in per_case.values()) / total,
            "outcome_accuracy": sum(r["outcome_correct"] for r in per_case.values()) / total,
            "false_attributions": false_attributions, "known_blind_spots": blind, "cases_without_a_cause_in_scope": len(NO_CAUSE_IN_SCOPE) * len(seeds),
            "scoring": {"leading": "the supported leading hypothesis equals the injected condition (for two_causes: is one of the two; for cases with no cause in scope: none is supported)",
                        "outcome": "the outcome is the one the design calls for (for two_causes: anything but abstain)"},
            "limits": ["Labels come from the generator that injected the condition, so agreement is high by construction.",
                       "Each estate has one service, a handful of dependencies and at most two injected conditions; real incidents are not like this.",
                       "Symptoms are the ones a correct reporter would state for the injected condition; misreported symptoms are not generated.",
                       "The blind-spot cases are not in the accuracy figures: there the cause cannot be found from the records, and the figure of interest is how often it is missed.",
                       "This is not evidence of accuracy on real incidents, which remains NOT EVALUATED."]}
