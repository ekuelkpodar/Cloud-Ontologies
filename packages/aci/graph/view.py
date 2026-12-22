"""Point-in-time graph view and dependency evaluation.

A view answers "what was true at `valid_at`, as known at `known_at`" for ONE tenant.
It is built from the assertion store and never mixes tenants: every query is filtered by
tenant, and edges whose endpoints are unknown to the tenant are reported as unresolved,
never joined to a same-named resource elsewhere.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, overload

from ucio.temporal import norm_ts
from ucio.vocab import family_of

from ..store.db import Database
from ..store.history import History

EDGE_KINDS = ("link", "relation", "dependency")
SEVERITY = {"Operational": 0, "Degraded": 1, "ImpactUnknown": 2, "Unavailable": 3}
STRENGTH_ORDER = {"hard": 3, "unknown": 2, "soft": 1, "optional": 0}
UNASSIGNED_NATIVE_ID = "@unassigned"


@dataclass
class Node:
    id: str
    cls: str
    provider: str
    native_kind: str
    origin: str
    present: bool
    attrs: dict = field(default_factory=dict)
    sources: list = field(default_factory=list)
    merged_ids: list = field(default_factory=list)   # ids absorbed into this node by a recorded merge decision

    @property
    def label(self) -> str:
        return str(self.attrs.get("display_name") or self.attrs.get("name") or self.attrs.get("address") or self.id)

    def as_dict(self) -> dict:
        return {"id": self.id, "class": self.cls, "family": family_of(self.cls), "provider": self.provider, "native_kind": self.native_kind,
                "origin": self.origin, "present": self.present, "label": self.label, "attributes": self.attrs,
                "sources": self.sources, **({"merged_ids": sorted(self.merged_ids)} if self.merged_ids else {})}


class GraphView:
    def __init__(self, db: Database, tenant_id: str, valid_at: str, known_at: str | None = None):
        self.db, self.tenant_id = db, tenant_id
        self.valid_at = norm_ts(valid_at)
        self.known_at = norm_ts(known_at) if known_at else self.valid_at
        rows = History(db).as_of(tenant_id, self.valid_at, self.known_at)
        resources = {r["resource_id"]: r for r in db.query("SELECT * FROM resources WHERE tenant_id = ?", (tenant_id,))}
        self.nodes: dict[str, Node] = {}
        self.edges: list[dict] = []
        self.unresolved: list[dict] = []
        self.merged_into: dict[str, str] = self._merges(db)
        if self.merged_into:
            rows = self._apply_merges(rows)
        for row in rows:
            if row["kind"] in ("state", "group"):
                res = resources.get(row["subject_id"])
                if res is None:
                    continue
                node = self.nodes.get(row["subject_id"])
                attrs = {k: v for k, v in row["value"].items() if k != "class"}
                if node is None:
                    node = self.nodes[row["subject_id"]] = Node(row["subject_id"], row["value"].get("class", res["canonical_class"]),
                                                               res["provider"], res["native_kind"], res["origin"], True)
                node.attrs.update(attrs)
                node.sources.append({"source": row["source"], "assertion_id": row["assertion_id"], "evidence_kind": row["evidence_kind"],
                                     "valid_from": row["valid_from"], "recorded_from": row["recorded_from"]})
        for row in rows:
            if row["kind"] not in EDGE_KINDS:
                continue
            self.edges.append(row)
            for end in (row["subject_id"], row["object_id"]):
                if end in self.nodes:
                    continue
                res = resources.get(end)
                if res is None:
                    self.unresolved.append({"assertion_id": row["assertion_id"], "predicate": row["predicate"], "missing": end})
                else:  # known to the tenant, but with no state at this time (deleted, or not yet observed)
                    self.nodes[end] = Node(end, res["canonical_class"], res["provider"], res["native_kind"], res["origin"], False)
        self._out: dict[str, list[dict]] = {}
        self._in: dict[str, list[dict]] = {}
        for e in self.edges:
            self._out.setdefault(e["subject_id"], []).append(e)
            self._in.setdefault(e["object_id"], []).append(e)
        self._conflicts: list[dict] | None = None
        for absorbed, survivor in self.merged_into.items():
            if survivor in self.nodes:
                self.nodes[survivor].merged_ids.append(absorbed)

    # ------------------------------------------------------------------ identity merges
    def _merges(self, db: Database) -> dict[str, str]:
        """absorbed id -> surviving id, from merge decisions effective at `valid_at` and recorded by `known_at`, minus reversed
        ones. The store is untouched: a merge only changes how this view presents the two histories, and a reversal undoes it."""
        decisions = db.query("SELECT id, decision, subject_id, other_id, reverses FROM identity_decisions WHERE tenant_id = ? "
                             "AND recorded_at <= ? AND valid_from <= ? ORDER BY id", (self.tenant_id, self.known_at, self.valid_at))
        reversed_ids = {d["reverses"] for d in decisions if d["decision"] == "reverse" and d["reverses"] is not None}
        parent: dict[str, str] = {}

        def root(x: str) -> str:
            while x in parent:
                x = parent[x]
            return x

        for d in decisions:
            if d["decision"] != "merge" or d["id"] in reversed_ids or not d["other_id"]:
                continue
            survivor, absorbed = root(d["subject_id"]), root(d["other_id"])
            if survivor != absorbed:
                parent[absorbed] = survivor
        return {x: root(x) for x in parent}

    def _apply_merges(self, rows: list[dict]) -> list[dict]:
        out: list[dict] = []
        absorbed_state: list[dict] = []
        for row in rows:
            s, o = self.merged_into.get(row["subject_id"]), self.merged_into.get(row["object_id"]) if row["object_id"] else None
            if s is None and o is None:
                out.append(row)
                continue
            new = {**row, "subject_id": s or row["subject_id"], "object_id": o or row["object_id"],
                   "merged_from": {k: row[k] for k, m in (("subject_id", s), ("object_id", o)) if m}}
            if new["kind"] in EDGE_KINDS and new["subject_id"] == new["object_id"]:
                continue                      # an edge between the two merged records is not a self-dependency
            (absorbed_state if s and new["kind"] in ("state", "group") else out).append(new)
        return absorbed_state + out           # the survivor's own attributes are applied last, so they win

    def canonical(self, node_id: str) -> str:
        return self.merged_into.get(node_id, node_id)

    # ------------------------------------------------------------------ navigation
    def out_edges(self, node_id: str, predicate: str | None = None) -> list[dict]:
        return [e for e in self._out.get(node_id, []) if predicate is None or e["predicate"] == predicate]

    def in_edges(self, node_id: str, predicate: str | None = None) -> list[dict]:
        return [e for e in self._in.get(node_id, []) if predicate is None or e["predicate"] == predicate]

    @overload
    def label(self, node_id: str) -> str: ...

    @overload
    def label(self, node_id: None) -> None: ...

    def label(self, node_id: str | None) -> str | None:
        return self.nodes[node_id].label if node_id in self.nodes else node_id

    def find(self, cls: str | None = None, label: str | None = None) -> list[Node]:
        """Lookup for display and tests only. Labels are not keys: several nodes may match."""
        return sorted((n for n in self.nodes.values() if (cls is None or n.cls == cls) and (label is None or n.label == label)),
                      key=lambda n: n.id)

    def conflicts(self) -> list[dict]:
        if self._conflicts is None:
            ids = {e["assertion_id"] for e in self.edges}
            rows = self.db.query("SELECT * FROM conflicts WHERE tenant_id = ? AND detected_at <= ? ORDER BY id", (self.tenant_id, self.known_at))
            self._conflicts = [r for r in rows if r["assertion_a"] in ids and r["assertion_b"] in ids
                               and (r["resolved_at"] is None or r["resolved_at"] > self.known_at)]
        return self._conflicts

    def owner(self, node_id: str) -> dict:
        """assigned | explicitly-unassigned | unknown (no record). Unknown is not 'unassigned'."""
        claims = self.out_edges(node_id, "ownedBy")
        if not claims:
            return {"status": "unknown", "owner": None, "label": None, "assertions": []}
        owners = sorted({c["object_id"] for c in claims})
        native = self.db.scalar("SELECT native_id FROM native_ids WHERE tenant_id = ? AND resource_id = ?", (self.tenant_id, owners[0]))
        status = "contested" if len(owners) > 1 else ("explicitly-unassigned" if native == UNASSIGNED_NATIVE_ID else "assigned")
        return {"status": status, "owner": owners[0] if status == "assigned" else None,
                "label": self.label(owners[0]) if status == "assigned" else None,
                "assertions": [self.edge_dict(c) for c in claims]}

    def edge_dict(self, e: dict) -> dict:
        return {"assertion_id": e["assertion_id"], "kind": e["kind"], "subject": e["subject_id"], "predicate": e["predicate"],
                "object": e["object_id"], "subject_label": self.label(e["subject_id"]), "object_label": self.label(e["object_id"]),
                "valid_from": e["valid_from"], "valid_to": e["valid_to"], "recorded_from": e["recorded_from"],
                "recorded_to": e["recorded_to"], "evidence_kind": e["evidence_kind"], "origin": e["origin"], "source": e["source"],
                "confidence": e["confidence"], "details": e["value"]}

    def neighborhood(self, center: str, depth: int = 1, limit: int = 400, direction: str = "both",
                     predicates: frozenset[str] | set[str] | None = None) -> dict:
        """Entities within `depth` steps of `center`. `direction` follows edges out of each entity ("out"), into it ("in") or
        both; `predicates` restricts which relationships are followed. `truncated` says the limit cut the result short."""
        seen, frontier, truncated = {center}, {center}, False
        for _ in range(max(0, depth)):
            nxt = set()
            for n in sorted(frontier):
                edges = (self._out.get(n, []) if direction in ("out", "both") else []) + (self._in.get(n, []) if direction in ("in", "both") else [])
                for e in edges:
                    if predicates is not None and e["predicate"] not in predicates:
                        continue
                    for end in (e["subject_id"], e["object_id"]):
                        if end in seen or end not in self.nodes:
                            continue
                        if len(seen) >= limit:
                            truncated = True
                            continue
                        seen.add(end)
                        nxt.add(end)
            frontier = nxt
        return self.as_dict(seen) | {"direction": direction, "truncated": truncated,
                                     "predicates": sorted(predicates) if predicates is not None else None}

    def shortest_path(self, source: str, target: str, max_hops: int = 12) -> list[dict] | None:
        """Fewest statements linking two resources at this view's times, following relationships in either direction.
        Each hop names the statement and whether it was followed as stated ("forward") or against it ("reverse").
        None when no path of at most `max_hops` exists. Ties are broken by statement id, so the result is stable."""
        if source == target:
            return []
        came: dict[str, tuple[str, dict, str]] = {}
        seen, frontier = {source}, [source]
        for _ in range(max_hops):
            nxt: list[str] = []
            for n in frontier:
                steps = [(e["object_id"], e, "forward") for e in self._out.get(n, [])] + [(e["subject_id"], e, "reverse") for e in self._in.get(n, [])]
                for end, e, direction in sorted(steps, key=lambda x: (x[1]["assertion_id"], x[2])):
                    if end in seen or end not in self.nodes:
                        continue
                    seen.add(end)
                    came[end] = (n, e, direction)
                    nxt.append(end)
            if target in came:
                hops, at = [], target
                while at != source:
                    prev, e, direction = came[at]
                    hops.append({"from": prev, "from_label": self.label(prev), "to": at, "to_label": self.label(at), "direction": direction,
                                 "statement": self.edge_dict(e)})
                    at = prev
                return hops[::-1]
            frontier = sorted(nxt)
            if not frontier:
                break
        return None

    def as_dict(self, only: set[str] | None = None) -> dict:
        ids = set(self.nodes) if only is None else only & set(self.nodes)
        return {"tenant": self.tenant_id, "valid_at": self.valid_at, "known_at": self.known_at,
                "nodes": [self.nodes[i].as_dict() for i in sorted(ids)],
                "edges": [self.edge_dict(e) for e in self.edges if e["subject_id"] in ids and e["object_id"] in ids],
                "unresolved": self.unresolved if only is None else [u for u in self.unresolved if u["missing"] in only]}

    # ------------------------------------------------------------------ dependency evaluation
    def dependencies(self, node_id: str, function: str | None = None) -> list[dict]:
        """Declared dependencies grouped by (provider, condition); differing sources are reported as contested."""
        slots: dict[tuple[str, str], list[dict]] = {}
        for e in self.out_edges(node_id, "dependsOn"):
            condition = e["value"].get("condition") or ""
            if function is not None and condition not in ("", function):
                continue
            slots.setdefault((e["object_id"], condition), []).append(e)
        out = []
        for (provider, condition), claims in sorted(slots.items()):
            strengths = sorted({c["value"].get("strength", "unknown") for c in claims}, key=lambda s: -STRENGTH_ORDER.get(s, 2))
            primary = max(claims, key=lambda c: STRENGTH_ORDER.get(c["value"].get("strength", "unknown"), 2))
            out.append({"provider": provider, "condition": condition, "strength": strengths[0], "contested": len(strengths) > 1,
                        "claimed_strengths": {c["source"]: c["value"].get("strength") for c in claims},
                        "fallback": primary["value"].get("fallback_id"), "capacity_condition": primary["value"].get("capacity_condition"),
                        "assertions": [c["assertion_id"] for c in claims]})
        return out

    def evaluate(self, node_id: str, function: str | None = None, unavailable: frozenset[str] | set[str] = frozenset(),
                 _stack: tuple[str, ...] = ()) -> dict:
        """State of `node_id` for `function` given a set of unavailable entities (a what-if; nothing is written)."""
        result: dict[str, Any] = {"entity": node_id, "label": self.label(node_id), "function": function, "state": "Operational",
                  "reasons": [], "evidence": [], "contested": []}

        def worsen(state: str, reason: str, evidence: list[str] | None = None):
            if SEVERITY[state] > SEVERITY[result["state"]]:
                result["state"] = state
            result["reasons"].append(reason)
            result["evidence"] += evidence or []

        if node_id in unavailable:
            worsen("Unavailable", f"{self.label(node_id)} is unavailable in this what-if")
            return result
        node = self.nodes.get(node_id)
        if node is None or not node.present:
            worsen("ImpactUnknown", f"{self.label(node_id)} has no recorded state at this time")
            return result
        if node_id in _stack:
            # A cycle is kept, not cut: this member is already being evaluated further up, where everything it depends on
            # outside the loop is counted. Here it adds nothing, so the entity asked about gets the worst state reachable
            # from any member of its cycle (the least fixed point), and a healthy cycle stays operational.
            result["reasons"].append(f"dependency cycle through {self.label(node_id)}: its members are evaluated together")
            result["cycle"] = True
            return result
        stack = _stack + (node_id,)
        # recorded readiness: only the two forms the Kubernetes connector records are read. Provider status strings
        # ("available", "RUNNING", ...) differ per service and are not interpreted here.
        attrs = node.attrs
        if "ready" in attrs or node.cls == "Pod":
            if attrs.get("ready") is False:
                worsen("Unavailable", f"{self.label(node_id)} is recorded as not ready")
                return result
            if attrs.get("ready") is not True:
                worsen("ImpactUnknown", f"{self.label(node_id)} has no recorded readiness")
                return result
        if isinstance(attrs.get("ready_replicas"), int) and isinstance(attrs.get("spec_replicas"), int) and attrs["spec_replicas"] > 0:
            if attrs["ready_replicas"] == 0:
                worsen("Unavailable", f"{self.label(node_id)} has 0 of {attrs['spec_replicas']} replicas ready")
                return result
            if attrs["ready_replicas"] < attrs["spec_replicas"]:
                result["reasons"].append(f"{self.label(node_id)} has {attrs['ready_replicas']} of {attrs['spec_replicas']} replicas ready "
                                         "(whether that capacity is enough is not evaluated by the graph; it needs the twin)")
        if node.cls in ("DependencyGroup", "RedundancyGroup"):
            members = sorted({e["object_id"] for e in self.out_edges(node_id, "member")})
            states = {m: self.evaluate(m, function, unavailable, stack) for m in members}
            ok = [m for m, s in states.items() if s["state"] == "Operational"]
            unknown = [m for m, s in states.items() if s["state"] == "ImpactUnknown"]
            mode = str(node.attrs.get("mode", "ALL")).upper()
            need = {"ANY": 1, "ALL": len(members), "K_OF_N": int(node.attrs.get("k_required") or len(members))}.get(mode, len(members))
            summary = f"group {node.label}: {len(ok)} of {len(members)} members operational, mode {mode} needs {need}"
            if not members:
                worsen("ImpactUnknown", f"group {node.label} has no members at this time")
            elif len(ok) >= need:
                result["reasons"].append(summary)
            elif len(ok) + len(unknown) >= need:
                worsen("ImpactUnknown", summary + " (some member states unknown)")
            else:
                worsen("Unavailable", summary)
            return result
        for dep in self.dependencies(node_id, function):
            sub = self.evaluate(dep["provider"], function, unavailable, stack)
            name, strength = self.label(dep["provider"]), dep["strength"]
            if dep["contested"]:
                result["contested"].append({"provider": dep["provider"], "claimed_strengths": dep["claimed_strengths"]})
            note = f" (contested: {dep['claimed_strengths']}; most severe claim used)" if dep["contested"] else ""
            if sub["state"] == "Operational":
                result["reasons"] += [r for r in sub["reasons"] if r.startswith("dependency cycle through") and r not in result["reasons"]]
                continue
            why = "; ".join(sub["reasons"][:2])
            if strength == "hard":
                worsen(sub["state"], f"hard dependency on {name} is {sub['state']}{note}: {why}", dep["assertions"])
            elif strength == "soft":
                if sub["state"] != "Unavailable":
                    worsen("Degraded", f"soft dependency on {name} is {sub['state']}{note}: {why}", dep["assertions"])
                elif dep["fallback"]:
                    fb = self.evaluate(dep["fallback"], function, unavailable, stack)
                    if fb["state"] == "Operational":
                        worsen("Degraded", f"soft dependency on {name} is unavailable; falls back to {self.label(dep['fallback'])}. "
                                           f"Capacity condition NOT verified by the graph (needs the twin): {dep['capacity_condition'] or 'none stated'}",
                               dep["assertions"])
                    else:
                        worsen("Unavailable", f"soft dependency on {name} is unavailable and its fallback {self.label(dep['fallback'])} is {fb['state']}",
                               dep["assertions"])
                else:
                    worsen("Degraded", f"soft dependency on {name} is unavailable; no fallback declared{note}", dep["assertions"])
            elif strength == "optional":
                result["reasons"].append(f"optional dependency on {name} is {sub['state']} (no effect)")
            else:
                worsen("ImpactUnknown", f"dependency on {name} has unknown strength and {name} is {sub['state']}", dep["assertions"])
        return result

    def impact(self, unavailable: set[str]) -> list[dict]:
        """Business capabilities and the state of each supporting service function under the what-if."""
        out = []
        for cap in self.find(cls="BusinessCapability"):
            supporters = []
            for e in self.in_edges(cap.id, "supports"):
                ev = self.evaluate(e["subject_id"], e["value"].get("condition"), frozenset(unavailable))
                supporters.append({**ev, "supports_assertion": e["assertion_id"]})
            worst = max((s["state"] for s in supporters), key=lambda s: SEVERITY[s], default="ImpactUnknown")
            out.append({"capability": cap.id, "label": cap.label, "state": worst, "supporters": supporters})
        return out
