"""Score the graph against an independently labelled corpus (brief §Acceptance: inventory recall, hard-dependency
precision and recall).

The labels are the truth set, so they must come from someone who read the raw sources, not from this system's
output: the generated graph is never its own truth set. This module only scores; it cannot check who wrote a file,
so every report repeats the file's own provenance statement and says whether the stated targets may be claimed.

Label file (JSON):
  {"schema": "aci-labels-1", "tenant_id": "...", "valid_at": "<UTC time>", "known_at": "<UTC time, optional>",
   "labelled_by": "<who>", "method": "<how the labels were produced>", "independent": true|false,
   "resources": [{"provider", "native_kind", "native_id", "partition"?, "scope"?, "incarnation"?}],
   "resource_scope": {"providers": [...]} (optional: only these providers are counted as possibly spurious),
   "hard_dependencies": [{"from": <resource ref>, "to": <resource ref>}]}
Resources are named by their identity tuple, never by a display name.
"""
from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from ..graph.view import GraphView
from ..ingestion.envelope import Ref
from ..store.db import Database

SCHEMA = "aci-labels-1"
TARGETS = {"inventory_recall": 0.99, "hard_dependency_precision": 0.95, "hard_dependency_recall": 0.90}
MAX_ITEMS = 200_000


class LabelError(ValueError):
    pass


def _ref(raw: Any, where: str) -> Ref:
    if not isinstance(raw, dict):
        raise LabelError(f"{where}: a resource reference must be an object")
    try:
        return Ref(**raw)
    except (ValidationError, TypeError) as exc:
        raise LabelError(f"{where}: not a valid resource reference ({type(exc).__name__})") from exc


def _ratio(hit: int, total: int) -> float | None:
    return hit / total if total else None


def score(db: Database, labels: dict) -> dict:
    """Compare the point-in-time view with the labels. Never writes anything."""
    if not isinstance(labels, dict) or labels.get("schema") != SCHEMA:
        raise LabelError(f"label file must declare schema '{SCHEMA}'")
    tenant, valid_at = labels.get("tenant_id"), labels.get("valid_at")
    if not isinstance(tenant, str) or not tenant or not isinstance(valid_at, str) or not valid_at:
        raise LabelError("label file needs tenant_id and valid_at")
    resources, deps = labels.get("resources", []), labels.get("hard_dependencies", [])
    if not isinstance(resources, list) or not isinstance(deps, list) or len(resources) + len(deps) > MAX_ITEMS:
        raise LabelError(f"resources and hard_dependencies must be lists of at most {MAX_ITEMS} items together")
    view = GraphView(db, tenant, valid_at, labels.get("known_at"))

    # ---- inventory
    labelled: dict[str, Ref] = {}
    for i, raw in enumerate(resources):
        ref = _ref(raw, f"resources[{i}]")
        labelled[view.canonical(ref.resource_id(tenant))] = ref
    present = {node_id: node for node_id, node in view.nodes.items() if node.present}
    found = [rid for rid in labelled if rid in present]
    missed = [rid for rid in labelled if rid not in present]
    scope = labels.get("resource_scope") or {}
    providers = set(scope.get("providers") or {ref.provider for ref in labelled.values()})
    spurious = [node for rid, node in present.items() if rid not in labelled and node.provider in providers]
    by_class: dict[str, dict[str, int]] = {}
    for rid, ref in labelled.items():
        entry = by_class.setdefault(ref.native_kind, {"labelled": 0, "found": 0})
        entry["labelled"] += 1
        entry["found"] += rid in present
    inventory: dict[str, Any] = {"labelled": len(labelled), "found": len(found), "recall": _ratio(len(found), len(labelled)),
                 "missed": [labelled[r].model_dump() for r in missed],
                 "spurious_count": len(spurious), "spurious_scope_providers": sorted(providers),
                 "spurious": sorted(({"id": n.id, "provider": n.provider, "native_kind": n.native_kind, "class": n.cls, "origin": n.origin}
                                     for n in spurious), key=lambda r: (r["provider"], r["native_kind"], r["id"])),
                 "support_by_native_kind": dict(sorted(by_class.items()))}

    # ---- declared hard dependencies
    truth: set[tuple[str, str]] = set()
    unresolved = []
    for i, raw in enumerate(deps):
        if not isinstance(raw, dict) or set(raw) != {"from", "to"}:
            raise LabelError(f"hard_dependencies[{i}]: expected exactly 'from' and 'to'")
        a, b = _ref(raw["from"], f"hard_dependencies[{i}].from"), _ref(raw["to"], f"hard_dependencies[{i}].to")
        pair = (view.canonical(a.resource_id(tenant)), view.canonical(b.resource_id(tenant)))
        gone = [side for side, rid in zip(("from", "to"), pair, strict=True) if rid not in present]
        if gone:
            unresolved.append({"from": a.model_dump(), "to": b.model_dump(), "endpoint_not_in_graph": gone})
        truth.add(pair)
    dependents = {a for a, _ in truth}
    claimed: set[tuple[str, str]] = set()
    contested = 0
    for node_id in present:
        for dep in view.dependencies(node_id):
            if dep["strength"] == "hard":
                claimed.add((node_id, dep["provider"]))
                contested += bool(dep["contested"])
    # precision is judged only where the labeller looked: dependents that appear in the labels
    judged = {pair for pair in claimed if pair[0] in dependents} if truth else set()
    true_pos = truth & claimed
    support: dict[str, dict[str, int]] = {}
    for src, dst in truth:
        cls = present[src].cls if src in present else "(dependent not in graph)"
        entry = support.setdefault(cls, {"labelled": 0, "found": 0})
        entry["labelled"] += 1
        entry["found"] += (src, dst) in claimed
    dependencies: dict[str, Any] = {"labelled": len(truth), "claimed_for_labelled_dependents": len(judged), "true_positives": len(true_pos),
                    "precision": _ratio(len(true_pos & judged), len(judged)), "recall": _ratio(len(true_pos), len(truth)),
                    "false_positives": [{"from": a, "to": b} for a, b in sorted(judged - truth)],
                    "false_negatives": [{"from": a, "to": b} for a, b in sorted(truth - claimed)],
                    "unresolved": unresolved, "contested_hard_claims_in_graph": contested,
                    "claimed_outside_labelled_dependents": len(claimed) - len(judged),
                    "support_by_dependent_class": dict(sorted(support.items()))}

    independent = labels.get("independent") is True and bool(labels.get("labelled_by")) and bool(labels.get("method"))
    measured: dict[str, float | None] = {"inventory_recall": inventory["recall"], "hard_dependency_precision": dependencies["precision"],
                "hard_dependency_recall": dependencies["recall"]}
    targets = {name: {"target": target, "measured": value, "met": None if value is None else value >= target}
               for name, target in TARGETS.items() for value in [measured[name]]}
    return {"schema": "aci-corpus-score-1", "tenant_id": tenant, "time_scope": {"valid_at": view.valid_at, "known_at": view.known_at},
            "provenance": {"labelled_by": labels.get("labelled_by"), "method": labels.get("method"),
                           "declared_independent": labels.get("independent") is True},
            "claimable": independent,
            "claim_note": ("The label file declares itself independent of this system; that statement is the file's own and was not checked."
                           if independent else
                           "NOT an acceptance result: the label file does not declare an independent labeller and method. "
                           "These numbers only show that the scorer runs."),
            "inventory": inventory, "hard_dependencies": dependencies, "targets": targets,
            "limitations": ["Spurious resources are counted only for the providers in scope and are reported separately from recall.",
                            "Precision is judged only for dependents that appear in the labels; other hard claims are counted, not judged.",
                            "Only declared hard dependencies are scored; observed calls and soft or optional dependencies are not."]}
