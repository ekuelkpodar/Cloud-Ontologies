"""Lookup by alias (ADR 0008): candidates only, tenant-scoped, time-scoped, reversible, and invisible to the graph view."""
import pytest

from aci.graph import aliases
from aci.graph.view import GraphView
from aci.ingestion.pipeline import IngestContext
from conftest import Ids, T

A, B = "demo-freight", "demo-rival"


@pytest.fixture()
def world(loader):
    loader.run()
    return loader


def look(world, tenant=A, alias="payments/orders", kind="hostname", at="10:50", known=None):
    return aliases.lookup(world.db, tenant, alias_kind=kind, alias=alias, valid_at=T(at), known_at=T(known) if known else None)


def test_alias_returns_candidates_scoped_by_time_and_never_changes_the_view(world):
    ids, ctx = Ids(), IngestContext(A, "steward")
    before = GraphView(world.db, A, T("10:40")).nodes.keys()
    world.clock.set(T("10:41"))
    first = world.pipeline.record_identity_decision(ctx, decision="alias", subject_id=ids.orders, alias_kind="hostname",
                                                    alias="payments/orders", rationale="old DNS name", valid_from=T("09:00"))
    out = look(world)
    assert [c["resource_id"] for c in out["candidates"]] == [ids.orders] and not out["ambiguous"]
    assert out["candidates"][0]["present_at_valid_time"] and out["candidates"][0]["decision_id"] == first
    assert look(world, at="08:30", known="10:50")["candidates"] == []       # before the alias was valid
    assert look(world, at="10:30", known="10:40")["candidates"] == []       # before anyone recorded it
    assert look(world, kind="arn")["candidates"] == [] and look(world, alias="Payments/Orders")["candidates"] == []
    # the same name later pointed at another resource: both are returned, nothing is picked
    world.clock.set(T("10:45"))
    world.pipeline.record_identity_decision(ctx, decision="alias", subject_id=ids.replica_a, alias_kind="hostname",
                                            alias="payments/orders", rationale="name reused after failover")
    both = look(world)
    assert {c["resource_id"] for c in both["candidates"]} == {ids.orders, ids.replica_a} and both["ambiguous"] and both["distinct_resources"] == 2
    # a reversal withdraws one decision without deleting it
    world.clock.set(T("10:47"))
    world.pipeline.record_identity_decision(ctx, decision="reverse", subject_id=ids.orders, reverses=first, rationale="recorded in error")
    after = look(world)
    assert [c["resource_id"] for c in after["candidates"]] == [ids.replica_a] and after["withdrawn_decisions"] == 1
    assert look(world, at="10:46")["distinct_resources"] == 2               # as known before the reversal
    assert GraphView(world.db, A, T("10:50")).nodes.keys() == before        # aliases never alter the graph view
    assert "payments/orders" not in str(world.db.query("SELECT * FROM identity_decisions"))   # only a hash is stored


def test_alias_lookup_never_crosses_tenants_and_follows_merges(world):
    ids, ctx = Ids(), IngestContext(A, "steward")
    world.clock.set(T("10:41"))
    world.pipeline.record_identity_decision(ctx, decision="alias", subject_id=ids.replica_b, alias_kind="hostname", alias="payments/orders",
                                            rationale="r")
    assert look(world, tenant=B)["candidates"] == []
    world.pipeline.record_identity_decision(ctx, decision="merge", subject_id=ids.replica_a, other_id=ids.replica_b, rationale="same instance")
    assert [c["resource_id"] for c in look(world)["candidates"]] == [ids.replica_a]   # the absorbed record resolves to the survivor
    with pytest.raises(ValueError):
        look(world, alias="")
    with pytest.raises(ValueError):
        look(world, alias="x" * 600)
