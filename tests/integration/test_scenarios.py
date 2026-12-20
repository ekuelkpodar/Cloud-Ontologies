"""M4 — scenarios are copy-on-write forks of a snapshot and never touch observed state."""

from __future__ import annotations

import pytest

from aci.api import questions, service
from aci.twin import config as C
from aci.twin import scenario
from aci.twin.des import simulate
from tests.conftest import A, B, T

NOW = T("10:40")


@pytest.fixture()
def world(loader):
    loader.run()
    snap = service.create_snapshot(loader.db, A, name="before-burst", as_of=NOW, known_at=NOW, now=NOW)
    return loader.db, snap


def observed(db):
    return {t: db.scalar(f"SELECT COUNT(*) FROM {t}") for t in ("events", "assertions", "projection_edges", "outbox")}


def test_base_configuration_comes_from_graph_facts_with_evidence(world):
    db, snap = world
    sc = scenario.create(db, A, "analyst", name="base", now=NOW, snapshot_id=snap["snapshot_id"])
    inputs = sc["graph_inputs"]
    assert {k: v["value"] for k, v in inputs.items()} == {
        "api.ready_pods": 4, "workers.count": 2, "api.pool_size_per_pod": 8, "workers.pool_size_per_pod": 4,
        "database.connection_limit": 80, "database.reserved_connections": 8, "slo.accept_p95_ms": 200,
        "slo.confirmation_queue_age_s": 30, "api.min_replicas": 3, "api.max_replicas": 8, "api.max_step": 1}
    assert all(v["evidence"] for v in inputs.values()) and sc["missing_graph_inputs"] == []
    for assertion_id in inputs["database.connection_limit"]["evidence"]:
        assert service.assertion_detail(db, A, assertion_id)["assertion_id"] == assertion_id
        with pytest.raises(service.NotFound):
            service.assertion_detail(db, B, assertion_id)
    assert sc["connection_budget"]["max_api_pods"] == 8 and sc["writes_observed_state"] is False
    assert sc["target"]["spec_replicas"] == 4 and sc["target"]["resource_version"]


def test_scenarios_and_simulations_never_write_observed_state(world):
    db, snap = world
    before = observed(db)
    target = scenario.graph_facts(db, A, NOW, NOW)["target"]["deployment_id"]
    live = service.resource_detail(db, A, scenario.graph_facts(db, A, NOW, NOW)["target"]["deployment_id"], NOW, NOW)
    sc = scenario.create(db, A, "analyst", name="scale-out", now=NOW, snapshot_id=snap["snapshot_id"], overrides={"api.ready_pods": 8},
                         interventions=[{"at_s": 10, "kind": "cache_down"}])
    cfg = C.apply_overrides(sc["config"], {"workload.duration_s": 60, "workload.warmup_s": 5})
    simulate(cfg, seed=1, interventions=sc["interventions"])
    assert observed(db) == before
    assert service.resource_detail(db, A, target, NOW, NOW) == live


def test_forks_are_copy_on_write(world):
    db, snap = world
    parent = scenario.create(db, A, "analyst", name="parent", now=NOW, snapshot_id=snap["snapshot_id"], overrides={"cache.hit_rate": 0.5})
    child = scenario.create(db, A, "analyst", name="child", now=NOW, parent_id=parent["scenario_id"], overrides={"api.ready_pods": 6})
    sibling = scenario.create(db, A, "analyst", name="sibling", now=NOW, parent_id=parent["scenario_id"], overrides={"cache.hit_rate": 0.9})
    assert child["overrides"] == {"api.ready_pods": 6}                       # only the delta is stored
    assert (child["config"]["cache"]["hit_rate"], child["config"]["api"]["ready_pods"]) == (0.5, 6)
    assert child["effective_overrides"]["cache.hit_rate"]["set_in"] == parent["scenario_id"]
    again = scenario.resolve(db, A, parent["scenario_id"])
    assert again["config"] == parent["config"] and again["config"]["api"]["ready_pods"] == 4
    assert sibling["config"]["cache"]["hit_rate"] == 0.9 and scenario.resolve(db, A, child["scenario_id"])["config"]["cache"]["hit_rate"] == 0.5
    assert len({parent["config_digest"], child["config_digest"], sibling["config_digest"]}) == 3
    assert child["snapshot"]["snapshot_id"] == snap["snapshot_id"]


def test_scenario_stays_pinned_to_its_snapshot_when_new_facts_arrive(loader):
    loader.run(until=T("10:20"))
    early = service.create_snapshot(loader.db, A, name="early", as_of=T("10:20"), known_at=T("10:20"), now=T("10:20"))
    sc = scenario.create(loader.db, A, "analyst", name="pinned", now=T("10:20"), snapshot_id=early["snapshot_id"])
    loader.run()
    assert scenario.resolve(loader.db, A, sc["scenario_id"])["config"] == sc["config"]
    assert scenario.resolve(loader.db, A, sc["scenario_id"])["snapshot"]["known_at"].startswith("2026-01-01T10:20:00")


def test_invalid_scenarios_are_refused(world):
    db, snap = world
    for kwargs in ({"overrides": {"api.ready_pods": 10_000}}, {"overrides": {"tenant_id": 1}},
                   {"interventions": [{"at_s": 1, "kind": "exec", "value": "rm -rf"}]},
                   {"interventions": [{"at_s": 1, "kind": "cache_down", "note": "extra"}]}):
        with pytest.raises(C.ConfigError):
            scenario.create(db, A, "analyst", name="bad", now=NOW, snapshot_id=snap["snapshot_id"], **kwargs)
    with pytest.raises(C.ConfigError):
        scenario.create(db, A, "analyst", name="no-base", now=NOW)
    assert scenario.list_scenarios(db, A) == []


def test_scenarios_are_tenant_isolated(world):
    db, snap = world
    sc = scenario.create(db, A, "analyst", name="mine", now=NOW, snapshot_id=snap["snapshot_id"])
    assert scenario.list_scenarios(db, B) == []
    for call in (lambda: scenario.resolve(db, B, sc["scenario_id"]),
                 lambda: scenario.create(db, B, "rival", name="x", now=NOW, snapshot_id=snap["snapshot_id"]),
                 lambda: scenario.create(db, B, "rival", name="x", now=NOW, parent_id=sc["scenario_id"])):
        with pytest.raises(service.NotFound) as err:
            call()
        assert sc["scenario_id"] not in str(err.value) and A not in str(err.value)


def test_cq14_burst_effect_on_queue_age_and_p95(world):
    db, _ = world
    before = observed(db)
    out = questions.answer(db, A, 14, now=NOW, burst_seconds=120)
    est = out["answer"]["estimate"]
    assert est["no_burst"]["accept_slo_met"] and not est["burst"]["accept_slo_met"]
    assert est["burst"]["p95_ms"] > est["no_burst"]["p95_ms"]
    assert est["burst"]["fluid_max_api_backlog"] == pytest.approx(2000.0)    # bounded queue: (140 − 100) × 120 = 4,800 clipped at the limit
    assert out["answer"]["data_label"].startswith("synthetic") and out["evidence"] and observed(db) == before
