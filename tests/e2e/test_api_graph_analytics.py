"""Bounded graph analytics over HTTP: the caller's tenant only, budgets enforced by the server."""
from tests.conftest import Ids, auth

ANALYST, RIVAL = auth("demo-freight-analyst"), auth("demo-rival-analyst")


def ask(api, headers=ANALYST, **body):
    return api.post("/v1/graph/analytics", json=body, headers=headers)


def test_queries_answer_for_the_callers_graph_and_say_how_exact_they_are(api):
    ids = Ids()
    summary = ask(api, query="summary").json()
    assert summary["node_count"] > 50 and summary["exact"] and "service" in summary["edges_by_layer"] and summary["tenant"] == "demo-freight"
    relies = ask(api, query="reach", node=ids.booking, layers=["service"]).json()
    assert relies["exact"] and relies["count"] >= 1 and relies["count"] == len(relies["nodes"]) and relies["cached"] is False
    assert ask(api, query="reach", node=ids.booking, layers=["service"]).json()["cached"] is True
    path = ask(api, query="shortest_path", node=ids.booking, target=relies["nodes"][-1], layers=["service"]).json()
    assert path["found"] and path["path"][0] == ids.booking and path["hops"] == len(path["path"]) - 1
    assert ask(api, query="components").json()["components"] >= 1
    ranking = ask(api, query="dependents_ranking", top=3).json()["ranking"]
    assert 1 <= len(ranking) <= 3 and ranking == sorted(ranking, key=lambda r: -r["direct_dependents"])
    assert ask(api, query="bottlenecks").json()["method"] == "exact"
    cut = ask(api, query="reach", node=ids.booking, direction="both", max_nodes=3).json()
    assert cut["truncated"] and not cut["exact"] and cut["count"] == 3
    page = ask(api, query="reach", node=ids.booking, direction="both", limit=2, offset=1).json()
    whole = ask(api, query="reach", node=ids.booking, direction="both").json()
    assert page["nodes"] == whole["nodes"][1:3] and page["count"] == whole["count"]
    earlier = ask(api, query="summary", valid_at="2026-01-01T08:10:00Z").json()
    assert earlier["snapshot"] != summary["snapshot"]


def test_another_tenants_nodes_are_not_found_and_bad_requests_are_refused(api):
    ids = Ids()
    assert ask(api, RIVAL, query="reach", node=ids.booking).status_code == 404
    assert ask(api, RIVAL, query="summary").json()["snapshot"] != ask(api, query="summary").json()["snapshot"]
    assert api.post("/v1/graph/analytics", json={"query": "summary"}).status_code == 401
    for bad in ({"query": "reach"}, {"query": "shortest_path", "node": ids.booking}, {"query": "pagerank"}, {"query": "reach", "node": ids.booking, "layers": ["all"]},
                {"query": "reach", "node": ids.booking, "max_nodes": 10**9}, {"query": "reach", "node": ids.booking, "max_seconds": 600},
                {"query": "summary", "tenant": "demo-rival"}):
        assert ask(api, **bad).status_code == 422, bad
    assert ask(api, query="reach", node="r_nothing").status_code == 404


def test_spectral_topology_and_symmetry_queries_name_their_operator_and_their_meaning(api):
    spectrum = ask(api, query="spectrum", k=6).json()
    assert spectrum["exact"] and "symmetrized" in spectrum["operator"] and spectrum["zero_eigenvalues"] == min(6, spectrum["components"])
    assert spectrum["eigenvalues"] == sorted(spectrum["eigenvalues"]) and "Not a measure of operational risk" in spectrum["meaning"]
    shape = ask(api, query="topology").json()
    assert shape["components"] == spectrum["components"] and shape["independent_cycles"] >= 0 and isinstance(shape["bridges"], list)
    cut = ask(api, query="weakest_cut").json()
    assert not cut["exact"] and sum(cut["sides"]) == spectrum["largest_component_nodes"] and cut["crossing_statements"] >= 1
    assert sum(ask(api, query="clusters", k=3).json()["sizes"]) == spectrum["largest_component_nodes"]
    symmetry = ask(api, query="symmetry").json()
    assert symmetry["is_orbit_partition"] is False and sum(symmetry["cell_sizes"]) == ask(api, query="summary").json()["node_count"]
    orbits = ask(api, query="orbits")
    assert orbits.status_code == 422 and "refinement" in orbits.json()["detail"]                # the demo graph is past the exact-orbit limit, and says so
    assert ask(api, query="clusters", k=2, layers=["iam"]).status_code == 422                   # nothing to cluster on that layer
    assert ask(api, RIVAL, query="spectrum").json()["snapshot"] != spectrum["snapshot"]


def test_failure_domains_are_the_callers_own_and_claim_no_prediction(api):
    out = ask(api, query="failure_domains").json()
    assert out["query"] == "failure_domains" and out["exact"] and out["domains"] == len(out["ranking"]) == 4
    assert {r["class"] for r in out["ranking"]} == {"Region", "Zone"} and out["nodes_without_recorded_placement"] == 88
    assert out["ranking"][0]["placed"] == 12 and out["ranking"][0]["relying_from_outside"] == 6
    assert "Not a prediction" in out["meaning"]
    own = {r["id"] for r in api.get("/v1/resources", params={"limit": 200}, headers=ANALYST).json()["items"]}
    assert all(r["domain"] in own and set(r["relying_examples"]) <= own for r in out["ranking"])
    rival = ask(api, RIVAL, query="failure_domains").json()
    assert not {r["domain"] for r in rival["ranking"]} & own


def test_redundancy_lists_the_callers_sets_of_copies_and_claims_no_resilience(api):
    out = ask(api, query="redundancy").json()
    assert out["query"] == "redundancy" and out["exact"] and out["sets"] == len(out["ranking"]) == 5 and out["single_copy"] == 0
    first = out["ranking"][0]
    assert (first["class"], first["by"], first["copies"], first["concern"]) == ("DatabaseInstance", "replicatesTo", 3, "all_copies_share_one_placement")   # the demo database and both replicas are in one region
    assert {r["class"] for r in out["ranking"]} == {"DatabaseInstance", "ReplicaSet", "Cluster"} and "not thereby resilient" in out["meaning"]
    own = {r["id"] for r in api.get("/v1/resources", params={"limit": 200}, headers=ANALYST).json()["items"]}
    assert all(r["group"] in own for r in out["ranking"])
    assert not {r["group"] for r in ask(api, RIVAL, query="redundancy").json()["ranking"]} & own


def test_communities_cover_the_callers_graph_only_and_say_they_are_a_heuristic(api):
    out = ask(api, query="communities").json()
    assert out["query"] == "communities" and out["exact"] is False and sum(out["sizes"]) == len(out["labels"]) and "Louvain" in out["method"]
    assert out["communities"] == len(out["sizes"]) > 1 and 0 < out["modularity"] < 1 and out["pairs_between_communities"] < out["joined_pairs"]
    own = {r["id"] for r in api.get("/v1/resources", params={"limit": 200}, headers=ANALYST).json()["items"]}
    assert all(set(r["examples"]) <= own for r in out["ranking"]) and "not a team" in out["meaning"]
    assert not {e for r in ask(api, RIVAL, query="communities").json()["ranking"] for e in r["examples"]} & own
    assert ask(api, query="communities", layers=["iam"]).status_code == 422
