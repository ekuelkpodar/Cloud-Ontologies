"""The packaged SPARQL queries, run on the tenant's RDF projection, agree with the answers the API computes from the
SQL read model. Both are projections of the same stored claims; this is the check that they say the same thing."""

from aci.graph.rdf import to_rdf
from aci.graph.view import GraphView
from tests.conftest import A, B, T, auth
from ucio.query import packaged_query, select
from ucio.vocab import load_vocabulary

NOW = T("10:40")


def _rdf(demo, tenant=A):
    view = GraphView(demo.db, tenant, NOW)
    return view, to_rdf(view) + load_vocabulary()


def _local(iri):
    return iri.rsplit("/", 1)[-1] if iri else None


def _answer(api, number, token="demo-freight-analyst", **params):
    out = api.get(f"/v1/questions/{number}", params=params, headers=auth(token))
    assert out.status_code == 200, out.text
    return out.json()["answer"]


def test_cq1_virtual_machines_agree_and_stay_inside_the_tenant(api, demo):
    for tenant, token in ((A, "demo-freight-analyst"), (B, "demo-rival-analyst")):
        _, graph = _rdf(demo, tenant)
        sparql = {(row["resourceId"], _local(row["provider"]), row["nativeKind"]) for row in select(graph, packaged_query("cq01-tenant-virtual-machines"))}
        sql = {(vm["id"], vm["provider"], vm["native_kind"]) for vm in _answer(api, 1, token)["virtual_machines"]}
        assert sparql == sql and sparql
    mine = {vm["id"] for vm in _answer(api, 1)["virtual_machines"]}
    theirs = {vm["id"] for vm in _answer(api, 1, "demo-rival-analyst")["virtual_machines"]}
    assert not mine & theirs


def test_cq3_declared_consumers_of_the_database_agree(api, demo):
    view, graph = _rdf(demo)
    rows = select(graph, packaged_query("cq03-database-usage"), {"databaseName": "orders-db"})
    sparql = sorted((view.label(_local(r["workload"])), _local(r["strength"]).lower()) for r in rows if r["basis"] == "declared-requirement")
    sql = sorted((consumer, strength) for consumer, strength, _, _ in _answer(api, 3)["declared_consumers"])
    assert sparql == sql and len(sql) == 3
    assert [r for r in rows if r["basis"] == "observed-call"] == [] == _answer(api, 3)["observed_callers"]   # none in this window, on both sides


def test_cq5_soft_dependency_and_fallback_agree(api, demo):
    view, graph = _rdf(demo)
    rows = select(graph, packaged_query("cq05-soft-dependency-fallback"), {"consumerName": "Booking API"})
    sparql = {(_local(r["provider"]), view.label(_local(r["fallback"])) if r["fallback"] else None, r["capacityCondition"]) for r in rows if r["fallback"]}
    sql = {(a["id"], a["fallback"], a["capacity_condition"]) for a in _answer(api, 5)}
    assert sparql == sql and len(sql) == 1


def test_cq13_assessments_evidence_and_review_status_agree(api, demo):
    _, graph = _rdf(demo)
    rows = select(graph, packaged_query("cq13-control-evidence"))
    sparql = {}
    for r in rows:
        entry = sparql.setdefault(_local(r["assessment"]), {"evidence": set(), "review": r["reviewStatus"]})
        if r["evidence"]:
            entry["evidence"].add(_local(r["evidence"]))
    sql = {a["assessment"]: {"evidence": {e["id"] for e in a["evidence"]}, "review": a["review_status"]} for a in _answer(api, 13)["assessments"]}
    assert sparql == sql and len(sql) == 2
