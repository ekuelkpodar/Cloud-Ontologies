"""Spectral, symmetry and topological summaries of a sparse snapshot (enterprise brief W07).

Operators, stated once so that no result has to be guessed at:

- Spectral quantities use the SYMMETRIZED graph: an undirected edge joins two nodes when a statement links them in
  either direction. Direction is discarded on purpose, because the Laplacian of an undirected graph is symmetric and
  positive semi-definite and its spectrum has a plain meaning (zero eigenvalues count connected pieces; the second
  smallest measures how weakly the graph hangs together). Results name this in their `operator` field. Direction is
  kept where it matters: reach, paths and dependency cycles live in `aci.graph.sparse`.
- With `weighted=True` an undirected edge weighs the larger of the strengths stated for it, in (0, 1]. A weight is a
  strength of relationship: larger means more tightly coupled. It is never a cost, a distance or a capacity.
- L = D − A (combinatorial) or L = I − D^(−1/2) A D^(−1/2) (normalized; isolated nodes contribute a zero row).

These are descriptions of structure. A small spectral gap or a bridge says where the recorded graph is thin; it is
not a measurement of operational risk, and every function here says so in its `meaning`.
"""

from __future__ import annotations

import time
import warnings

import numpy as np
from scipy import sparse as sp
from scipy.cluster.vq import kmeans2
from scipy.sparse import csgraph
from scipy.sparse.linalg import LinearOperator, lobpcg, splu

from .sparse import ALGORITHM_VERSION, Snapshot, Unsupported

SPECTRAL_VERSION = "spectral-1"
DENSE_MAX_NODES = 600              # at or below this the full spectrum is computed exactly with a dense symmetric solver
FACTOR_MAX_NODES = 8_000           # per connected piece: up to here the block solver is preconditioned by a factorization
SPARSE_MAX_NODES = 50_000          # per connected piece: up to here it runs without one and its answer is kept only if it converged
TOPOLOGY_MAX_NODES = 250_000       # bridges and articulation points
REFINEMENT_MAX_NODES = 50_000      # colour refinement
ORBIT_MAX_NODES = 64               # exact automorphism orbits
ORBIT_MAX_AUTOMORPHISMS = 20_000
ZERO_TOLERANCE = 1e-8
BLOCK_EXTRA = 6                    # extra vectors in the block solver: repeats of an eigenvalue beyond the block would be undercounted
SHIFT = 1e-2


def _meta(snapshot: Snapshot, query: str, started: float, **fields) -> dict:
    return {"query": query, "snapshot": snapshot.key, "tenant": snapshot.tenant_id, "algorithm_version": f"{ALGORITHM_VERSION}/{SPECTRAL_VERSION}",
            "seconds": round(time.perf_counter() - started, 6), **fields}


def undirected(snapshot: Snapshot, *, layers=None, weighted: bool = False) -> sp.csr_array:
    """Symmetric adjacency without self-loops: 1 per joined pair, or the larger stated strength when weighted."""
    codes = snapshot._layer_codes(layers)
    keep = (np.ones(snapshot.m, dtype=bool) if codes is None else np.isin(snapshot.layer, codes)) & (snapshot.src != snapshot.dst)
    s, d = snapshot.src[keep].astype(np.int64), snapshot.dst[keep].astype(np.int64)
    low, high = np.minimum(s, d), np.maximum(s, d)
    values = snapshot.weight[keep].astype(np.float64) if weighted else np.ones(len(s))
    order = np.lexsort((-values, high, low))                      # per pair, the strongest statement first
    low, high, values = low[order], high[order], values[order]
    first = np.ones(len(low), dtype=bool)
    first[1:] = (low[1:] != low[:-1]) | (high[1:] != high[:-1])
    low, high, values = low[first], high[first], values[first]
    return sp.csr_array((np.concatenate([values, values]), (np.concatenate([low, high]), np.concatenate([high, low]))), shape=(snapshot.n, snapshot.n))


def laplacian(snapshot: Snapshot, *, layers=None, weighted: bool = False, normalized: bool = True) -> sp.csr_array:
    a = undirected(snapshot, layers=layers, weighted=weighted)
    degree = np.asarray(a.sum(axis=1)).ravel()
    if not normalized:
        return (sp.diags_array(degree) - a).tocsr()
    inverse_root = np.zeros_like(degree)
    inverse_root[degree > 0] = 1.0 / np.sqrt(degree[degree > 0])
    scale = sp.diags_array(inverse_root)
    return (sp.diags_array((degree > 0).astype(float)) - scale @ a @ scale).tocsr()


def _operator(layers, weighted: bool, normalized: bool) -> str:
    return (f"{'normalized' if normalized else 'combinatorial'} Laplacian of the symmetrized graph, "
            f"{'edges weighted by stated strength' if weighted else 'unweighted'}, layers: {sorted(layers) if layers is not None else 'all'}")


def _smallest(matrix: sp.csr_array, k: int, seed: int, vectors: bool):
    n = matrix.shape[0]
    if n <= DENSE_MAX_NODES:
        values, basis = np.linalg.eigh(matrix.toarray())
        return values[:k], (basis[:, :k] if vectors else None), "dense symmetric solver, full spectrum", 1e-10
    if n > SPARSE_MAX_NODES:
        raise Unsupported(f"eigenvalues are not offered for a connected piece above {SPARSE_MAX_NODES} nodes; components and cycle rank are exact at any size")
    # A block method, because single-vector Lanczos returns one copy of a repeated eigenvalue and a ring's come in pairs.
    # Preconditioned by a factorization of the Laplacian shifted just above zero, which is positive definite.
    block = min(n - 1, k + BLOCK_EXTRA)
    preconditioner, how = None, "no preconditioner"
    if n <= FACTOR_MAX_NODES:                                      # a factorization makes the solver reliable; its cost grows fast on hub-heavy graphs
        factor = splu((matrix + SHIFT * sp.eye_array(n)).tocsc(), permc_spec="MMD_AT_PLUS_A")     # symmetric ordering: far less fill than the default
        preconditioner, how = LinearOperator((n, n), matvec=factor.solve, matmat=factor.solve, dtype=float), "preconditioned by a shifted factorization"
    start = np.random.default_rng(seed).standard_normal((n, block))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")                            # convergence is judged below from the residual, not from a warning
        values, basis = lobpcg(matrix, start, M=preconditioner, largest=False, tol=1e-9, maxiter=300)
    order = np.argsort(values)[:k]
    values, basis = values[order], basis[:, order]
    residual = float(np.max(np.linalg.norm(matrix @ basis - basis * values, axis=0)))
    if residual > 1e-6:
        raise Unsupported(f"the eigensolver did not converge on a piece of {n} nodes (residual {residual:.1e}); no eigenvalue is reported")
    return (values, (basis if vectors else None),
            f"block eigensolver (LOBPCG), {how}, block of {block}, {k} smallest kept, start from seed {seed}", max(1e-7, residual))


def _pieces(a: sp.csr_array) -> tuple[int, list[np.ndarray]]:
    """Number of connected pieces and the node sets of those with at least two nodes, largest first."""
    count, labels = csgraph.connected_components(a, directed=False)
    order = np.argsort(labels, kind="stable")
    bounds = np.flatnonzero(np.diff(labels[order])) + 1
    groups = [g for g in np.split(order, bounds) if len(g) >= 2]
    groups.sort(key=lambda g: (-len(g), int(g[0])))
    return int(count), groups


def spectrum(snapshot: Snapshot, *, k: int = 8, layers=None, weighted: bool = False, normalized: bool = True, seed: int = 0) -> dict:
    """The k smallest Laplacian eigenvalues. Each connected piece contributes exactly one zero, so the zeros are
    counted from the pieces and never left to an iterative solver, which can miss repeated eigenvalues. The rest come
    from each piece's own spectrum. `algebraic_connectivity` is the second smallest eigenvalue of the whole graph (zero
    when it is in pieces); `largest_component_connectivity` is the same for the largest piece."""
    started = time.perf_counter()
    if not 2 <= k <= 64:
        raise ValueError("k is between 2 and 64")
    if snapshot.n < 3:
        raise Unsupported("a spectrum needs at least three nodes")
    k = min(k, snapshot.n - 1)
    matrix = laplacian(snapshot, layers=layers, weighted=weighted, normalized=normalized)
    count, groups = _pieces(undirected(snapshot, layers=layers))
    methods, tolerance, exact, inner, positive = set(), 1e-10, True, None, []
    wanted = max(0, k - count)                                     # non-zero eigenvalues still needed after one zero per piece
    for index, nodes in enumerate(groups):
        take = wanted + 1 if wanted else (2 if index == 0 else 0)  # the largest piece's second eigenvalue is always reported
        take = min(take, len(nodes) - 1) if len(nodes) > DENSE_MAX_NODES else min(take, len(nodes))
        if take < 2:
            continue
        values, _, method, tol = _smallest(sp.csr_array(matrix[nodes][:, nodes]), take, seed, vectors=False)
        methods.add(method)
        tolerance, exact = max(tolerance, tol), exact and len(nodes) <= DENSE_MAX_NODES
        rest = [float(max(0.0, v)) for v in values[1:]]            # values[0] is this piece's zero
        if index == 0:
            inner = rest[0]
        positive += rest
    values = [0.0] * min(k, count) + sorted(positive)[:wanted]
    return _meta(snapshot, "spectrum", started, operator=_operator(layers, weighted, normalized),
                 method="; ".join(sorted(methods)) or "pieces counted; no eigenvalue solve needed", numerical_tolerance=tolerance,
                 eigenvalues=[round(v, 10) for v in values], zero_eigenvalues=min(k, count), components=count,
                 algebraic_connectivity=round(values[1], 10) if len(values) > 1 else 0.0, largest_component_connectivity=None if inner is None else round(inner, 10),
                 largest_component_nodes=int(len(groups[0])) if groups else 1, exact=exact,
                 caveat=None if exact else f"above the dense limit a block solver is used per piece: an eigenvalue repeated more than {BLOCK_EXTRA} times beyond those asked for would be undercounted",
                 meaning="How weakly the recorded graph hangs together. Not a measure of operational risk.")


def weakest_cut(snapshot: Snapshot, *, layers=None, weighted: bool = False, seed: int = 0, max_edges: int = 200) -> dict:
    """Split the largest connected piece in two by the sign of its Fiedler vector and name the statements that cross.
    A heuristic cut: it is usually small, and is not guaranteed to be the smallest."""
    started = time.perf_counter()
    a = undirected(snapshot, layers=layers, weighted=weighted)
    _, groups = _pieces(a)
    if not groups or len(groups[0]) < 3:
        raise Unsupported("the largest connected piece has fewer than three nodes")
    nodes = np.sort(groups[0])
    matrix = laplacian(snapshot, layers=layers, weighted=weighted, normalized=True)
    _, basis, method, _ = _smallest(sp.csr_array(matrix[nodes][:, nodes]), 2, seed, vectors=True)
    fiedler = basis[:, 1]
    if fiedler[np.argmax(np.abs(fiedler))] < 0:                    # fix the sign, which a solver is free to choose
        fiedler = -fiedler
    side = np.zeros(snapshot.n, dtype=np.int8)
    side[nodes[fiedler >= 0]], side[nodes[fiedler < 0]] = 1, 2
    crossing = np.flatnonzero((side[snapshot.src] > 0) & (side[snapshot.dst] > 0) & (side[snapshot.src] != side[snapshot.dst])
                              & (np.ones(snapshot.m, dtype=bool) if layers is None else np.isin(snapshot.layer, snapshot._layer_codes(layers))))
    return _meta(snapshot, "weakest_cut", started, operator=_operator(layers, weighted, True), method=method + "; sign of the second eigenvector",
                 sides=[int((side == 1).sum()), int((side == 2).sum())], crossing_statements=int(len(crossing)),
                 crossing=[{"from": snapshot.name(int(snapshot.src[e])), "to": snapshot.name(int(snapshot.dst[e])),
                            "predicate": snapshot.predicates[int(snapshot.predicate[e])]} for e in crossing[:max_edges].tolist()],
                 side_of={"first": [snapshot.name(int(i)) for i in np.flatnonzero(side == 1)[:max_edges].tolist()]} if snapshot.n <= 2000 else None,
                 exact=False, meaning="Where the largest connected piece is thinnest by a spectral heuristic. The statements listed are the ones joining its two sides.")


def clusters(snapshot: Snapshot, *, k: int = 4, layers=None, seed: int = 0) -> dict:
    """Spectral clustering of the largest connected piece: k-means on the rows of its k smallest eigenvectors
    (row-normalized). Other pieces are already separate and are only counted. Labels depend on the seed; compare
    clusterings by which nodes share a cluster, never by label number."""
    started = time.perf_counter()
    if not 2 <= k <= 32 or snapshot.n <= k:
        raise ValueError("k is between 2 and 32 and smaller than the number of nodes")
    count, groups = _pieces(undirected(snapshot, layers=layers))
    if not groups or len(groups[0]) <= k:
        raise Unsupported("the largest connected piece is too small to cluster")
    nodes = groups[0]
    matrix = laplacian(snapshot, layers=layers, normalized=True)
    _, basis, method, _ = _smallest(sp.csr_array(matrix[nodes][:, nodes]), k, seed, vectors=True)
    rows = basis / np.maximum(np.linalg.norm(basis, axis=1, keepdims=True), 1e-12)
    _, found = kmeans2(rows, k, minit="++", seed=seed)
    labels = np.full(snapshot.n, -1, dtype=int)                   # -1: not in the largest piece, which is the only one clustered
    labels[nodes] = found
    return _meta(snapshot, "clusters", started, operator=_operator(layers, False, True), method=method + f"; k-means++ with seed {seed}", k=k,
                 clustered_nodes=int(len(nodes)), other_pieces=count - 1,
                 sizes=sorted(np.bincount(found, minlength=k).tolist(), reverse=True), labels=labels.tolist() if snapshot.n <= 5000 else None,
                 exact=False, meaning="Groups of nodes more tied to each other than to the rest, by a heuristic with a random start.")


def communities(snapshot: Snapshot, *, layers=None, weighted: bool = False, seed: int = 0, top: int = 20) -> dict:
    """Groups found by modularity maximization (Louvain, as implemented in NetworkX) on the undirected graph of the
    chosen layers: unlike `clusters`, the number of groups is not chosen by the caller and every connected piece is
    covered. Direction is dropped, which the answer says. The method is a heuristic with a random start: another
    seed can give another grouping of similar modularity, so groups are compared by membership, never by number."""
    import networkx as nx

    started = time.perf_counter()
    matrix = sp.triu(undirected(snapshot, layers=layers, weighted=weighted)).tocoo()
    graph = nx.Graph()
    graph.add_nodes_from(range(snapshot.n))
    graph.add_weighted_edges_from(zip(matrix.row.tolist(), matrix.col.tolist(), matrix.data.tolist(), strict=True))
    if graph.number_of_edges() == 0:
        raise Unsupported("no relationship on the chosen layers joins two nodes, so there is nothing to group")
    found = sorted((sorted(g) for g in nx.community.louvain_communities(graph, weight="weight", seed=seed)), key=lambda g: (-len(g), g[0]))
    labels = np.full(snapshot.n, -1, dtype=int)
    for number, group in enumerate(found):
        labels[group] = number
    between = int(np.count_nonzero(labels[matrix.row] != labels[matrix.col]))
    rows = []
    for number, group in enumerate(found[:max(1, min(top, 1000))]):
        counts = np.bincount(snapshot.cls[group], minlength=len(snapshot.classes))
        rows.append({"community": number, "nodes": len(group), "examples": [snapshot.name(i) for i in group[:5]],
                     "classes": {snapshot.classes[int(c)]: int(counts[c]) for c in np.argsort(-counts)[:4] if counts[c]}})
    return _meta(snapshot, "communities", started, operator=_operator(layers, weighted, False), method=f"Louvain modularity maximization (NetworkX), seed {seed}",
                 communities=len(found), single_node_communities=sum(1 for g in found if len(g) == 1),
                 modularity=round(float(nx.community.modularity(graph, found, weight="weight")), 6),
                 joined_pairs=int(matrix.nnz), pairs_between_communities=between, sizes=[len(g) for g in found[:200]], ranking=rows,
                 labels=labels.tolist() if snapshot.n <= 5000 else None, exact=False, direction="dropped: a pair is joined if either relies on the other",
                 meaning="Groups of nodes more tied to each other than to the rest, by a heuristic with a random start. A group is not a team, "
                         "an application or a failure domain unless something else recorded says so.")


def drift(before: Snapshot, after: Snapshot, *, k: int = 8, layers=None, seed: int = 0) -> dict:
    """Distance between the k smallest normalized-Laplacian eigenvalues of two snapshots. Zero for graphs with the
    same spectrum (in particular the same graph relabelled); a larger value means the overall shape changed more.
    It says that structure changed, not what changed or whether it matters."""
    started = time.perf_counter()
    if before.tenant_id != after.tenant_id:
        raise ValueError("snapshots of different tenants are never compared")
    a, b = spectrum(before, k=k, layers=layers, seed=seed), spectrum(after, k=k, layers=layers, seed=seed)
    m = min(len(a["eigenvalues"]), len(b["eigenvalues"]))
    x, y = np.array(a["eigenvalues"][:m]), np.array(b["eigenvalues"][:m])
    return _meta(after, "drift", started, before=before.key, operator=a["operator"], compared_eigenvalues=m,
                 distance=round(float(np.linalg.norm(x - y)), 10), largest_change=round(float(np.max(np.abs(x - y))), 10),
                 components_before=a["components"], components_after=b["components"],
                 connectivity_before=a["algebraic_connectivity"], connectivity_after=b["algebraic_connectivity"],
                 numerical_tolerance=max(a["numerical_tolerance"], b["numerical_tolerance"]), exact=a["exact"] and b["exact"],
                 meaning="How much the overall shape of the graph changed between two snapshots. Says nothing about cause.")


def signal_smoothness(snapshot: Snapshot, signal, *, layers=None, weighted: bool = False) -> dict:
    """How much a per-node value (utilization, latency, incident count) differs across joined nodes: the Rayleigh
    quotient xᵀLx / xᵀx of the centred signal on the combinatorial Laplacian. Zero when every joined pair agrees."""
    started = time.perf_counter()
    x = np.asarray(signal, dtype=float)
    if x.shape != (snapshot.n,) or not np.all(np.isfinite(x)):
        raise ValueError("the signal has one finite value per node")
    centred = x - x.mean()
    energy = float(centred @ centred)
    a = undirected(snapshot, layers=layers, weighted=weighted)
    matrix = laplacian(snapshot, layers=layers, weighted=weighted, normalized=False)
    variation = float(centred @ (matrix @ centred))
    edges = a.nnz // 2
    return _meta(snapshot, "signal_smoothness", started, operator=_operator(layers, weighted, False), total_variation=round(variation, 10),
                 rayleigh_quotient=round(variation / energy, 10) if energy > 0 else 0.0, mean_squared_difference_per_edge=round(variation / edges, 10) if edges else 0.0,
                 exact=True, meaning="Low: joined nodes carry similar values. High: values jump across relationships. A description of the signal, not a cause.")


def topology(snapshot: Snapshot, *, layers=None, max_listed: int = 200) -> dict:
    """Connected pieces, independent cycles, and the single statements and single nodes whose removal disconnects
    something (bridges and articulation points) in the symmetrized graph."""
    import networkx as nx

    started = time.perf_counter()
    a = undirected(snapshot, layers=layers)
    count, _ = csgraph.connected_components(a, directed=False)
    edges = a.nnz // 2
    out = {"operator": f"symmetrized graph, layers: {sorted(layers) if layers is not None else 'all'}", "components": int(count), "undirected_edges": int(edges),
           "independent_cycles": int(edges - snapshot.n + count), "exact": True,
           "meaning": "Bridges and cut nodes are single points in the recorded structure. Whether losing one matters depends on what it carries, which this does not know."}
    if snapshot.n > TOPOLOGY_MAX_NODES:
        return _meta(snapshot, "topology", started, **out, bridges=None, cut_nodes=None,
                     unsupported=f"bridges and cut nodes are not offered above {TOPOLOGY_MAX_NODES} nodes; components and cycles above are exact")
    graph = nx.from_scipy_sparse_array(a)
    bridges = sorted((min(u, v), max(u, v)) for u, v in nx.bridges(graph))
    cuts = sorted(nx.articulation_points(graph))
    return _meta(snapshot, "topology", started, **out, bridge_count=len(bridges), cut_node_count=len(cuts),
                 bridges=[[snapshot.name(u), snapshot.name(v)] for u, v in bridges[:max_listed]], cut_nodes=[snapshot.name(i) for i in cuts[:max_listed]])


def refinement(snapshot: Snapshot, *, layers=None, max_rounds: int = 100) -> dict:
    """The coarsest partition in which nodes of a cell have the same class and the same number of typed, directed
    relationships into every cell (colour refinement). Nodes in different cells are certainly not interchangeable;
    nodes in the same cell look alike to this test and may still differ. It is an upper bound on symmetry, not the
    orbits themselves."""
    started = time.perf_counter()
    if snapshot.n > REFINEMENT_MAX_NODES:
        raise Unsupported(f"colour refinement is not offered above {REFINEMENT_MAX_NODES} nodes")
    codes = snapshot._layer_codes(layers)
    keep = np.ones(snapshot.m, dtype=bool) if codes is None else np.isin(snapshot.layer, codes)
    src, dst, predicate = snapshot.src[keep].tolist(), snapshot.dst[keep].tolist(), snapshot.predicate[keep].tolist()
    colour: list[int] = [int(c) for c in snapshot.cls]            # start from the node's class
    names: dict = {}
    rounds = 0
    for rounds in range(1, max_rounds + 1):  # noqa: B007
        seen: list[list[tuple]] = [[] for _ in range(snapshot.n)]
        for s, d, p in zip(src, dst, predicate, strict=True):
            seen[s].append((0, p, colour[d]))
            seen[d].append((1, p, colour[s]))
        names = {}
        fresh = [names.setdefault((colour[i], tuple(sorted(seen[i]))), len(names)) for i in range(snapshot.n)]
        stable = len(set(fresh)) == len(set(colour))
        colour = fresh
        if stable:
            break
    cells: dict[int, list[int]] = {}
    for i, c in enumerate(colour):
        cells.setdefault(c, []).append(i)
    ordered = sorted(cells.values(), key=lambda cell: (-len(cell), cell[0]))
    return _meta(snapshot, "refinement", started, kind="equitable partition by colour refinement: an upper bound on automorphism orbits", rounds=rounds,
                 cells=len(ordered), largest_cell=len(ordered[0]) if ordered else 0, singletons=sum(len(c) == 1 for c in ordered),
                 cell_sizes=[len(c) for c in ordered[:200]], cell_of=colour if snapshot.n <= 5000 else None, exact=True, is_orbit_partition=False,
                 meaning="Large cells are groups of nodes wired alike (replicas, peers). A node that leaves its cell between snapshots stopped being wired like its peers.")


def orbits(snapshot: Snapshot, *, layers=None) -> dict:
    """Exact automorphism orbits respecting node classes, relationship types and direction, for small graphs only."""
    import networkx as nx
    from networkx.algorithms import isomorphism

    started = time.perf_counter()
    if snapshot.n > ORBIT_MAX_NODES:
        raise Unsupported(f"exact orbits are offered up to {ORBIT_MAX_NODES} nodes; use refinement, which gives an upper bound")
    codes = snapshot._layer_codes(layers)
    keep = np.ones(snapshot.m, dtype=bool) if codes is None else np.isin(snapshot.layer, codes)
    graph = nx.MultiDiGraph()
    graph.add_nodes_from((i, {"c": int(snapshot.cls[i])}) for i in range(snapshot.n))
    graph.add_edges_from((int(s), int(d), {"p": int(p)}) for s, d, p in zip(snapshot.src[keep], snapshot.dst[keep], snapshot.predicate[keep], strict=True))
    matcher = isomorphism.MultiDiGraphMatcher(graph, graph, node_match=isomorphism.categorical_node_match("c", None),
                                              edge_match=isomorphism.categorical_multiedge_match("p", None))
    parent = list(range(snapshot.n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    count = 0
    for mapping in matcher.isomorphisms_iter():
        count += 1
        if count > ORBIT_MAX_AUTOMORPHISMS:
            raise Unsupported(f"more than {ORBIT_MAX_AUTOMORPHISMS} automorphisms; exact orbits were not completed. Use refinement.")
        for a, b in mapping.items():
            parent[find(a)] = find(b)
    groups: dict[int, list[int]] = {}
    for i in range(snapshot.n):
        groups.setdefault(find(i), []).append(i)
    ordered = sorted(groups.values(), key=lambda g: (-len(g), g[0]))
    return _meta(snapshot, "orbits", started, kind="automorphism orbits (exact)", automorphisms=count, orbits=len(ordered),
                 orbit_sizes=[len(g) for g in ordered], orbit_members=[[snapshot.name(i) for i in g] for g in ordered], exact=True, is_orbit_partition=True,
                 meaning="Nodes in one orbit are interchangeable in the recorded structure: swapping them changes nothing that was recorded.")
