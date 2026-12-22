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


def test_cq2_capabilities_and_when_the_owner_was_learned_agree(api, demo):
    view, graph = _rdf(demo)
    rows = select(graph, packaged_query("cq02-capability-and-owner"), {"serviceName": "Booking API"})
    answer = _answer(api, 2)
    assert sorted({view.label(_local(r["capability"])) for r in rows}) == sorted(answer["capabilities"])
    assert {view.label(_local(r["owner"])) for r in rows} == {answer["owner"]}
    learned = {r["ownerRecordedAt"].isoformat()[:19] for r in rows}
    assert learned == {answer["learned_at"][:19]} and {r["ownerValidFrom"].isoformat()[:19] for r in rows} == {answer["owner_effective_from"][:19]}


def test_cq4_missing_owner_and_explicitly_unassigned_are_told_apart_the_same_way(api, demo):
    _, graph = _rdf(demo)
    rows = {_local(r["service"]): r["status"] for r in select(graph, packaged_query("cq04-owner-evidence"))}
    answer = _answer(api, 4)
    assert {k for k, v in rows.items() if v == "explicitly-unassigned"} == {x["id"] for x in answer["explicitly_unassigned"]} != set()
    assert {k for k, v in rows.items() if v != "explicitly-unassigned"} == {x["id"] for x in answer["no_owner_record"]} != set()
    assert set(rows.values()) == {"explicitly-unassigned", "unknown-coverage-incomplete"}        # no source declares ownership complete


def test_cq6_group_members_and_failure_domains_agree(api, demo):
    view, graph = _rdf(demo)
    rows = select(graph, packaged_query("cq06-redundancy-groups"))
    answer = _answer(api, 6)
    sparql = {(view.label(_local(r["consumer"])), view.label(_local(r["group"])), _local(r["mode"]).upper(), view.label(_local(r["member"]))) for r in rows}
    sql = {(g["consumer"], g["group"], g["mode"], m["label"]) for g in answer for m in g["members"]}
    assert sparql == sql and len(sql) == 2


def test_cq9_inferred_edges_and_their_premise_sources_agree(api, demo):
    during = GraphView(demo.db, A, T("10:10"), NOW)                     # the inferred edge is valid only for its trace window
    rows = select(to_rdf(during) + load_vocabulary(), packaged_query("cq09-inferred-edges-by-source"))
    answer = _answer(api, 9)
    sparql = {(_local(r["inferred"]), _local(r["premise"]), r["premiseSource"]) for r in rows}
    sql = {(e["assertion_id"], p, answer["source"]) for e in answer["would_disappear"] for p in e["premises"]}
    assert sparql == sql and len(sql) == 1
    assert select(_rdf(demo)[1], packaged_query("cq09-inferred-edges-by-source")) == []          # and it is gone from the slice after the window


def test_cq12_restore_tests_and_untested_backups_agree(api, demo):
    view, graph = _rdf(demo)
    rows = select(graph, packaged_query("cq12-restore-tests"))
    tested = {(view.label(_local(r["target"])), r["outcome"], r["testedAt"].isoformat()[:19]) for r in rows if r["test"]}
    untested = {view.label(_local(r["target"])) for r in rows if r["backup"]}
    targets = _answer(api, 12)["targets"]
    assert tested == {(t["target"], x["outcome"], x["at"][:19]) for t in targets for x in t["restore_tests"]} and len(tested) == 2
    assert untested == {t["target"] for t in targets if t["backups"] and not t["restore_tests"]} != set()
