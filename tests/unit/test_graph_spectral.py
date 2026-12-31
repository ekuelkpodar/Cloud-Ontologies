"""Spectral, symmetry and topology summaries, checked against closed forms on graphs whose answers are known."""
import math

import numpy as np
import pytest

from aci.graph import sparse, spectral
from aci.graph.sparse import Unsupported


def path(n):
    return sparse.from_edges(n, [(i, i + 1) for i in range(n - 1)])


def cycle(n, offset=0, total=None):
    return [(offset + i, offset + (i + 1) % n) for i in range(n)]


def clique(n, offset=0):
    return [(offset + i, offset + j) for i in range(n) for j in range(i + 1, n)]


def relabel(snapshot, seed=0):
    order = np.random.default_rng(seed).permutation(snapshot.n)
    edges = [(int(order[s]), int(order[d]), snapshot.predicates[int(p)], float(w))
             for s, d, p, w in zip(snapshot.src, snapshot.dst, snapshot.predicate, snapshot.weight, strict=True)]
    classes = [""] * snapshot.n
    for i in range(snapshot.n):
        classes[int(order[i])] = snapshot.classes[int(snapshot.cls[i])]
    return sparse.from_edges(snapshot.n, edges, classes=classes)


def eigen(snapshot, k, **options):
    return spectral.spectrum(snapshot, k=k, **options)["eigenvalues"]


def test_closed_form_spectra_of_paths_cycles_and_cliques():
    n = 12
    assert eigen(path(n), n - 1, normalized=False) == pytest.approx(sorted(2 - 2 * math.cos(math.pi * k / n) for k in range(n))[:n - 1], abs=1e-9)
    ring = sparse.from_edges(n, cycle(n))
    assert eigen(ring, n - 1, normalized=False) == pytest.approx(sorted(2 - 2 * math.cos(2 * math.pi * k / n) for k in range(n))[:n - 1], abs=1e-9)
    assert eigen(ring, n - 1) == pytest.approx(sorted(1 - math.cos(2 * math.pi * k / n) for k in range(n))[:n - 1], abs=1e-9)     # normalized: divide by degree 2
    full = sparse.from_edges(9, clique(9))
    assert eigen(full, 8, normalized=False) == pytest.approx([0.0] + [9.0] * 7, abs=1e-9)
    assert eigen(full, 8) == pytest.approx([0.0] + [9 / 8] * 7, abs=1e-9)
    out = spectral.spectrum(full, k=4)
    assert out["exact"] and out["zero_eigenvalues"] == 1 and out["components"] == 1 and "symmetrized" in out["operator"] and out["numerical_tolerance"] <= 1e-9


def test_zero_eigenvalues_count_the_pieces_and_direction_is_discarded_on_purpose():
    pieces = sparse.from_edges(13, clique(4) + cycle(5, offset=4) + [(9, 10), (11, 10)])          # a clique, a ring, a path of three, one isolated node
    out = spectral.spectrum(pieces, k=8)
    assert out["zero_eigenvalues"] == 4 == out["components"] and out["algebraic_connectivity"] == 0.0
    assert out["largest_component_nodes"] == 5 and out["largest_component_connectivity"] == pytest.approx(1 - math.cos(2 * math.pi / 5), abs=1e-9)
    forward, backward = sparse.from_edges(6, [(i, i + 1) for i in range(5)]), sparse.from_edges(6, [(i + 1, i) for i in range(5)])
    assert eigen(forward, 5) == eigen(backward, 5)                                               # the same undirected graph
    doubled = sparse.from_edges(6, [(i, i + 1) for i in range(5)] + [(i + 1, i) for i in range(5)])
    assert eigen(doubled, 5) == eigen(forward, 5)                                                # both directions stated: still one undirected edge


def test_the_sparse_solver_agrees_with_a_dense_reference():
    rng = np.random.default_rng(11)
    n = 900
    chords = [(int(a), int(b)) for a, b in rng.integers(0, n, (400, 2)).tolist() if a != b]
    connected = sparse.from_edges(n, cycle(n) + chords)                                           # one piece, above the dense limit
    assert connected.n > spectral.DENSE_MAX_NODES
    out = spectral.spectrum(connected, k=10)
    reference = np.linalg.eigvalsh(spectral.laplacian(connected).toarray())[:10]
    assert not out["exact"] and "LOBPCG" in out["method"] and "undercounted" in out["caveat"]
    assert out["eigenvalues"] == pytest.approx(np.where(np.abs(reference) < 1e-8, 0, reference).tolist(), abs=1e-6)
    assert out["largest_component_connectivity"] == pytest.approx(float(reference[1]), abs=1e-6)


def test_a_graph_in_many_pieces_gets_its_zeros_from_the_pieces_not_from_the_solver():
    s = sparse.synthetic(1_500, seed=5)
    layers = ("service", "resource")
    out = spectral.spectrum(s, k=10, layers=layers)
    full = np.linalg.eigvalsh(spectral.laplacian(s, layers=layers).toarray())
    zeros = int((np.abs(full) < 1e-8).sum())
    assert out["components"] == zeros > 10 and out["eigenvalues"] == [0.0] * 10 and out["zero_eigenvalues"] == 10
    few = sparse.from_edges(700, cycle(650) + clique(5, offset=650) + [(660, 661)])                # a big ring, a clique, a pair and 43 isolated nodes
    mixed = spectral.spectrum(sparse.from_edges(659, cycle(650) + clique(5, offset=650) + [(655, 656), (657, 658)]), k=8)
    dense = np.linalg.eigvalsh(spectral.laplacian(sparse.from_edges(659, cycle(650) + clique(5, offset=650) + [(655, 656), (657, 658)])).toarray())[:8]
    assert mixed["components"] == 4 and mixed["eigenvalues"] == pytest.approx(np.where(np.abs(dense) < 1e-8, 0, dense).tolist(), abs=1e-6)
    assert spectral.spectrum(few, k=4)["eigenvalues"] == [0.0] * 4
    with pytest.raises(Unsupported):
        spectral.spectrum(sparse.from_edges(spectral.SPARSE_MAX_NODES + 10, cycle(spectral.SPARSE_MAX_NODES + 10)), k=4)


def test_weights_are_strengths_and_change_the_weighted_operator_only():
    loose = sparse.from_edges(4, [(0, 1, "dependsOn", 1.0), (1, 2, "dependsOn", 0.1), (2, 3, "dependsOn", 1.0)])
    tight = sparse.from_edges(4, [(0, 1, "dependsOn", 1.0), (1, 2, "dependsOn", 1.0), (2, 3, "dependsOn", 1.0)])
    assert eigen(loose, 3, normalized=False) == eigen(tight, 3, normalized=False)
    weak, strong = eigen(loose, 3, normalized=False, weighted=True)[1], eigen(tight, 3, normalized=False, weighted=True)[1]
    assert weak < strong                                                                         # a weaker tie in the middle: the graph hangs together less
    both = sparse.from_edges(2, [(0, 1, "dependsOn", 0.2), (1, 0, "routesTo", 0.9)])
    assert spectral.undirected(both, weighted=True).toarray().tolist() == [[0.0, pytest.approx(0.9)], [pytest.approx(0.9), 0.0]]


def test_relabelling_changes_nothing_that_is_reported():
    s = sparse.synthetic(300, seed=3, cycles=2)
    t = relabel(s, seed=9)
    assert eigen(s, 12) == pytest.approx(eigen(t, 12), abs=1e-9)
    a, b = spectral.topology(s), spectral.topology(t)
    assert (a["components"], a["independent_cycles"], a["bridge_count"], a["cut_node_count"]) == (b["components"], b["independent_cycles"], b["bridge_count"], b["cut_node_count"])
    assert spectral.refinement(s)["cell_sizes"] == spectral.refinement(t)["cell_sizes"]
    assert spectral.drift(s, t)["distance"] == pytest.approx(0.0, abs=1e-9)


def test_a_known_structural_break_is_found_and_measured():
    barbell = sparse.from_edges(12, clique(6) + clique(6, offset=6) + [(5, 6)])
    cut = spectral.weakest_cut(barbell)
    assert sorted(cut["sides"]) == [6, 6] and cut["crossing"] == [{"from": 5, "to": 6, "predicate": "dependsOn"}] and not cut["exact"]
    shape = spectral.topology(barbell)
    assert shape["bridges"] == [[5, 6]] and shape["cut_nodes"] == [5, 6] and shape["components"] == 1 and shape["independent_cycles"] == 20
    joined, broken = spectral.spectrum(barbell, k=4), spectral.spectrum(sparse.from_edges(12, clique(6) + clique(6, offset=6)), k=4)
    assert 0 < joined["algebraic_connectivity"] < 0.1 and broken["zero_eigenvalues"] == 2
    moved = spectral.drift(barbell, sparse.from_edges(12, clique(6) + clique(6, offset=6)), k=4)
    assert moved["distance"] > 0.01 and (moved["components_before"], moved["components_after"]) == (1, 2)
    two = spectral.clusters(barbell, k=2)
    assert two["sizes"] == [6, 6] and len(set(two["labels"][:6])) == 1 and len(set(two["labels"][6:])) == 1 and two["labels"][0] != two["labels"][6]
    again = spectral.clusters(barbell, k=2, seed=5)["labels"]
    assert [x == again[0] for x in again] == [x == two["labels"][0] for x in two["labels"]]      # same grouping, whatever the label numbers
    with pytest.raises(ValueError, match="different tenants"):
        spectral.drift(barbell, sparse.from_edges(12, clique(12), tenant_id="other"))


def test_cycle_rank_and_bridges_on_known_graphs():
    tree = spectral.topology(path(8))
    assert (tree["independent_cycles"], tree["bridge_count"], tree["cut_node_count"]) == (0, 7, 6)
    ring = spectral.topology(sparse.from_edges(8, cycle(8)))
    assert (ring["independent_cycles"], ring["bridge_count"], ring["cut_node_count"]) == (1, 0, 0)
    assert spectral.topology(sparse.from_edges(5, clique(5)))["independent_cycles"] == 10 - 5 + 1
    big = sparse.synthetic(spectral.TOPOLOGY_MAX_NODES + 10_000, seed=1)
    out = spectral.topology(big)
    assert out["bridges"] is None and "not offered" in out["unsupported"] and out["components"] >= 1 and out["exact"]


def test_typed_symmetry_exact_orbits_and_the_refinement_upper_bound():
    star = sparse.from_edges(7, [(0, i) for i in range(1, 7)], classes=["Service"] + ["Pod"] * 3 + ["Database"] * 3)
    exact = spectral.orbits(star)
    assert exact["orbit_sizes"] == [3, 3, 1] and exact["automorphisms"] == 36 and exact["is_orbit_partition"]
    assert spectral.refinement(star)["cell_sizes"] == [3, 3, 1]
    plain = sparse.from_edges(7, [(0, i) for i in range(1, 7)])
    assert spectral.orbits(plain)["orbit_sizes"] == [6, 1] and spectral.orbits(plain)["automorphisms"] == 720
    typed = sparse.from_edges(7, [(0, i, "dependsOn" if i < 4 else "ownedBy") for i in range(1, 7)])
    assert spectral.orbits(typed)["orbit_sizes"] == [3, 3, 1]                                    # relationship types break the symmetry too
    directed = sparse.from_edges(3, [(0, 1), (1, 2), (2, 0)])
    assert spectral.orbits(directed)["automorphisms"] == 3 and spectral.orbits(sparse.from_edges(3, [(0, 1), (1, 2), (0, 2)]))["automorphisms"] == 1
    # one ring of six and two rings of three: every node has the same typed degree, so refinement cannot tell them apart; the orbits can
    rings = sparse.from_edges(12, cycle(6) + cycle(3, offset=6) + cycle(3, offset=9))
    coarse, fine = spectral.refinement(rings), spectral.orbits(rings)
    assert coarse["cells"] == 1 and coarse["is_orbit_partition"] is False and "upper bound" in coarse["kind"]
    assert fine["orbit_sizes"] == [6, 6] and fine["orbits"] > coarse["cells"]
    with pytest.raises(Unsupported, match="refinement"):
        spectral.orbits(sparse.synthetic(200))
    with pytest.raises(Unsupported, match="automorphisms"):
        spectral.orbits(sparse.from_edges(10, []))                                               # 10! relabellings of ten unconnected nodes
    with pytest.raises(Unsupported):
        spectral.refinement(sparse.synthetic(spectral.REFINEMENT_MAX_NODES + 5_000))


def test_refinement_on_a_generated_estate_groups_like_wired_nodes():
    s = sparse.synthetic(2_000, seed=4)
    out = spectral.refinement(s)
    assert out["cells"] > 9 and out["largest_cell"] > 1 and len(out["cell_of"]) == s.n and out["exact"]
    cell = out["cell_of"]
    assert all(s.cls[i] == s.cls[j] for i, j in zip(range(0, s.n - 1), range(1, s.n), strict=True) if cell[i] == cell[j])    # a cell never mixes classes


def test_signal_smoothness_separates_agreeing_and_alternating_signals():
    line = path(10)
    flat = spectral.signal_smoothness(line, [3.0] * 10)
    ramp = spectral.signal_smoothness(line, list(range(10)))
    zigzag = spectral.signal_smoothness(line, [1.0, -1.0] * 5)
    assert flat["rayleigh_quotient"] == 0.0 and flat["total_variation"] == 0.0
    assert ramp["total_variation"] == pytest.approx(9.0) and zigzag["total_variation"] == pytest.approx(36.0)
    assert ramp["rayleigh_quotient"] < zigzag["rayleigh_quotient"] <= 4.0 + 1e-9                  # bounded by the largest eigenvalue of a path's Laplacian
    for bad in ([1.0] * 9, [float("nan")] * 10):
        with pytest.raises(ValueError):
            spectral.signal_smoothness(line, bad)


def test_communities_find_two_cliques_joined_by_one_edge_and_cover_every_piece():
    # two six-node cliques joined by 5-6, and a lone node 12
    edges = clique(6) + clique(6, offset=6) + [(5, 6)]
    snapshot = sparse.from_edges(13, edges)
    out = spectral.communities(snapshot)
    assert out["communities"] == 3 and out["sizes"] == [6, 6, 1] and out["single_node_communities"] == 1 and not out["exact"]
    labels = out["labels"]
    assert len(set(labels[:6])) == 1 and len(set(labels[6:12])) == 1 and len({labels[0], labels[6], labels[12]}) == 3
    assert (out["joined_pairs"], out["pairs_between_communities"]) == (31, 1) and 0.45 < out["modularity"] < 0.5      # 2 * (15/31 - (31/62)^2) = 0.4677
    again = spectral.communities(snapshot, seed=7)["labels"]
    assert [x == again[0] for x in again] == [x == labels[0] for x in labels]                  # same grouping under another seed, here
    assert "dropped" in out["direction"] and "not a team" in out["meaning"] and out["ranking"][0]["nodes"] == 6
    reversed_edges = sparse.from_edges(13, [(e[1], e[0], *e[2:]) for e in edges])
    assert spectral.communities(reversed_edges)["sizes"] == [6, 6, 1]                          # direction is dropped, and the answer says so
    with pytest.raises(Unsupported, match="nothing to group"):
        spectral.communities(snapshot, layers=["iam"])
