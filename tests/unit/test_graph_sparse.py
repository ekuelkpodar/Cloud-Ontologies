"""Sparse graph snapshots: every bounded query is checked against NetworkX on graphs small enough to trust it."""
import networkx as nx
import numpy as np
import pytest

from aci.graph import sparse
from aci.graph.sparse import Budget, ResultCache, Snapshot, SnapshotStore, Unsupported
from aci.graph.view import GraphView
from tests.conftest import A, B, T


def reference(snapshot, layers=None):
    graph = nx.DiGraph()
    graph.add_nodes_from(range(snapshot.n))
    keep = np.ones(snapshot.m, dtype=bool) if layers is None else np.isin(snapshot.layer, [sparse.LAYERS.index(x) for x in layers])
    graph.add_edges_from(zip(snapshot.src[keep].tolist(), snapshot.dst[keep].tolist(), strict=True))
    return graph


@pytest.mark.parametrize("seed", range(6))
def test_reach_paths_and_components_agree_with_networkx(seed):
    s = sparse.synthetic(400, seed=seed, cycles=seed)
    for layers in (None, ("service",), ("resource", "failure-domain")):
        graph = reference(s, layers)
        rng = np.random.default_rng(seed)
        for node in rng.integers(0, s.n, 12).tolist():
            assert set(sparse.reach(s, node, layers=layers)["nodes"]) == nx.descendants(graph, node)
            assert set(sparse.reach(s, node, direction="in", layers=layers)["nodes"]) == nx.ancestors(graph, node)
            two = set(nx.single_source_shortest_path_length(graph, node, cutoff=2)) - {node}
            out = sparse.reach(s, node, depth=2, layers=layers)
            assert set(out["nodes"]) == two and out["exact"] and sum(out["per_hop"]) == out["count"]
            both = set(nx.single_source_shortest_path_length(graph.to_undirected(), node, cutoff=1)) - {node}
            assert set(sparse.reach(s, node, direction="both", depth=1, layers=layers)["nodes"]) == both
        for a, b in rng.integers(0, s.n, (25, 2)).tolist():
            found = sparse.shortest_path(s, a, b, layers=layers)
            assert found["exact"]
            if nx.has_path(graph, a, b):
                assert found["found"] and found["hops"] == nx.shortest_path_length(graph, a, b)
                path = found["path"]
                assert path[0] == a and path[-1] == b and all(graph.has_edge(x, y) for x, y in zip(path, path[1:], strict=False))
            else:
                assert not found["found"] and found["path"] is None
        parts = sparse.components(s, layers=layers)
        assert parts["components"] == nx.number_weakly_connected_components(graph)
        cyclic = [c for c in nx.strongly_connected_components(graph) if len(c) > 1]
        assert parts["cycles"] == len(cyclic) and parts["nodes_in_cycles"] == sum(len(c) for c in cyclic)
        assert parts["largest"] == max(len(c) for c in nx.weakly_connected_components(graph))


def test_the_generator_is_determined_by_its_arguments_and_is_acyclic_unless_asked():
    a, b, c = sparse.synthetic(5_000, seed=3), sparse.synthetic(5_000, seed=3), sparse.synthetic(5_000, seed=4)
    assert a.key == b.key != c.key and a.n == 5_000 and np.array_equal(a.src, b.src)
    assert sparse.components(a)["cycles"] == 0 and sparse.components(sparse.synthetic(5_000, seed=3, cycles=5))["cycles"] >= 1
    summary = a.summary()
    assert set(summary["edges_by_layer"]) == {"resource", "service", "iam", "connectivity", "financial", "organizational", "failure-domain"}
    assert set(summary["nodes_by_class"]) == set(sparse.SYNTHETIC_CLASSES) and sum(summary["nodes_by_class"].values()) == 5_000
    assert len({(x, y, p) for x, y, p in zip(a.src.tolist(), a.dst.tolist(), a.predicate.tolist(), strict=True)}) == a.m     # no duplicate edges
    assert float(a.weight.min()) > 0 and float(a.weight.max()) <= 1 and not np.any(a.src == a.dst)
    with pytest.raises(ValueError):
        sparse.synthetic(50)


def test_a_budget_marks_the_answer_truncated_and_never_exact():
    s = sparse.synthetic(20_000, seed=1)
    hub = sparse.dependents_ranking(s)["ranking"][0]["node"]
    full = sparse.reach(s, hub, direction="in", layers=("service",))
    cut = sparse.reach(s, hub, direction="in", layers=("service",), budget=Budget(max_nodes=10))
    assert full["exact"] and full["count"] > 10
    assert cut["truncated"] and not cut["exact"] and cut["count"] == 10 and set(cut["nodes"]) <= set(full["nodes"])
    slow = sparse.reach(s, hub, direction="in", budget=Budget(max_seconds=1e-9))
    assert slow["truncated"] and slow["count"] == 0
    far = full["nodes"][-1]
    assert sparse.shortest_path(s, far, hub, layers=("service",))["found"]
    starved = sparse.shortest_path(s, far, hub, layers=("service",), budget=Budget(max_nodes=2))
    assert starved["truncated"] and not starved["found"] and not starved["exact"]              # "not found" here proves nothing, and says so
    with pytest.raises(ValueError):
        Budget(max_nodes=0)


def test_rankings_are_exact_where_claimed_and_refused_where_not_offered():
    s = sparse.synthetic(1_500, seed=2)
    graph = reference(s, ("service",))
    ranking = sparse.dependents_ranking(s, top=5)["ranking"]
    assert [r["direct_dependents"] for r in ranking] == sorted((d for _, d in graph.in_degree()), reverse=True)[:5]
    exact = sparse.bottlenecks(s, top=5)
    truth = nx.betweenness_centrality(graph)
    assert exact["exact"] and exact["method"] == "exact" and [r["node"] for r in exact["ranking"]] == sorted(truth, key=lambda i: (-truth[i], i))[:5]
    estimated = sparse.bottlenecks(sparse.synthetic(3_000, seed=2), samples=50)
    assert not estimated["exact"] and "estimated from 50 sampled sources" in estimated["method"]
    with pytest.raises(Unsupported, match="dependents_ranking"):
        sparse.bottlenecks(sparse.synthetic(60_000, seed=2))


def test_a_snapshot_of_a_view_matches_the_view_and_is_stable_under_reordering(demo):
    view = GraphView(demo.db, A, T("10:40"))
    s = sparse.from_view(view)
    assert s.n == len(view.nodes) and s.ids == tuple(sorted(view.nodes)) and s.tenant_id == A
    for node in list(view.nodes)[:40]:
        near = {n["id"] for n in view.neighborhood(node, depth=2, limit=10_000)["nodes"]} - {node}
        assert set(sparse.reach(s, node, direction="both", depth=2)["nodes"]) == near
    again = GraphView(demo.db, A, T("10:40"))
    again.edges.reverse()
    again.nodes = dict(reversed(list(again.nodes.items())))
    assert sparse.from_view(again).key == s.key                                                 # order of arrival does not change the key
    assert sparse.from_view(GraphView(demo.db, A, T("10:05"))).key != s.key                    # another time is another snapshot
    assert sparse.from_view(GraphView(demo.db, B, T("10:40"))).key != s.key
    assert "service" in s.summary()["edges_by_layer"] and "organizational" in s.summary()["edges_by_layer"]
    with pytest.raises(KeyError):
        sparse.reach(s, "r_does_not_exist")
    with pytest.raises(ValueError, match="unknown layers"):
        sparse.reach(s, s.ids[0], layers=("everything",))


def test_snapshots_are_handed_only_to_their_tenant_and_results_are_cached_per_snapshot(demo):
    store, cache = SnapshotStore(capacity=2), ResultCache()
    mine, theirs = sparse.from_view(GraphView(demo.db, A, T("10:40"))), sparse.from_view(GraphView(demo.db, B, T("10:40")))
    key = store.put(mine)
    store.put(theirs)
    assert store.get(A, key) is mine
    with pytest.raises(KeyError):
        store.get(B, key)                                                                       # the key alone opens nothing
    first = cache.run(mine, sparse.components)
    second = cache.run(mine, sparse.components)
    other = cache.run(theirs, sparse.components)
    assert (first["cached"], second["cached"], other["cached"]) == (False, True, False) and (cache.hits, cache.misses) == (1, 2)
    assert {k: v for k, v in first.items() if k != "cached"} == {k: v for k, v in second.items() if k != "cached"}
    big = sparse.synthetic(20_000, seed=1)
    cut = cache.run(big, sparse.reach, 0, direction="in", budget=Budget(max_nodes=1))
    assert cut["truncated"] and cache.run(big, sparse.reach, 0, direction="in", budget=Budget(max_nodes=1))["cached"] is False    # truncated answers are not kept
    for seed in range(3):
        store.put(sparse.synthetic(200, seed=seed, tenant_id=A))
    with pytest.raises(KeyError):
        store.get(A, key)                                                                       # bounded: the oldest snapshot was dropped


def test_a_malformed_snapshot_is_refused():
    good = sparse.synthetic(200)
    with pytest.raises(ValueError, match="does not exist"):
        Snapshot(good.tenant_id, good.src + 10_000, good.dst, good.predicate, good.layer, good.weight, good.cls, good.classes, good.predicates)
    with pytest.raises(ValueError, match="differ in length"):
        Snapshot(good.tenant_id, good.src[:-1], good.dst, good.predicate, good.layer, good.weight, good.cls, good.classes, good.predicates)
