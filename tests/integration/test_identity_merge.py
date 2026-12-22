"""Recorded merge decisions are applied by the point-in-time view, are bitemporal, reversible, and never rewrite history."""
import pytest

from aci.api import service
from aci.graph.view import GraphView
from aci.ingestion.pipeline import IngestContext
from conftest import Ids, T

A, B = "demo-freight", "demo-rival"


@pytest.fixture()
def world(loader):
    loader.run()
    return loader


def counts(db):
    return {t: db.scalar(f"SELECT COUNT(*) FROM {t}") for t in ("events", "assertions", "projection_edges")}


def test_merge_is_applied_from_its_valid_and_recorded_time_and_keeps_history(world):
    db, ids, ctx = world.db, Ids(), IngestContext(A, "steward")
    before_store = counts(db)
    plain = GraphView(db, A, T("10:40"))
    a_out, b_out = len(plain.out_edges(ids.replica_a)), len(plain.out_edges(ids.replica_b))
    b_in = len(plain.in_edges(ids.replica_b))
    between = sum(1 for e in plain.edges if {e["subject_id"], e["object_id"]} == {ids.replica_a, ids.replica_b})
    world.clock.set(T("10:41"))
    world.pipeline.record_identity_decision(ctx, decision="merge", subject_id=ids.replica_a, other_id=ids.replica_b,
                                            rationale="same instance reported by two inventories", valid_from=T("10:00"))
    assert counts(db) == before_store                                   # nothing in the history was rewritten

    merged = GraphView(db, A, T("10:40"), T("10:41"))
    assert ids.replica_b not in merged.nodes and merged.nodes[ids.replica_a].merged_ids == [ids.replica_b]
    assert merged.canonical(ids.replica_b) == ids.replica_a
    assert len(merged.nodes) == len(plain.nodes) - 1
    assert len(merged.out_edges(ids.replica_a)) == a_out + b_out - between
    assert not any(e["subject_id"] == e["object_id"] for e in merged.edges)
    moved = [e for e in merged.in_edges(ids.replica_a) if e.get("merged_from")]
    assert len(moved) >= b_in - between and all(e["merged_from"].get("object_id") == ids.replica_b for e in moved if "object_id" in e["merged_from"])
    assert merged.nodes[ids.replica_a].attrs["display_name"] == plain.nodes[ids.replica_a].attrs["display_name"]   # survivor's attributes win
    assert {s["assertion_id"] for s in plain.nodes[ids.replica_b].sources} <= {s["assertion_id"] for s in merged.nodes[ids.replica_a].sources}

    # the two clocks are independent: not yet known at 10:40, not yet effective at 09:30
    assert ids.replica_b in GraphView(db, A, T("10:40"), T("10:40")).nodes
    assert ids.replica_b in GraphView(db, A, T("09:30"), T("10:41")).nodes

    detail = service.resource_detail(db, A, ids.replica_b, T("10:40"), T("10:41"))
    assert detail["merged"] == {"requested": ids.replica_b, "resolved_to": ids.replica_a, "members": [ids.replica_a, ids.replica_b]}
    assert detail["resource"]["id"] == ids.replica_a and detail["resource"]["merged_ids"] == [ids.replica_b]
    assert {h["subject"] for h in detail["history"] if h["kind"] == "state"} == {ids.replica_a, ids.replica_b}
    assert "merged" not in service.resource_detail(db, A, ids.replica_b, T("10:40"), T("10:40"))


def test_reversal_restores_both_records(world):
    db, ids, ctx = world.db, Ids(), IngestContext(A, "steward")
    world.clock.set(T("10:41"))
    merge_id = world.pipeline.record_identity_decision(ctx, decision="merge", subject_id=ids.replica_a, other_id=ids.replica_b,
                                                       rationale="looked the same", valid_from=T("10:00"))
    world.clock.set(T("10:45"))
    world.pipeline.record_identity_decision(ctx, decision="reverse", subject_id=ids.replica_a, reverses=merge_id,
                                            rationale="they are two replicas", valid_from=T("10:00"))
    assert ids.replica_b not in GraphView(db, A, T("10:40"), T("10:42")).nodes       # what we believed at 10:42 is preserved
    after = GraphView(db, A, T("10:40"), T("10:46"))
    plain = GraphView(db, A, T("10:40"), T("10:40"))
    assert set(after.nodes) == set(plain.nodes) and len(after.edges) == len(plain.edges) and after.merged_into == {}


def test_chained_merges_resolve_to_one_survivor(world):
    db, ids, ctx = world.db, Ids(), IngestContext(A, "steward")
    world.clock.set(T("10:41"))
    world.pipeline.record_identity_decision(ctx, decision="merge", subject_id=ids.replica_a, other_id=ids.replica_b, rationale="x", valid_from=T("10:00"))
    world.pipeline.record_identity_decision(ctx, decision="merge", subject_id=ids.orders, other_id=ids.replica_a, rationale="y", valid_from=T("10:00"))
    view = GraphView(db, A, T("10:40"), T("10:41"))
    assert view.merged_into == {ids.replica_a: ids.orders, ids.replica_b: ids.orders}
    assert sorted(view.nodes[ids.orders].merged_ids) == sorted([ids.replica_a, ids.replica_b])


def test_invalid_decisions_are_refused_and_other_tenants_are_unaffected(world):
    db, ids, ctx = world.db, Ids(), IngestContext(A, "steward")
    rival = Ids(B, "222222222222/us-east-1")
    with pytest.raises(ValueError):
        world.pipeline.record_identity_decision(ctx, decision="merge", subject_id=ids.replica_a, rationale="no other")
    with pytest.raises(ValueError):
        world.pipeline.record_identity_decision(ctx, decision="merge", subject_id=ids.replica_a, other_id=ids.replica_a, rationale="self")
    with pytest.raises(ValueError):
        world.pipeline.record_identity_decision(ctx, decision="reverse", subject_id=ids.replica_a, reverses=9999, rationale="nothing")
    world.clock.set(T("10:41"))
    mine = world.pipeline.record_identity_decision(ctx, decision="merge", subject_id=ids.replica_a, other_id=ids.replica_b,
                                                   rationale="x", valid_from=T("10:00"))
    with pytest.raises(ValueError):                                         # another tenant cannot reverse it
        world.pipeline.record_identity_decision(IngestContext(B, "t"), decision="reverse", subject_id=rival.bastion, reverses=mine, rationale="x")
    before = GraphView(db, B, T("10:40"), T("10:40"))
    after = GraphView(db, B, T("10:40"), T("10:41"))
    assert set(before.nodes) == set(after.nodes) and after.merged_into == {}


def test_rdf_slice_follows_the_merged_view_and_stays_valid(world):
    from aci.graph.rdf import ID, to_rdf
    from ucio.validation import validate_graph
    db, ids, ctx = world.db, Ids(), IngestContext(A, "steward")
    world.clock.set(T("10:41"))
    world.pipeline.record_identity_decision(ctx, decision="merge", subject_id=ids.replica_a, other_id=ids.replica_b,
                                            rationale="same instance", valid_from=T("10:00"))
    g = to_rdf(GraphView(db, A, T("10:40"), T("10:41")))
    assert (ID[ids.replica_b], None, None) not in g and (None, None, ID[ids.replica_b]) not in g
    assert (ID[ids.replica_a], None, None) in g
    report = validate_graph(g)
    assert report.conforms, report
    assert (ID[ids.replica_b], None, None) in to_rdf(GraphView(db, A, T("10:40"), T("10:40")))



def test_api_neighbourhood_and_impact_follow_a_merge(world):
    from fastapi.testclient import TestClient

    from aci.api.app import create_app
    ids = Ids()
    world.clock.set(T("10:39"))
    world.pipeline.record_identity_decision(IngestContext(A, "steward"), decision="merge", subject_id=ids.replica_a, other_id=ids.replica_b,
                                            rationale="same instance reported twice", valid_from=T("10:00"))
    world.clock.set(T("10:40"))
    client = TestClient(create_app(db=world.db, clock=world.clock))
    auth = {"Authorization": "Bearer demo-freight-analyst"}
    survivor = client.get("/v1/graph/neighborhood", params={"center": ids.replica_a}, headers=auth).json()
    absorbed = client.get("/v1/graph/neighborhood", params={"center": ids.replica_b}, headers=auth).json()
    assert absorbed["center"] == ids.replica_a and absorbed["requested"] == ids.replica_b and "requested" not in survivor
    assert absorbed["nodes"] == survivor["nodes"] and absorbed["nodes"] and absorbed["edges"] == survivor["edges"]
    impact = client.get("/v1/graph/impact", params={"unavailable": [ids.replica_b, ids.replica_a]}, headers=auth)
    assert impact.status_code == 200 and [u["id"] for u in impact.json()["unavailable"]] == [ids.replica_a]
