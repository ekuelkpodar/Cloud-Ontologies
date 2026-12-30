"""Structural anomaly detection between snapshots of one tenant's graph (enterprise brief W06).

What it looks at is structure: which relationships appeared, vanished or concentrated, not CPU or error rates.
Every detector is a stated rule over two consecutive snapshots, with thresholds taken from the tenant's own earlier
snapshots where there are enough of them. Nothing here is learned.

What a finding is, and is not:

- a change in the recorded graph that the rules consider unusual, with the statements that show it;
- not a root cause, not proof of an incident, and not an authorization to change anything;
- the absence of a finding is not evidence that nothing is wrong.

Three things are taken into account before a change is reported: nodes of elastic classes (pods) come and go;
changes on nodes named by a declared deployment or maintenance are expected; and when a class was scanned
incompletely, a relationship that is no longer seen is a coverage gap, not a deletion.
"""

from __future__ import annotations

import hashlib
import statistics
from dataclasses import dataclass, field

import numpy as np
from scipy.sparse import csgraph

from . import spectral
from .sparse import LAYERS, Snapshot, Unsupported

ENGINE_VERSION = "structural-2"   # 2: a concentration that builds up over several steps is judged against the earlier steps
MAX_EDGES = 2_000_000
ROBUST_Z = 3.5
MIN_BASELINE_STEPS = 4             # fewer earlier steps than this: fixed floors are used and confidence is lowered
DEGREE_SHIFT_MIN, DEGREE_SHIFT_RATIO = 5, 2.0
CHURN_FLOOR, CHURN_MIN_CHANGES = 0.05, 20
DRIFT_FLOOR = 0.05
MASS_LOSS_SHARE, MASS_LOSS_MIN = 0.2, 10   # a class losing this share (and at least this many) of its relationships in one step
SPECTRAL_MAX_NODES = 5_000
REDUNDANT = {"partOf": "in", "realizedBy": "out", "replicatesTo": "out"}     # which side of the relationship is the redundant set
SENSITIVE_TARGETS = frozenset({"Database", "Secret", "Bucket", "Role"})
DETECTORS = ("unexpected_relationship_type", "new_dependency", "vanished_dependency", "dependency_cycle", "dependency_concentration", "fragmentation",
             "redundancy_loss", "privilege_relationship", "ownership_change", "layer_mismatch", "symmetry_break", "topology_churn", "spectral_drift",
             "coverage_gap")
_TEXT = {
    "unexpected_relationship_type": ("A kind of relationship between these two classes has not been seen for this tenant before.",
                                     ["a new product or integration going live", "a mapping change in a connector"],
                                     "Confirm who created the relationship and whether the source mapping changed."),
    "new_dependency": ("A dependency between two existing services appeared.", ["a planned feature", "a dependency that existed and was only now declared or traced"],
                       "Check the change record of the calling service and whether the callee's owners know."),
    "vanished_dependency": ("A dependency between two services that both still exist is no longer recorded.",
                            ["a planned decommissioning", "the source that recorded it did not report this time"],
                            "Check source coverage first; then whether traffic on that path really stopped."),
    "dependency_cycle": ("Services now depend on each other in a loop.", ["a deliberate callback pattern"],
                         "A loop can turn one failure into a standstill; confirm whether both directions are synchronous."),
    "dependency_concentration": ("Many more things rely directly on this node than before.", ["a planned consolidation", "a shared platform service being adopted"],
                                 "Check whether the node has the capacity and redundancy for what now relies on it."),
    "fragmentation": ("A part of the dependency graph that was connected is now separate.", ["a planned split", "a missing record"],
                      "Check whether the relationship that joined the parts was removed on purpose."),
    "redundancy_loss": ("Something that had several members now has one or none.", ["a planned scale-down", "members not reported by a partial scan"],
                        "Confirm the intended replica count and whether the remaining member can carry the load."),
    "privilege_relationship": ("An access relationship appeared.", ["a new workload's role binding", "a rotation that re-created an existing grant"],
                               "Confirm the grant against its change record; the reviewer should be someone other than the requester."),
    "ownership_change": ("The recorded owner changed.", ["a reorganization", "a correction of an earlier wrong owner"],
                         "Confirm with both teams; ownership decides who approves changes."),
    "layer_mismatch": ("Traffic is routed between two services with no declared dependency between them.", ["a dependency not yet declared", "a health check or scraper"],
                       "Declare the dependency or explain the route."),
    "symmetry_break": ("A node is no longer wired like the peers it used to be wired like.", ["a canary or staged rollout", "a peer group that was reshaped on purpose"],
                       "Compare the node's relationships with a former peer's."),
    "topology_churn": ("Much more of the graph changed in one step than is usual for this tenant.", ["a release train", "a re-scan after a gap"],
                       "Read the individual findings of this step; this one only says the step was unusual."),
    "spectral_drift": ("The overall shape of the graph changed more than usual.", ["a large planned migration"],
                       "Read the individual findings of this step; this one says nothing about what changed."),
    "coverage_gap": ("Relationships of a class that was scanned incompletely are no longer seen. They are not treated as deleted.", ["the scan was partial or denied"],
                     "Repeat the scan; until it completes, nothing is concluded about these relationships."),
}


@dataclass(frozen=True)
class Context:
    """What is known about a step besides the two snapshots."""
    expected_nodes: frozenset = frozenset()            # nodes named by a declared deployment, migration or maintenance
    incomplete_classes: frozenset = frozenset()        # classes whose scan was partial, throttled or denied in the later snapshot
    elastic_classes: frozenset = frozenset({"Pod"})    # nodes that come and go with load
    elastic_predicates: frozenset = frozenset({"partOf", "hostedOn", "selects"})   # the relationships scaling creates and removes


@dataclass
class _Shape:
    """What the detectors need from one snapshot, computed once."""
    snapshot: Snapshot
    edges: set = field(default_factory=set)            # (source, predicate, target) by node name
    cls: dict = field(default_factory=dict)            # node name -> class
    triples: set = field(default_factory=set)          # (source class, predicate, target class)

    def __post_init__(self):
        s = self.snapshot
        if s.m > MAX_EDGES:
            raise Unsupported(f"structural comparison is not offered above {MAX_EDGES} relationships")
        names = [s.name(i) for i in range(s.n)]
        classes = [s.classes[int(c)] for c in s.cls]
        self.cls = dict(zip(names, classes, strict=True))
        predicates = s.predicates
        for a, b, p in zip(s.src.tolist(), s.dst.tolist(), s.predicate.tolist(), strict=True):
            self.edges.add((names[a], predicates[p], names[b]))
            self.triples.add((classes[a], predicates[p], classes[b]))

    def layer(self, predicate: str) -> str:
        from .sparse import PREDICATE_LAYER
        return PREDICATE_LAYER.get(predicate, "resource")

    def cycles(self) -> list[frozenset]:
        s = self.snapshot
        count, labels = csgraph.connected_components(s.adjacency("out", ("service",)), directed=True, connection="strong")
        sizes = np.bincount(labels, minlength=count)
        return [frozenset(s.name(int(i)) for i in np.flatnonzero(labels == c)) for c in np.flatnonzero(sizes > 1)]

    def service_pieces(self) -> dict:
        """node -> piece label, for nodes that take part in the service layer."""
        s = self.snapshot
        matrix = s.adjacency("both", ("service",))
        _, labels = csgraph.connected_components(matrix, directed=False)
        involved = np.flatnonzero(np.diff(matrix.indptr) > 0)
        return {s.name(int(i)): int(labels[i]) for i in involved}


def _mad_threshold(values: list[float], floor: float) -> tuple[float, bool]:
    """Median + 3.5 robust deviations of the earlier steps, never below the floor; and whether a baseline was used."""
    if len(values) < MIN_BASELINE_STEPS:
        return floor, False
    median = statistics.median(values)
    mad = statistics.median(abs(v - median) for v in values)
    return max(floor, median + ROBUST_Z * 1.4826 * mad), True


def _finding(tenant: str, before: Snapshot, after: Snapshot, detector: str, subject, *, metric: str, baseline, current, severity: str, confidence: float,
             evidence: list, coverage: str | None = None, baseline_used: bool | None = None, detail: str | None = None) -> dict:
    """`baseline_used`: None for a fixed rule, True when the threshold came from the tenant's earlier steps, False when too few existed."""
    what, benign, investigate = _TEXT[detector]
    subject_key = "|".join(str(x) for x in subject) if isinstance(subject, (tuple, list)) else str(subject)
    magnitude = None
    if isinstance(baseline, (int, float)) and isinstance(current, (int, float)):
        magnitude = current - baseline
    return {
        "finding_id": hashlib.sha256(f"{tenant}\x1f{detector}\x1f{subject_key}".encode()).hexdigest()[:20],
        "group_id": hashlib.sha256(f"{tenant}\x1f{subject[0] if isinstance(subject, (tuple, list)) else subject}".encode()).hexdigest()[:12],
        "tenant": tenant, "detector": detector, "engine_version": ENGINE_VERSION, "subject": subject_key, "graph_before": before.key, "graph_after": after.key,
        "what": what if detail is None else f"{what} {detail}", "metric": metric, "baseline_value": baseline, "current_value": current, "magnitude": magnitude,
        "severity": severity, "confidence": round(max(0.05, min(0.95, confidence - 0.15 if baseline_used is False else confidence)), 2),
        "evidence": evidence[:20], "evidence_count": len(evidence),
        "coverage": coverage or "both snapshots treated as complete for the classes involved",
        "uncertainty": {None: "a fixed rule: no threshold was fitted to this tenant", True: "the threshold comes from this tenant's earlier steps",
                        False: f"fewer than {MIN_BASELINE_STEPS} earlier steps: a fixed floor was used"}[baseline_used]
                       + "; a change in the record is not necessarily a change in the system",
        "benign_alternatives": benign, "recommended_investigation": investigate,
        "is_root_cause": False, "authorizes_change": False,
    }


def compare(before: Snapshot, after: Snapshot, *, history: list[Snapshot] | tuple = (), context: Context = Context(), spectral_checks: bool = True) -> dict:
    """Findings for the step from `before` to `after`. `history` holds earlier snapshots in time order, ending with
    `before` or just before it; they give this tenant's usual churn and its known relationship types."""
    if before.tenant_id != after.tenant_id or any(h.tenant_id != after.tenant_id for h in history):
        raise ValueError("snapshots of different tenants are never compared")
    tenant = after.tenant_id
    old, new = _Shape(before), _Shape(after)
    past = [_Shape(h) for h in history if h.key != before.key]
    steps = [*past, old]
    elastic, expected, incomplete = context.elastic_classes, context.expected_nodes, context.incomplete_classes

    def scaling(edge, a: _Shape, b: _Shape) -> bool:      # a relationship that scaling creates or removes on an elastic node
        return edge[1] in context.elastic_predicates and (a.cls.get(edge[0], b.cls.get(edge[0])) in elastic or a.cls.get(edge[2], b.cls.get(edge[2])) in elastic)

    def ordinary(edge) -> bool:      # not part of scaling, and not declared
        return not scaling(edge, old, new) and edge[0] not in expected and edge[2] not in expected

    def unseen(edge) -> bool:        # an end belongs to a class that was not fully scanned this time
        return new.cls.get(edge[0], old.cls.get(edge[0])) in incomplete or new.cls.get(edge[2], old.cls.get(edge[2])) in incomplete

    added_all, removed_all = new.edges - old.edges, old.edges - new.edges
    added = sorted(e for e in added_all if ordinary(e))
    # A class that loses a large share of its relationships in one step is more likely unseen than deleted. It is not
    # known which, so the relationships are reported once, as a suspected gap, and not one by one as deletions.
    total_by_class: dict[str, int] = {}
    lost_by_class: dict[str, int] = {}
    for edge_set, tally in ((old.edges, total_by_class), (removed_all, lost_by_class)):
        for e in edge_set:
            if not scaling(e, old, new):
                for c in {str(old.cls[x]) for x in (e[0], e[2]) if x in old.cls} - elastic:
                    tally[c] = tally.get(c, 0) + 1
    suspected = frozenset(c for c, lost in lost_by_class.items() if c not in incomplete and lost >= MASS_LOSS_MIN and lost >= MASS_LOSS_SHARE * total_by_class[c]
                          and not any(n in expected for e in removed_all for n in (e[0], e[2]) if old.cls.get(n) == c))
    if suspected:
        # the class at the centre of the loss: the one that lost the largest share
        centre = max(suspected, key=lambda c: (lost_by_class[c] / total_by_class[c], c))
        suspected = frozenset({centre})
        incomplete = incomplete | suspected
    gap = sorted(e for e in removed_all if unseen(e))
    removed = sorted(e for e in removed_all if ordinary(e) and not unseen(e))
    findings: list[dict] = []
    make = lambda *a, **k: findings.append(_finding(tenant, before, after, *a, **k))  # noqa: E731

    def as_evidence(edges) -> list:
        return [{"from": a, "predicate": p, "to": b} for a, p, b in edges]

    if gap:
        declared_gap = sorted(context.incomplete_classes)
        make("coverage_gap", ("classes", *sorted(incomplete)), metric="relationships no longer seen on incompletely scanned classes", baseline=len(gap), current=0,
             severity="medium" if suspected else "low", confidence=0.5 if suspected else 0.9, evidence=as_evidence(gap),
             coverage=(f"incomplete scan declared for {declared_gap}; " if declared_gap else "")
             + (f"suspected for {sorted(suspected)}: {lost_by_class[next(iter(suspected))]} of {total_by_class[next(iter(suspected))]} relationships of that class "
                "disappeared in one step. This is either an undeclared partial scan or a large removal; the two cannot be told apart from the graph." if suspected else ""),
             detail="Suspected, not declared." if suspected else None)

    # --- relationship types never seen for this tenant
    known = set().union(*(s.triples for s in steps))
    known_classes = set().union(*(set(s.cls.values()) for s in steps))
    by_type: dict[tuple, list] = {}
    for e in added:
        triple = (new.cls[e[0]], e[1], new.cls[e[2]])
        if triple not in known:
            # a class the tenant never had before brings all its relationship types at once: one finding for the class
            fresh = next((c for c in (triple[0], triple[2]) if c not in known_classes), None)
            by_type.setdefault(("class", fresh) if fresh else triple, []).append(e)
    for key in [k for k in by_type if k[0] == "class"]:
        of_class = by_type.pop(key)
        make("unexpected_relationship_type", key, metric="relationships of a class never seen before for this tenant", baseline=0, current=len(of_class),
             severity="low", confidence=0.6, evidence=as_evidence(of_class), baseline_used=len(steps) > MIN_BASELINE_STEPS,
             detail=f"The class {key[1]} is new to this tenant, which usually means a new source or product was connected.")
    for triple, of_type in sorted(by_type.items()):
        make("unexpected_relationship_type", triple, metric="relationships of a class pair and type never seen before", baseline=0, current=len(of_type),
             severity="high" if old.layer(triple[1]) == "iam" else "medium", confidence=0.8, evidence=as_evidence(of_type),
             baseline_used=len(steps) > MIN_BASELINE_STEPS, detail=f"({triple[0]} {triple[1]} {triple[2]})")

    # --- dependencies appearing and vanishing between nodes that exist on both sides
    for e in added:
        if e[1] == "dependsOn" and e[0] in old.cls and e[2] in old.cls:
            make("new_dependency", e, metric="dependency present", baseline=0, current=1, severity="low", confidence=0.7, evidence=as_evidence([e]))
    for e in removed:
        if e[1] == "dependsOn" and e[0] in new.cls and e[2] in new.cls:
            make("vanished_dependency", e, metric="dependency present", baseline=1, current=0, severity="medium", confidence=0.6, evidence=as_evidence([e]))

    # --- loops
    earlier = old.cycles()
    for loop in new.cycles():
        if not any(loop <= known_loop for known_loop in earlier):
            inside = sorted(e for e in new.edges if e[1] == "dependsOn" and e[0] in loop and e[2] in loop)
            make("dependency_cycle", tuple(sorted(map(str, loop))[:6]), metric="services in a dependency loop", baseline=0, current=len(loop), severity="high", confidence=0.85,
                 evidence=as_evidence([e for e in inside if e in added_all] or inside))

    # --- concentration: direct dependents in the service layer
    def dependents(shape: _Shape) -> dict:
        count: dict = {}
        for a, p, b in shape.edges:
            if shape.layer(p) == "service" and shape.cls.get(a) not in elastic:
                count[b] = count.get(b, 0) + 1
        return count
    was, now = dependents(old), dependents(new)
    dependents_before = [dependents(shape) for shape in past]
    for node, current in sorted(now.items(), key=lambda kv: str(kv[0])):
        prior = was.get(node, 0)
        if node in old.cls and node not in expected and current - prior >= DEGREE_SHIFT_MIN and current >= DEGREE_SHIFT_RATIO * max(prior, 1):
            make("dependency_concentration", node, metric="direct dependents (service layer)", baseline=prior, current=current,
                 severity="high" if current >= 4 * max(prior, 1) else "medium", confidence=0.75,
                 evidence=as_evidence(sorted(e for e in added_all if e[2] == node and new.layer(e[1]) == "service")))
            continue
        # Growth too slow to cross the threshold in one step is judged against the fewest dependents the node had in
        # the earlier steps supplied. It is reported on a step in which the count grew, so a node that grew once and
        # then stood still is not reported again.
        if node in old.cls and node not in expected and current > prior and past:
            counts = [c.get(node, 0) for c, shape in zip(dependents_before, past, strict=True) if node in shape.cls]
            if counts and current - min(counts) >= DEGREE_SHIFT_MIN and current >= DEGREE_SHIFT_RATIO * max(min(counts), 1):
                make("dependency_concentration", node, metric=f"direct dependents (service layer), against the fewest in the {len(counts)} earlier steps", baseline=min(counts),
                     current=current, severity="high" if current >= 4 * max(min(counts), 1) else "medium", confidence=0.65,
                     evidence=as_evidence(sorted(e for e in added_all if e[2] == node and new.layer(e[1]) == "service")),
                     detail="Gradual: no single step crossed the threshold. The evidence lists this step's additions only; the earlier ones are in the earlier steps.")

    # --- fragmentation of the service layer
    pieces_before, pieces_after = old.service_pieces(), new.service_pieces()
    for e in removed:
        if new.layer(e[1]) == "service" and pieces_before.get(e[0]) is not None and pieces_before.get(e[0]) == pieces_before.get(e[2]) \
                and pieces_after.get(e[0], f"alone-{e[0]}") != pieces_after.get(e[2], f"alone-{e[2]}"):
            make("fragmentation", e, metric="connected in the service layer", baseline=1, current=0, severity="medium", confidence=0.7, evidence=as_evidence([e]))

    # --- redundancy
    def members(shape: _Shape) -> dict:
        groups: dict = {}
        for a, p, b in shape.edges:
            if p in REDUNDANT:
                key, member = ((b, p), a) if REDUNDANT[p] == "in" else ((a, p), b)
                groups.setdefault(key, set()).add(member)
        return groups
    had, has = members(old), members(new)
    for (node, predicate), group in sorted(had.items(), key=lambda kv: (str(kv[0][0]), kv[0][1])):
        left = has.get((node, predicate), set())
        if len(group) >= 2 and len(left) <= 1 and node in new.cls and node not in expected:
            lost = group - left
            if any(new.cls.get(m, old.cls.get(m)) in incomplete for m in lost) or old.cls.get(node) in incomplete:
                continue                                         # not seen is not gone
            make("redundancy_loss", (node, predicate), metric=f"members by {predicate}", baseline=len(group), current=len(left),
                 severity="high" if not left else "medium", confidence=0.7, evidence=as_evidence(sorted(e for e in removed_all if e[1] == predicate and node in (e[0], e[2]))))

    # --- access relationships
    for e in added_all:
        if new.layer(e[1]) == "iam" and e[0] not in expected and e[2] not in expected and e[0] in old.cls and e[2] in old.cls:
            make("privilege_relationship", e, metric="access relationship present", baseline=0, current=1,
                 severity="high" if new.cls[e[2]] in SENSITIVE_TARGETS else "medium", confidence=0.75, evidence=as_evidence([e]))

    # --- ownership
    def owners(shape: _Shape) -> dict:
        out: dict = {}
        for a, p, b in shape.edges:
            if p == "ownedBy":
                out.setdefault(a, set()).add(b)
        return out
    owned, owns = owners(old), owners(new)
    for node in sorted(set(owned) & set(owns), key=str):
        if owned[node] != owns[node] and node not in expected and new.cls.get(node) not in incomplete:
            make("ownership_change", node, metric="recorded owners", baseline=sorted(map(str, owned[node])), current=sorted(map(str, owns[node])), severity="medium", confidence=0.8,
                 evidence=as_evidence(sorted(e for e in (added_all | removed_all) if e[1] == "ownedBy" and e[0] == node)))

    # --- a route with no declared dependency
    declared = {(a, b) for a, p, b in new.edges if p in ("dependsOn", "candidateDependsOn")}
    for e in added:
        if e[1] == "routesTo" and (e[0], e[2]) not in declared:
            make("layer_mismatch", e, metric="declared dependency for a routed path", baseline=None, current=0, severity="medium", confidence=0.65, evidence=as_evidence([e]))

    # --- step-level measures against the tenant's own earlier steps
    def churn(a: _Shape, b: _Shape) -> float:
        key = (a.snapshot.key, b.snapshot.key)
        if key not in _CHURN:
            if len(_CHURN) > 512:
                _CHURN.clear()
            _CHURN[key] = len([e for e in a.edges ^ b.edges if not scaling(e, a, b)]) / max(1, len(a.edges))
        return _CHURN[key]
    usual = [churn(x, y) for x, y in zip(steps, steps[1:], strict=False)]
    limit, based = _mad_threshold(usual, CHURN_FLOOR)
    current_churn = (len(added) + len(removed) + len([e for e in (added_all | removed_all) if not scaling(e, old, new) and (e[0] in expected or e[2] in expected)])) / max(1, len(old.edges))
    if current_churn > limit and len(added) + len(removed) >= CHURN_MIN_CHANGES:
        make("topology_churn", "step", metric="share of non-elastic relationships changed in one step", baseline=round(limit, 4), current=round(current_churn, 4),
             severity="low", confidence=0.6, evidence=as_evidence((added + removed)[:20]), baseline_used=based)

    notes: list[str] = []
    if spectral_checks and max(before.n, after.n) <= SPECTRAL_MAX_NODES:
        try:
            trail = [h for h in history if h.key != before.key] + [before]
            earlier_drift = [_drift(x, y) for x, y in zip(trail, trail[1:], strict=False)]
            limit, based = _mad_threshold(earlier_drift, DRIFT_FLOOR)
            moved = {"distance": _drift(before, after)}
            if moved["distance"] > limit:
                make("spectral_drift", "step", metric="distance between the smallest service-layer Laplacian eigenvalues", baseline=round(limit, 6),
                     current=moved["distance"], severity="low", confidence=0.5, evidence=[], baseline_used=based)
            peers_before, peers_after = _peer_cells(before, elastic), _peer_cells(after, elastic)
            for node, (_, mates) in sorted(peers_before.items(), key=lambda kv: str(kv[0])):
                if node in expected or node not in peers_after:
                    continue
                still = [m for m in mates if m in peers_after and m not in expected]
                if len(still) >= 3 and len({peers_after[m][0] for m in still}) == 1 and peers_after[node][0] != peers_after[still[0]][0]:
                    make("symmetry_break", node, metric="shares a refinement cell with its former peers", baseline=len(mates), current=0, severity="low", confidence=0.5,
                         evidence=[{"former_peers": [str(m) for m in still[:5]]}])
        except Unsupported as exc:
            notes.append(f"spectral and symmetry checks skipped: {exc}")
    elif spectral_checks:
        notes.append(f"spectral and symmetry checks are run up to {SPECTRAL_MAX_NODES} nodes")

    order = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda f: (order[f["severity"]], -f["confidence"], f["detector"], f["subject"]))
    groups: dict[str, list[str]] = {}
    for f in findings:
        groups.setdefault(f["group_id"], []).append(f["finding_id"])
    return {"tenant": tenant, "engine_version": ENGINE_VERSION, "graph_before": before.key, "graph_after": after.key, "baseline_steps": len(usual),
            "baseline_sufficient": len(usual) >= MIN_BASELINE_STEPS, "findings": findings, "groups": [{"group_id": g, "findings": ids} for g, ids in sorted(groups.items())],
            "considered": {"relationships_added": len(added_all), "relationships_removed": len(removed_all), "after_elastic_and_expected": len(added) + len(removed),
                           "left_out_as_coverage_gap": len(gap), "expected_nodes": len(expected), "incomplete_classes": sorted(incomplete)},
            "notes": notes + ["No finding is a root cause or an authorization. No finding is not evidence that nothing is wrong."]}


_CHURN: dict[tuple[str, str], float] = {}
_DRIFT: dict[tuple[str, str], float] = {}


def _drift(a: Snapshot, b: Snapshot) -> float:
    key = (a.key, b.key)
    if key not in _DRIFT:
        if len(_DRIFT) > 512:
            _DRIFT.clear()
        _DRIFT[key] = spectral.drift(a, b, layers=("service",))["distance"]
    return _DRIFT[key]


def _peer_cells(snapshot: Snapshot, elastic: frozenset) -> dict:
    """node -> (cell id, the other members of its cell), on the graph without elastic nodes, for cells of four or more."""
    keep_class = np.array([c not in elastic for c in snapshot.classes], dtype=bool)
    keep = keep_class[snapshot.cls[snapshot.src]] & keep_class[snapshot.cls[snapshot.dst]]
    trimmed = Snapshot(tenant_id=snapshot.tenant_id, ids=snapshot.ids, classes=snapshot.classes, predicates=snapshot.predicates, cls=snapshot.cls,
                       src=snapshot.src[keep], dst=snapshot.dst[keep], predicate=snapshot.predicate[keep], layer=snapshot.layer[keep], weight=snapshot.weight[keep])
    cells: dict[int, list] = {}
    for i, c in enumerate(spectral.refinement(trimmed)["cell_of"] or []):
        if keep_class[snapshot.cls[i]]:
            cells.setdefault(c, []).append(snapshot.name(i))
    out = {}
    for c, nodes in cells.items():
        if len(nodes) >= 4:
            for node in nodes:
                out[node] = (c, [m for m in nodes if m != node])
    return out


assert set(_TEXT) == set(DETECTORS) and "service" in LAYERS
