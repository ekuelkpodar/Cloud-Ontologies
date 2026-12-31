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


def test_failure_domains_on_a_hand_worked_estate():
    # 0 region R · 1 zone Z1 in R · 2 zone Z2 in R · 3 db in Z1 · 4 api in Z2 · 5 web, placement not recorded · 6 region R2 · 7 cache in R2
    snapshot = sparse.from_edges(8, [(1, 0, "locatedIn"), (2, 0, "locatedIn"), (3, 1, "inZone"), (4, 2, "inZone"), (7, 6, "locatedIn"),
                                     (4, 3, "dependsOn"), (5, 4, "dependsOn"), (4, 7, "dependsOn")],
                                 classes=["Region", "Zone", "Zone", "DatabaseInstance", "Microservice", "Microservice", "Region", "CacheService"])
    out = sparse.failure_domains(snapshot)
    by_domain = {r["domain"]: r for r in out["ranking"]}
    assert out["exact"] and out["domains"] == out["domains_evaluated"] == 4 and out["nodes_without_recorded_placement"] == 1
    assert (by_domain[1]["placed"], by_domain[1]["domains_inside"], by_domain[1]["relying_from_outside"]) == (1, 0, 2)      # Z1 holds the db; api and web rely on it
    assert (by_domain[2]["placed"], by_domain[2]["relying_from_outside"], by_domain[2]["relying_examples"]) == (1, 1, [5])
    assert (by_domain[0]["placed"], by_domain[0]["domains_inside"], by_domain[0]["relying_from_outside"]) == (2, 2, 1)      # the region holds both zones' resources
    assert (by_domain[6]["placed"], by_domain[6]["relying_from_outside"]) == (1, 2) and by_domain[6]["class"] == "Region"
    assert out["ranking"][0]["domain"] == 0 and "Not a prediction" in out["meaning"]
    nothing = sparse.failure_domains(sparse.from_edges(3, [(0, 1, "dependsOn")]))
    assert nothing["domains"] == 0 and nothing["ranking"] == [] and nothing["nodes_without_recorded_placement"] == 3      # no placement recorded is not "no risk"
    cut = sparse.failure_domains(snapshot, budget=Budget(max_seconds=1e-9))
    assert cut["truncated"] and not cut["exact"] and cut["domains_evaluated"] < cut["domains"]


def test_failure_domains_agree_with_networkx_on_a_generated_estate():
    snapshot = sparse.synthetic(400, seed=5)
    placed, relies = reference(snapshot, ("failure-domain",)), reference(snapshot, ("service", "connectivity"))
    out = sparse.failure_domains(snapshot, top=1000)
    assert out["exact"] and out["domains"] == len(out["ranking"]) > 0
    for row in out["ranking"]:
        inside = nx.ancestors(placed, row["domain"]) | {row["domain"]}
        touched = set().union(*(nx.ancestors(relies, x) for x in inside)) - inside
        domains_inside = sum(1 for x in inside - {row["domain"]} if placed.in_degree(x) > 0)
        assert (row["placed"], row["domains_inside"], row["relying_from_outside"]) == (len(inside) - 1 - domains_inside, domains_inside, len(touched)), row["domain"]


def test_redundancy_counts_recorded_copies_and_their_placements_on_a_hand_worked_estate():
    # 0 replica set A with pods 1,2 on hosts 3,4 · 5 replica set B with pods 6,7 both on host 3 · 8 replica set C with one pod 9, placement not recorded
    # 10 database replicating to 11 and 12, all in region 13 · 14 network with one subnet 15 (composition, not redundancy)
    classes = ["ReplicaSet", "Pod", "Pod", "VirtualHost", "VirtualHost", "ReplicaSet", "Pod", "Pod", "ReplicaSet", "Pod",
               "DatabaseInstance", "Replica", "Replica", "Region", "VirtualNetwork", "Subnet"]
    snapshot = sparse.from_edges(16, [(1, 0, "partOf"), (2, 0, "partOf"), (1, 3, "hostedOn"), (2, 4, "hostedOn"), (6, 5, "partOf"), (7, 5, "partOf"), (6, 3, "hostedOn"),
                                      (7, 3, "hostedOn"), (9, 8, "partOf"), (10, 11, "replicatesTo"), (10, 12, "replicatesTo"), (10, 13, "locatedIn"),
                                      (11, 13, "locatedIn"), (12, 13, "locatedIn"), (15, 14, "partOf")], classes=classes)
    out = sparse.redundancy(snapshot)
    by_group = {r["group"]: r for r in out["ranking"]}
    assert out["exact"] and out["sets"] == 4 and set(by_group) == {0, 5, 8, 10}                     # the network and its subnet are not a set of copies
    assert (by_group[0]["copies"], by_group[0]["distinct_placements"], by_group[0]["concern"]) == (2, 2, None)
    assert (by_group[5]["concern"], by_group[5]["shared_placement"]) == ("all_copies_share_one_placement", 3)
    assert (by_group[8]["copies"], by_group[8]["concern"], by_group[8]["copies_without_recorded_placement"]) == (1, "single_copy", 1)
    assert (by_group[10]["copies"], by_group[10]["by"], by_group[10]["concern"], by_group[10]["shared_placement"]) == (3, "replicatesTo", "all_copies_share_one_placement", 13)
    assert [r["group"] for r in out["ranking"]] == [8, 5, 10, 0] and (out["single_copy"], out["sharing_one_placement"]) == (1, 2)
    assert "not thereby resilient" in out["meaning"]
    unplaced = sparse.redundancy(sparse.from_edges(3, [(1, 0, "partOf"), (2, 0, "partOf")], classes=["ReplicaSet", "Pod", "Pod"]))
    assert unplaced["ranking"][0]["concern"] is None and unplaced["ranking"][0]["copies_without_recorded_placement"] == 2      # unknown placement is not a shared one
    partly = sparse.redundancy(sparse.from_edges(4, [(1, 0, "partOf"), (2, 0, "partOf"), (1, 3, "hostedOn")], classes=["ReplicaSet", "Pod", "Pod", "VirtualHost"]))
    assert partly["ranking"][0]["concern"] is None
    cut = sparse.redundancy(snapshot, budget=Budget(max_seconds=1e-9))
    assert cut["truncated"] and not cut["exact"]


def test_redundancy_agrees_with_a_plain_recount_on_a_generated_estate():
    snapshot = sparse.synthetic(3000, seed=11)
    out = sparse.redundancy(snapshot, top=1000, member_classes=("Pod",))
    names = [snapshot.predicates[int(c)] for c in snapshot.predicate.tolist()]
    pod = snapshot.classes.index("Pod")
    members: dict = {}
    placed: dict = {}
    for a, b, p in zip(snapshot.src.tolist(), snapshot.dst.tolist(), names, strict=True):
        if p == "partOf" and snapshot.cls[a] == pod:
            members.setdefault(b, set()).add(a)
        elif p in sparse.PLACEMENTS:
            placed.setdefault(a, set()).add(b)
    assert out["sets"] == len(members) and out["exact"] and out["single_copy"] == sum(1 for ms in members.values() if len(ms) == 1)
    for row in out["ranking"]:
        ms = members[row["group"]]
        where = set().union(*(placed.get(m, set()) for m in ms))
        assert (row["copies"], row["distinct_placements"], row["copies_without_recorded_placement"]) == (len(ms), len(where), sum(1 for m in ms if m not in placed))
        assert (row["concern"] == "all_copies_share_one_placement") == (len(ms) > 1 and len(where) == 1 and all(m in placed for m in ms))
