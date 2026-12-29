"""Failure scenarios over HTTP: on the caller's own graph or a supplied model, bounded, and changing nothing."""
from tests.conftest import Ids, auth

ANALYST, RIVAL = auth("demo-freight-analyst"), auth("demo-rival-analyst")
URL = "/v1/cascades/simulations"
SMALL = {"schema": "cascade-model/1", "nodes": [{"id": "web"}, {"id": "api"}, {"id": "db"}, {"id": "standby"}],
         "dependencies": [{"from": "web", "to": "api", "delay_s": 5}, {"from": "api", "to": "db", "delay_s": 10, "probability": 0.5}]}


def test_a_scenario_on_the_callers_graph_names_what_stops_and_how_the_model_was_derived(api):
    ids = Ids()
    events = api.get("/v1/ingest/health", headers=auth("demo-freight-operator")).json()
    out = api.post(URL, json={"scenario": {"shocks": [{"node": ids.orders}], "horizon_s": 600}, "criticality": True}, headers=ANALYST)
    assert out.status_code == 200, out.text
    body = out.json()
    assert body["executes_nothing"] is True and body["model"]["from"] == "graph" and body["model"]["tenant"] == "demo-freight" and body["model"]["derivation"]
    result = body["result"]
    assert result["conditional_on_scenario"] and not result["stochastic"] and result["runs"] == 1
    assert ids.orders in result["detail"]["impacted"] and ids.booking in result["detail"]["impacted"]       # the booking service declares that it needs the database
    path = result["detail"]["paths"][ids.booking]
    assert path[0]["node"] == ids.orders and path[0]["via"] == "shock" and path[-1]["node"] == ids.booking
    assert body["criticality"]["ranking"][0]["weighted_loss_s"] >= body["criticality"]["ranking"][-1]["weighted_loss_s"]
    assert api.get("/v1/ingest/health", headers=auth("demo-freight-operator")).json() == events             # nothing was written
    assert api.post(URL, json={"scenario": {"shocks": [{"node": ids.orders}]}}, headers=RIVAL).status_code == 422    # not a node of the rival's graph
    assert api.post(URL, json={"scenario": {"shocks": [{"node": ids.orders}]}}).status_code == 401


def test_a_supplied_model_with_interventions_and_what_is_refused(api):
    scenario = {"horizon_s": 1000, "mechanisms": ["reachability", "probabilistic"], "shocks": [{"node": "db", "at_s": 100}]}
    out = api.post(URL, json={"model": SMALL, "scenario": scenario, "seeds": 300,
                              "interventions": [{"type": "add_fallback", "from": "api", "primary": "db", "to": "standby", "quality": 0.9}]}, headers=ANALYST).json()
    assert out["model"] == {"from": "request", "nodes": 4, "groups": 0, "dependencies": 2, "unreviewed_inferred": 0}
    web = next(n for n in out["result"]["nodes"] if n["id"] == "web")
    assert out["result"]["stochastic"] and out["result"]["runs"] == 300 and 0.4 < web["impact_share"] < 0.6
    row = out["comparison"]["interventions"][0]
    assert out["comparison"]["paired_seeds"] and row["runs_worse"] == 0 and row["loss_change_s"]["interval"][1] < 0
    for bad in ({"model": SMALL, "scenario": {"shocks": []}}, {"model": SMALL, "scenario": {"shocks": [{"node": "db"}], "mechanisms": ["epidemic"]}},
                {"model": SMALL | {"schema": "other"}, "scenario": scenario}, {"model": SMALL, "scenario": scenario, "seeds": 100000},
                {"model": SMALL, "scenario": scenario, "interventions": [{"type": "delete_database"}]}, {"model": SMALL, "scenario": {"shocks": "all"}},
                {"model": SMALL | {"nodes": [{"id": "a", "weight": "heavy"}]}, "scenario": scenario}, {"model": SMALL, "scenario": scenario, "execute": True}):
        response = api.post(URL, json=bad, headers=ANALYST)
        assert response.status_code == 422, (bad, response.text[:200])
