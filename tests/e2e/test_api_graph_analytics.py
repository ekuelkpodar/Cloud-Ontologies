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
