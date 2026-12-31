"""Sparse snapshots of the dependency graph for analytics at sizes the dict-based GraphView is not meant for
(enterprise brief W05).

A Snapshot is an immutable, rebuildable projection: integer node ids, typed directed edges in arrays, one layer and
one weight per edge. It is built from a GraphView (one tenant, one valid time, one knowledge time) or by the
deterministic generator below. Nothing here is a source of truth and nothing here builds a dense matrix.

Edge meaning. An edge points from the subject to the object of the assertion: "booking dependsOn ledger-db" is
booking -> ledger-db. `direction="out"` follows edges forwards (what a thing relies on), `"in"` backwards (what
relies on it). `weight` is the strength of the relationship in (0, 1] where the source states one, else 1.0; it is
not a cost and is never used as a distance. Paths are counted in hops.

Every query takes a Budget and says whether its answer is `exact` or was `truncated` by the budget.
"""

from __future__ import annotations

import hashlib
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from functools import cached_property
from typing import Any

import numpy as np
from scipy import sparse
from scipy.sparse import csgraph

ALGORITHM_VERSION = "sparse-1"
LAYERS = ("resource", "service", "iam", "connectivity", "observability", "financial", "organizational", "failure-domain", "governance")
# Which layer a relationship belongs to. A predicate that is not listed goes to "resource": containment is the default.
PREDICATE_LAYER = {
    "dependsOn": "service", "candidateDependsOn": "service", "realizedBy": "service", "supports": "service", "targetsService": "service",
    "routesTo": "connectivity", "publishesTo": "connectivity", "consumesFrom": "connectivity", "replicatesTo": "connectivity", "connectsTo": "connectivity",
    "locatedIn": "failure-domain", "inZone": "failure-domain",
    "ownedBy": "organizational", "managedBy": "organizational", "member": "organizational",
    "attributedTo": "financial", "drawsFrom": "financial", "chargedTo": "financial",
    "governedBy": "governance", "assesses": "governance", "mapsToRequirement": "governance", "supportedByEvidence": "governance",
    "canAccess": "iam", "assumes": "iam", "grants": "iam",
    "monitoredBy": "observability", "emitsTo": "observability",
}
EXACT_CENTRALITY_MAX_NODES = 2_000
SAMPLED_CENTRALITY_MAX_NODES = 50_000


class Unsupported(ValueError):
    """The query is not offered at this size. Nothing was approximated silently."""


@dataclass(frozen=True)
class Budget:
    max_nodes: int = 50_000
    max_seconds: float = 2.0

    def __post_init__(self):
        if self.max_nodes < 1 or self.max_seconds <= 0:
            raise ValueError("a budget allows at least one node and some time")


@dataclass(frozen=True)
class Snapshot:
    tenant_id: str
    src: np.ndarray                      # int32, one entry per edge
    dst: np.ndarray
    predicate: np.ndarray                # int16 index into predicates
    layer: np.ndarray                    # int8 index into LAYERS
    weight: np.ndarray                   # float32 in (0, 1]
    cls: np.ndarray                      # int16 index into classes, one entry per node
    classes: tuple[str, ...]
    predicates: tuple[str, ...]
    ids: tuple[str, ...] | None = None   # stable external ids; None for generated graphs, whose ids are their indices
    described: str = ""
    _csr: dict = field(default_factory=dict, compare=False, repr=False)

    def __post_init__(self):
        m = len(self.src)
        if not (len(self.dst) == len(self.predicate) == len(self.layer) == len(self.weight) == m):
            raise ValueError("edge arrays differ in length")
        if m and (min(int(self.src.min()), int(self.dst.min())) < 0 or max(int(self.src.max()), int(self.dst.max())) >= self.n):
            raise ValueError("an edge names a node that does not exist")

    @property
    def n(self) -> int:
        return len(self.cls)

    @property
    def m(self) -> int:
        return len(self.src)

    @cached_property
    def key(self) -> str:
        """Content digest: the same graph has the same key whatever process built it."""
        h = hashlib.sha256(ALGORITHM_VERSION.encode())
        for part in (self.tenant_id, "\x1f".join(self.classes), "\x1f".join(self.predicates), "\x1f".join(self.ids or ())):
            h.update(part.encode() + b"\x1e")
        for array in (self.cls, self.src, self.dst, self.predicate, self.layer, self.weight):
            h.update(np.ascontiguousarray(array).tobytes() + b"\x1e")
        return h.hexdigest()[:32]

    def index(self, node_id: str | int) -> int:
        if self.ids is None:
            i = int(node_id)
        else:
            try:
                i = self._positions[str(node_id)]
            except KeyError:
                raise KeyError(f"unknown node {node_id!r}") from None
        if not 0 <= i < self.n:
            raise KeyError(f"unknown node {node_id!r}")
        return i

    @cached_property
    def _positions(self) -> dict[str, int]:
        return {x: i for i, x in enumerate(self.ids or ())}

    def name(self, i: int) -> str | int:
        return self.ids[i] if self.ids is not None else int(i)

    def _layer_codes(self, layers) -> tuple[int, ...] | None:
        if layers is None:
            return None
        unknown = sorted(set(layers) - set(LAYERS))
        if unknown:
            raise ValueError(f"unknown layers {unknown}; known: {list(LAYERS)}")
        return tuple(sorted(LAYERS.index(x) for x in set(layers)))

    def adjacency(self, direction: str = "out", layers=None) -> sparse.csr_array:
        """Compressed adjacency for a direction and a set of layers, built once per combination and kept."""
        if direction not in ("out", "in", "both"):
            raise ValueError('direction is "out", "in" or "both"')
        codes = self._layer_codes(layers)
        cache_key = (direction, codes)
        if cache_key not in self._csr:
            keep = np.ones(self.m, dtype=bool) if codes is None else np.isin(self.layer, codes)
            s, d = self.src[keep], self.dst[keep]
            if direction == "in":
                s, d = d, s
            elif direction == "both":
                s, d = np.concatenate([s, d]), np.concatenate([d, s])
            matrix = sparse.csr_array((np.ones(len(s), dtype=np.int8), (s, d)), shape=(self.n, self.n))
            matrix.sum_duplicates()
            self._csr[cache_key] = matrix
        return self._csr[cache_key]

    def summary(self) -> dict:
        out_degree, in_degree = np.bincount(self.src, minlength=self.n), np.bincount(self.dst, minlength=self.n)
        return {"tenant": self.tenant_id, "key": self.key, "node_count": self.n, "edge_count": self.m, "mean_out_degree": round(self.m / self.n, 3) if self.n else 0.0,
                "max_out_degree": int(np.max(out_degree)) if self.n else 0, "max_in_degree": int(np.max(in_degree)) if self.n else 0,
                "edges_by_layer": {LAYERS[i]: int(c) for i, c in enumerate(np.bincount(self.layer, minlength=len(LAYERS))) if c},
                "nodes_by_class": {self.classes[i]: int(c) for i, c in enumerate(np.bincount(self.cls, minlength=len(self.classes))) if c},
                "algorithm_version": ALGORITHM_VERSION}


# ---------------------------------------------------------------------------------------------- builders
def from_view(view) -> Snapshot:
    """One tenant's graph at the view's valid and knowledge time. Nodes and edges are sorted, so the key does not
    depend on the order the store returned them in. Edges whose end is unknown to the tenant are left out, as in the view."""
    ids = tuple(sorted(view.nodes))
    position = {x: i for i, x in enumerate(ids)}
    classes = tuple(sorted({view.nodes[x].cls for x in ids}))
    class_code = {c: i for i, c in enumerate(classes)}
    rows = sorted((e["subject_id"], e["predicate"], e["object_id"], float(e["confidence"] if e.get("confidence") is not None else 1.0))
                  for e in view.edges if e["subject_id"] in position and e["object_id"] in position)
    predicates = tuple(sorted({r[1] for r in rows}))
    predicate_code = {p: i for i, p in enumerate(predicates)}
    return Snapshot(
        tenant_id=view.tenant_id, ids=ids, classes=classes, predicates=predicates,
        cls=np.array([class_code[view.nodes[x].cls] for x in ids], dtype=np.int16),
        src=np.array([position[r[0]] for r in rows], dtype=np.int32), dst=np.array([position[r[2]] for r in rows], dtype=np.int32),
        predicate=np.array([predicate_code[r[1]] for r in rows], dtype=np.int16),
        layer=np.array([LAYERS.index(PREDICATE_LAYER.get(r[1], "resource")) for r in rows], dtype=np.int8),
        weight=np.array([min(1.0, max(1e-6, r[3])) for r in rows], dtype=np.float32),
        described=f"view of {view.tenant_id} valid at {view.valid_at}, known at {view.known_at}")


def from_edges(n: int, edges, *, classes: list[str] | None = None, predicate: str = "dependsOn", tenant_id: str = "synthetic",
               ids: list[str] | None = None) -> Snapshot:
    """A snapshot from an explicit edge list: (source, target), (source, target, predicate) or (source, target, predicate, weight).
    `classes` gives one class name per node (default: all "Node")."""
    rows = [(int(e[0]), int(e[1]), str(e[2]) if len(e) > 2 else predicate, float(e[3]) if len(e) > 3 else 1.0) for e in edges]
    names = classes if classes is not None else ["Node"] * n
    if len(names) != n or (ids is not None and len(ids) != n):
        raise ValueError("one class and one id per node")
    class_names, predicates = tuple(sorted(set(names))), tuple(sorted({r[2] for r in rows}))
    return Snapshot(tenant_id=tenant_id, ids=tuple(ids) if ids is not None else None, classes=class_names, predicates=predicates,
                    cls=np.array([class_names.index(c) for c in names], dtype=np.int16),
                    src=np.array([r[0] for r in rows], dtype=np.int32), dst=np.array([r[1] for r in rows], dtype=np.int32),
                    predicate=np.array([predicates.index(r[2]) for r in rows], dtype=np.int16),
                    layer=np.array([LAYERS.index(PREDICATE_LAYER.get(r[2], "resource")) for r in rows], dtype=np.int8),
                    weight=np.array([r[3] for r in rows], dtype=np.float32), described=f"explicit edge list, n={n}")


def edit(snapshot: Snapshot, *, add_edges=(), remove_edges=(), add_nodes=()) -> Snapshot:
    """A changed copy: `remove_edges` are (source, target, predicate) triples, `add_edges` the same with an optional
    weight, `add_nodes` class names for nodes appended after the existing ones. Node indices never shift, so a node
    keeps its identity across edited copies. A node with no edges left is still a node."""
    gone = {(int(s), int(d), str(p)) for s, d, p in remove_edges}
    predicates = list(snapshot.predicates)
    classes = list(snapshot.classes)
    for c in add_nodes:
        if c not in classes:
            classes.append(c)
    keep = np.array([(int(s), int(d), predicates[int(p)]) not in gone for s, d, p in zip(snapshot.src, snapshot.dst, snapshot.predicate, strict=True)], dtype=bool) \
        if gone else np.ones(snapshot.m, dtype=bool)
    rows = []
    for e in add_edges:
        name = str(e[2])
        if name not in predicates:
            predicates.append(name)
        rows.append((int(e[0]), int(e[1]), predicates.index(name), float(e[3]) if len(e) > 3 else 1.0))
    return Snapshot(
        tenant_id=snapshot.tenant_id, classes=tuple(classes), predicates=tuple(predicates),
        ids=None if snapshot.ids is None else (*snapshot.ids, *(f"added-{snapshot.n + i}" for i in range(len(add_nodes)))),
        cls=np.concatenate([snapshot.cls, np.array([classes.index(c) for c in add_nodes], dtype=np.int16)]),
        src=np.concatenate([snapshot.src[keep], np.array([r[0] for r in rows], dtype=np.int32)]),
        dst=np.concatenate([snapshot.dst[keep], np.array([r[1] for r in rows], dtype=np.int32)]),
        predicate=np.concatenate([snapshot.predicate[keep], np.array([r[2] for r in rows], dtype=np.int16)]),
        layer=np.concatenate([snapshot.layer[keep], np.array([LAYERS.index(PREDICATE_LAYER.get(predicates[r[2]], "resource")) for r in rows], dtype=np.int8)]),
        weight=np.concatenate([snapshot.weight[keep], np.array([r[3] for r in rows], dtype=np.float32)]),
        described=snapshot.described + "; edited")


SYNTHETIC_CLASSES = ("Service", "Workload", "Pod", "Node", "Database", "Role", "Team", "Zone", "Account")
SYNTHETIC_PREDICATES = ("dependsOn", "realizedBy", "partOf", "hostedOn", "locatedIn", "ownedBy", "canAccess", "assumes", "attributedTo", "routesTo")
_SHARE = {"Service": 0.10, "Workload": 0.15, "Pod": 0.45, "Node": 0.10, "Database": 0.05, "Role": 0.08}


def synthetic(n: int, seed: int = 0, tenant_id: str = "synthetic", cycles: int = 0) -> Snapshot:
    """A generated estate of `n` nodes with the shape of a service platform: services that depend on earlier services
    (a few of them hubs) and on databases, workloads that realize services, pods on nodes in zones, teams, roles and
    accounts. Fully determined by (n, seed, cycles). It is synthetic: timings on it say nothing about a real estate's shape."""
    if n < 100:
        raise ValueError("the generator needs at least 100 nodes")
    rng = np.random.default_rng(seed)
    count = {c: max(2, int(n * share)) for c, share in _SHARE.items()}
    count["Zone"], count["Account"] = max(3, min(60, n // 5000)), max(2, n // 2000)
    count["Team"] = n - sum(count.values())
    if count["Team"] < 2:
        raise ValueError("too few nodes for the generator's proportions")
    start, cls = {}, np.empty(n, dtype=np.int16)
    at = 0
    for i, c in enumerate(SYNTHETIC_CLASSES):
        start[c] = at
        cls[at:at + count[c]] = i
        at += count[c]

    def pick(c, size, skew=1.0):
        """Indices into class c; skew > 1 concentrates the choice on the first members (hubs)."""
        return start[c] + np.minimum((rng.random(size) ** skew * count[c]).astype(np.int64), count[c] - 1)

    def members(c):
        return np.arange(start[c], start[c] + count[c])

    parts = []

    def add(s, d, predicate, low=1.0):
        keep = s != d
        s, d = s[keep], d[keep]
        weight = np.ones(len(s), dtype=np.float32) if low >= 1.0 else rng.uniform(low, 1.0, len(s)).astype(np.float32)
        parts.append((s.astype(np.int32), d.astype(np.int32), np.full(len(s), SYNTHETIC_PREDICATES.index(predicate), dtype=np.int16), weight))

    services = members("Service")
    fan = np.clip(rng.poisson(2.0, count["Service"]), 0, 8)
    fan[0] = 0
    callers = np.repeat(services, fan)
    # a service depends only on services generated before it: acyclic unless cycles are asked for; squaring favours early ones
    callee = start["Service"] + ((rng.random(len(callers)) ** 2) * (callers - start["Service"])).astype(np.int64)
    add(callers, callee, "dependsOn", low=0.3)
    add(callers, callee, "routesTo")
    with_db = services[rng.random(count["Service"]) < 0.6]
    add(with_db, pick("Database", len(with_db), skew=1.5), "dependsOn", low=0.5)
    if cycles:
        back = rng.choice(len(callers), size=min(cycles, len(callers)), replace=False) if len(callers) else np.array([], dtype=np.int64)
        add(callee[back], callers[back], "dependsOn", low=0.3)
    workloads = members("Workload")
    add(pick("Service", count["Workload"]), workloads, "realizedBy")
    pods = members("Pod")
    add(pods, pick("Workload", count["Pod"]), "partOf")
    add(pods, pick("Node", count["Pod"]), "hostedOn")
    for c in ("Node", "Database"):
        add(members(c), pick("Zone", count[c]), "locatedIn")
    add(services, pick("Team", count["Service"], skew=1.3), "ownedBy")
    roles = members("Role")
    add(workloads, pick("Role", count["Workload"]), "assumes")
    add(np.repeat(roles, 2), pick("Database", 2 * count["Role"]), "canAccess")
    for c in ("Service", "Database", "Node"):
        add(members(c), pick("Account", count[c]), "attributedTo")
    src, dst = np.concatenate([p[0] for p in parts]), np.concatenate([p[1] for p in parts])
    predicate, weight = np.concatenate([p[2] for p in parts]), np.concatenate([p[3] for p in parts])
    order = np.lexsort((predicate, dst, src))
    src, dst, predicate, weight = src[order], dst[order], predicate[order], weight[order]
    first = np.ones(len(src), dtype=bool)
    first[1:] = (src[1:] != src[:-1]) | (dst[1:] != dst[:-1]) | (predicate[1:] != predicate[:-1])
    layer_of = np.array([LAYERS.index(PREDICATE_LAYER.get(p, "resource")) for p in SYNTHETIC_PREDICATES], dtype=np.int8)
    return Snapshot(tenant_id=tenant_id, classes=SYNTHETIC_CLASSES, predicates=SYNTHETIC_PREDICATES, cls=cls, src=src[first], dst=dst[first],
                    predicate=predicate[first], layer=layer_of[predicate[first]], weight=weight[first],
                    described=f"generated, n={n}, seed={seed}, cycles={cycles}")


# ---------------------------------------------------------------------------------------------- bounded queries
def _neighbors(matrix: sparse.csr_array, frontier: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(neighbor, the frontier node it was reached from) for every edge leaving the frontier."""
    starts, ends = matrix.indptr[frontier], matrix.indptr[frontier + 1]
    counts = ends - starts
    total = int(counts.sum())
    if total == 0:
        return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.int64)
    offsets = np.repeat(starts - (np.cumsum(counts) - counts), counts) + np.arange(total)
    return matrix.indices[offsets].astype(np.int64), np.repeat(frontier, counts)


def _result(snapshot: Snapshot, query: str, started: float, truncated: bool, **fields) -> dict:
    return {"query": query, "snapshot": snapshot.key, "tenant": snapshot.tenant_id, "algorithm_version": ALGORITHM_VERSION,
            "exact": not truncated, "truncated": truncated, "seconds": round(time.perf_counter() - started, 6), **fields}


def reach(snapshot: Snapshot, node, *, direction: str = "out", depth: int | None = None, layers=None, budget: Budget = Budget()) -> dict:
    """Everything reachable from `node` within `depth` hops (None: any number). With direction "out" this is what the
    node relies on; with "in", what relies on it. A truncated answer is a lower bound, never the whole set."""
    started = time.perf_counter()
    origin = snapshot.index(node)
    if depth is not None and depth < 0:
        raise ValueError("depth is not negative")
    matrix = snapshot.adjacency(direction, layers)
    seen = np.zeros(snapshot.n, dtype=bool)
    seen[origin] = True
    frontier, found, hops, truncated = np.array([origin], dtype=np.int64), [], 0, False
    levels: list[int] = []
    while len(frontier) and (depth is None or hops < depth):
        if time.perf_counter() - started > budget.max_seconds:
            truncated = True
            break
        neighbor, _ = _neighbors(matrix, frontier)
        fresh = np.unique(neighbor[~seen[neighbor]])
        room = budget.max_nodes - sum(levels)
        if len(fresh) > room:
            fresh, truncated = fresh[:room], True
        seen[fresh] = True
        hops += 1
        if len(fresh):
            found.append(fresh)
            levels.append(len(fresh))
        frontier = fresh
        if truncated:
            break
    nodes = np.concatenate(found) if found else np.empty(0, dtype=np.int64)
    return _result(snapshot, "reach", started, truncated, origin=snapshot.name(origin), direction=direction, depth=depth,
                   layers=sorted(layers) if layers is not None else None, count=int(len(nodes)), per_hop=levels,
                   nodes=[snapshot.name(i) for i in nodes.tolist()])


def shortest_path(snapshot: Snapshot, source, target, *, direction: str = "out", layers=None, budget: Budget = Budget()) -> dict:
    """A path with the fewest hops from `source` to `target`, or none. `found: False` with `exact: True` means there is
    no path; with `truncated: True` it means the budget ran out before one was found, which proves nothing."""
    started = time.perf_counter()
    a, b = snapshot.index(source), snapshot.index(target)
    forward = snapshot.adjacency(direction, layers)
    backward = snapshot.adjacency({"out": "in", "in": "out", "both": "both"}[direction], layers)
    if a == b:
        return _result(snapshot, "shortest_path", started, False, found=True, hops=0, path=[snapshot.name(a)], visited=1)
    parent = [np.full(snapshot.n, -1, dtype=np.int64), np.full(snapshot.n, -1, dtype=np.int64)]
    parent[0][a], parent[1][b] = a, b
    frontiers, visited, meet, truncated = [np.array([a], dtype=np.int64), np.array([b], dtype=np.int64)], 2, -1, False
    while len(frontiers[0]) and len(frontiers[1]):
        if visited >= budget.max_nodes or time.perf_counter() - started > budget.max_seconds:
            truncated = True
            break
        side = 0 if len(frontiers[0]) <= len(frontiers[1]) else 1
        neighbor, via = _neighbors(forward if side == 0 else backward, frontiers[side])
        fresh_mask = parent[side][neighbor] < 0
        neighbor, via = neighbor[fresh_mask], via[fresh_mask]
        fresh, first = np.unique(neighbor, return_index=True)
        parent[side][fresh] = via[first]
        visited += len(fresh)
        hit = fresh[parent[1 - side][fresh] >= 0]
        if len(hit):
            meet = int(hit[0])
            break
        frontiers[side] = fresh
    if meet < 0:
        return _result(snapshot, "shortest_path", started, truncated, found=False, hops=None, path=None, visited=int(visited))
    left, x = [meet], meet
    while x != a:
        x = int(parent[0][x])
        left.append(x)
    right, x = [], meet
    while x != b:
        x = int(parent[1][x])
        right.append(x)
    path = left[::-1] + right
    return _result(snapshot, "shortest_path", started, False, found=True, hops=len(path) - 1, path=[snapshot.name(i) for i in path], visited=int(visited))


def components(snapshot: Snapshot, *, layers=None) -> dict:
    """Weakly connected components (direction ignored) and dependency cycles (strongly connected groups of two or more)."""
    started = time.perf_counter()
    matrix = snapshot.adjacency("out", layers)
    weak_count, weak = csgraph.connected_components(matrix, directed=True, connection="weak")
    strong_count, strong = csgraph.connected_components(matrix, directed=True, connection="strong")
    sizes = np.bincount(weak, minlength=weak_count)
    strong_sizes = np.bincount(strong, minlength=strong_count)
    cyclic = np.flatnonzero(strong_sizes > 1)
    return _result(snapshot, "components", started, False, layers=sorted(layers) if layers is not None else None, components=int(weak_count),
                   largest=int(np.max(sizes)) if weak_count else 0, isolated=int((sizes == 1).sum()),
                   cycles=int(len(cyclic)), nodes_in_cycles=int(strong_sizes[cyclic].sum()),
                   largest_cycle=[snapshot.name(i) for i in np.flatnonzero(strong == cyclic[np.argmax(strong_sizes[cyclic])]).tolist()[:50]] if len(cyclic) else [])


def dependents_ranking(snapshot: Snapshot, *, layers=("service",), top: int = 20, budget: Budget = Budget()) -> dict:
    """Nodes ranked by how many others rely on them directly within the given layers: a concentration measure that is
    exact at any size. It is in-degree, not betweenness, and does not see indirect reliance."""
    started = time.perf_counter()
    matrix = snapshot.adjacency("in", layers)
    degree = np.diff(matrix.indptr)
    order = np.argsort(-degree, kind="stable")[:max(1, min(top, 1000))]
    return _result(snapshot, "dependents_ranking", started, False, layers=sorted(layers) if layers is not None else None,
                   ranking=[{"node": snapshot.name(int(i)), "class": snapshot.classes[int(snapshot.cls[i])], "direct_dependents": int(degree[i])}
                            for i in order if degree[i] > 0])


def _closure(matrix: sparse.csr_array, sources: np.ndarray, n: int, deadline: float) -> tuple[np.ndarray, bool]:
    """Every node reachable from any of `sources` (the sources included), and whether the time ran out first."""
    seen = np.zeros(n, dtype=bool)
    seen[sources] = True
    frontier = sources
    while len(frontier):
        if time.perf_counter() > deadline:
            return seen, True
        neighbor, _ = _neighbors(matrix, frontier)
        frontier = np.unique(neighbor[~seen[neighbor]])
        seen[frontier] = True
    return seen, False


def failure_domains(snapshot: Snapshot, *, top: int = 20, relies_on=("service", "connectivity"), budget: Budget = Budget()) -> dict:
    """For each recorded failure domain (a region, a zone, anything something is placed in): how many nodes are recorded
    as placed in it, directly or through a domain inside it, and how many nodes placed elsewhere or nowhere rely on
    one of those. It is reachability over recorded statements: it says what could be touched if everything placed in
    the domain stopped at once, not what would fail, and a node with no recorded placement is not known to be outside."""
    started = time.perf_counter()
    deadline = started + budget.max_seconds
    placed_in = snapshot.adjacency("in", ("failure-domain",))          # row d: the nodes placed directly in d
    relied_by = snapshot.adjacency("in", relies_on)                    # row x: the nodes that rely directly on x
    domains = np.flatnonzero(np.diff(placed_in.indptr) > 0)
    anywhere = np.zeros(snapshot.n, dtype=bool)
    if len(domains):
        direct, _ = _neighbors(placed_in, domains)
        anywhere[direct] = True
    anywhere[domains] = True
    rows: list[dict[str, Any]] = []
    truncated = False
    for d in domains.tolist():
        inside, late = _closure(placed_in, np.array([d], dtype=np.int64), snapshot.n, deadline)
        if late:
            truncated = True
            break
        members = np.flatnonzero(inside)
        touched, late = _closure(relied_by, members, snapshot.n, deadline)
        if late:
            truncated = True
            break
        outside = np.flatnonzero(touched & ~inside)
        sub = int(np.count_nonzero(np.isin(members, domains))) - 1
        rows.append({"domain": snapshot.name(d), "class": snapshot.classes[int(snapshot.cls[d])], "placed": int(len(members)) - 1 - sub, "domains_inside": sub,
                     "relying_from_outside": int(len(outside)), "relying_examples": [snapshot.name(int(i)) for i in outside[:10].tolist()]})
    rows.sort(key=lambda r: (-(int(r["placed"]) + int(r["relying_from_outside"])), str(r["domain"])))
    return _result(snapshot, "failure_domains", started, truncated, relies_on=sorted(relies_on), domains=len(domains), domains_evaluated=len(rows),
                   nodes_without_recorded_placement=int(snapshot.n - np.count_nonzero(anywhere)), ranking=rows[:max(1, min(top, 1000))],
                   meaning="Counts of recorded placements and of recorded reliance on them. Not a prediction of what fails when a domain is lost; "
                           "redundancy, failover and capacity are not modelled here.")


REPLICA_MEMBER_CLASSES = ("Pod", "VirtualHost")     # members whose `partOf` group is a set of interchangeable copies; other `partOf` is composition
PLACEMENTS = ("hostedOn", "locatedIn", "inZone")


def redundancy(snapshot: Snapshot, *, top: int = 20, member_classes=REPLICA_MEMBER_CLASSES, budget: Budget = Budget()) -> dict:
    """For each recorded set of interchangeable copies: how many copies are recorded, and on how many distinct hosts,
    regions or zones they are recorded as placed. Two kinds of set are counted: the `partOf` group of members of a
    replica-like class (the pods of a replica set, the hosts of a cluster), and a store with the stores it
    `replicatesTo` (the source counts as a copy). Other `partOf` is composition, not redundancy, and is left out.
    Listed first are sets with one copy, then sets whose copies all share one placement. It counts recorded
    statements: a copy that is not recorded is not counted, a copy with no recorded placement is not known to share
    one, and whether a copy can actually take over is not recorded at all."""
    started = time.perf_counter()
    deadline = started + budget.max_seconds
    code = {name: i for i, name in enumerate(snapshot.predicates)}
    src, dst, predicate = snapshot.src.astype(np.int64), snapshot.dst.astype(np.int64), snapshot.predicate
    replica_class = np.isin(snapshot.cls, [i for i, name in enumerate(snapshot.classes) if name in member_classes])
    part = (predicate == code.get("partOf", -1)) & replica_class[src]
    repl = predicate == code.get("replicatesTo", -1)
    # one row per (set, copy); a set is a group node and how it was found: 2 * node for partOf, 2 * node + 1 for replicatesTo
    keys = np.concatenate([2 * dst[part], 2 * src[repl] + 1, 2 * src[repl] + 1])
    copies = np.concatenate([src[part], dst[repl], src[repl]])                      # the replicating store counts as a copy of itself
    pairs = np.unique(np.stack([keys, copies], axis=1), axis=0) if len(keys) else np.empty((0, 2), dtype=np.int64)
    placing = np.isin(predicate, [code[name] for name in PLACEMENTS if name in code])
    places = np.unique(np.stack([src[placing], dst[placing]], axis=1), axis=0) if placing.any() else np.empty((0, 2), dtype=np.int64)
    rows: list[dict[str, Any]] = []
    truncated = time.perf_counter() > deadline
    if len(pairs) and not truncated:
        sets, which, size = np.unique(pairs[:, 0], return_inverse=True, return_counts=True)
        first, last = np.searchsorted(places[:, 0], pairs[:, 1], "left"), np.searchsorted(places[:, 0], pairs[:, 1], "right")
        unplaced = np.bincount(which, weights=(last == first), minlength=len(sets)).astype(np.int64)
        spans = last - first                                                         # for each (set, copy), its run of rows in `places`
        offsets = np.arange(int(spans.sum())) - np.repeat(np.cumsum(spans) - spans, spans)
        seen = np.unique(np.stack([np.repeat(which, spans), places[np.repeat(first, spans) + offsets, 1]], axis=1), axis=0)
        distinct = np.bincount(seen[:, 0], minlength=len(sets))
        one_place = np.full(len(sets), -1, dtype=np.int64)
        one_place[seen[:, 0]] = seen[:, 1]                                           # meaningful only where distinct == 1
        truncated = time.perf_counter() > deadline
        sharing = (size > 1) & (unplaced == 0) & (distinct == 1)
        concern = np.where(size == 1, 0, np.where(sharing, 1, 2))                    # single copy, then one shared placement, then the rest
        total, single, shared_count = len(sets), int(np.count_nonzero(size == 1)), int(np.count_nonzero(sharing))
        ranked = np.lexsort((sets, size, concern))[:0 if truncated else max(1, min(top, 1000))]
        for k in ranked.tolist():                                                   # only the rows returned are built
            group, by = int(sets[k]) // 2, "replicatesTo" if int(sets[k]) % 2 else "partOf"
            rows.append({"group": snapshot.name(group), "class": snapshot.classes[int(snapshot.cls[group])], "by": by, "copies": int(size[k]),
                         "distinct_placements": int(distinct[k]), "copies_without_recorded_placement": int(unplaced[k]),
                         "concern": ("single_copy", "all_copies_share_one_placement", None)[int(concern[k])],
                         "shared_placement": snapshot.name(int(one_place[k])) if sharing[k] else None})
    else:
        total = single = shared_count = 0
    return _result(snapshot, "redundancy", started, truncated, sets=total, single_copy=single, sharing_one_placement=shared_count,
                   counted={"partOf_members_of_class": sorted(member_classes), "replicatesTo": "a store and the stores it replicates to"},
                   placements=list(PLACEMENTS), ranking=rows,
                   meaning="Counts of recorded copies and of their recorded placements. A set with several copies in several places is not thereby "
                           "resilient: whether a copy can take over, and whether the capacity left would be enough, is not recorded here. "
                           "A placement is the nearest one recorded for the copy: two hosts in one zone count as two placements.")


def bottlenecks(snapshot: Snapshot, *, layers=("service",), top: int = 20, samples: int = 200, seed: int = 0) -> dict:
    """Betweenness centrality on the chosen layers. Exact up to EXACT_CENTRALITY_MAX_NODES nodes; estimated from
    `samples` source nodes up to SAMPLED_CENTRALITY_MAX_NODES and labelled as an estimate; refused above that."""
    import networkx as nx

    started = time.perf_counter()
    if snapshot.n > SAMPLED_CENTRALITY_MAX_NODES:
        raise Unsupported(f"betweenness is not offered above {SAMPLED_CENTRALITY_MAX_NODES} nodes; use dependents_ranking, which is exact at any size")
    graph = nx.from_scipy_sparse_array(snapshot.adjacency("out", layers), create_using=nx.DiGraph)
    exact = snapshot.n <= EXACT_CENTRALITY_MAX_NODES
    score = nx.betweenness_centrality(graph) if exact else nx.betweenness_centrality(graph, k=min(samples, snapshot.n), seed=seed)
    order = sorted(score, key=lambda i: (-score[i], i))[:max(1, min(top, 1000))]
    out = _result(snapshot, "bottlenecks", started, False, layers=sorted(layers) if layers is not None else None,
                  method="exact" if exact else f"estimated from {min(samples, snapshot.n)} sampled sources, seed {seed}",
                  ranking=[{"node": snapshot.name(i), "class": snapshot.classes[int(snapshot.cls[i])], "betweenness": round(float(score[i]), 8)} for i in order if score[i] > 0])
    out["exact"] = exact
    return out


# ---------------------------------------------------------------------------------------------- snapshots per tenant, and a result cache
class SnapshotStore:
    """Snapshots by tenant and key. A snapshot is returned only to the tenant it was built for."""

    def __init__(self, capacity: int = 8):
        self._items: OrderedDict[tuple[str, str], Snapshot] = OrderedDict()
        self.capacity = capacity

    def put(self, snapshot: Snapshot) -> str:
        self._items[(snapshot.tenant_id, snapshot.key)] = snapshot
        self._items.move_to_end((snapshot.tenant_id, snapshot.key))
        while len(self._items) > self.capacity:
            self._items.popitem(last=False)
        return snapshot.key

    def get(self, tenant_id: str, key: str) -> Snapshot:
        try:
            return self._items[(tenant_id, key)]
        except KeyError:
            raise KeyError("no such snapshot for this tenant") from None


class ResultCache:
    """Results keyed by tenant, snapshot, algorithm version, query and parameters. A truncated result is not kept:
    a later call with the same budget might get further."""

    def __init__(self, capacity: int = 256):
        self._items: OrderedDict[tuple, dict] = OrderedDict()
        self.capacity, self.hits, self.misses = capacity, 0, 0

    def run(self, snapshot: Snapshot, query, /, *args, **params) -> dict:
        key = (snapshot.tenant_id, snapshot.key, ALGORITHM_VERSION, query.__name__, repr(args), repr(sorted(params.items(), key=lambda kv: kv[0])))
        if key in self._items:
            self.hits += 1
            self._items.move_to_end(key)
            return self._items[key] | {"cached": True}
        self.misses += 1
        result = query(snapshot, *args, **params)
        if not result["truncated"]:
            self._items[key] = result
            while len(self._items) > self.capacity:
                self._items.popitem(last=False)
        return result | {"cached": False}
