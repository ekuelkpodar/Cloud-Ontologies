"""M4 — reference invariants of the twin (brief §8.1). Every number here is a synthetic laboratory value."""

from __future__ import annotations

import copy
import json

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from aci.twin import config as C
from aci.twin.des import simulate
from aci.twin.fluid import fluid_backlog, run_fluid

REF = C.reference_config()


def short(overrides=None, rate=50.0, duration=240.0, warmup=30.0, **extra):
    base = {"workload.segments": [{"start_s": 0, "rate_rps": rate}], "workload.duration_s": duration, "workload.warmup_s": warmup}
    return C.apply_overrides(REF, base | (overrides or {}) | extra)


# ------------------------------------------------------------------------------------------- fluid
def test_four_pods_give_a_nominal_100_requests_per_second():
    assert C.pod_rate_rps(REF) == pytest.approx(25.0)
    assert REF["api"]["ready_pods"] * C.pod_rate_rps(REF) == pytest.approx(100.0)


def test_a_60_second_burst_of_140_adds_2400_requests_to_an_empty_unbounded_fluid_queue():
    assert fluid_backlog(140, 100, 60) == pytest.approx(2400.0)
    cfg = C.apply_overrides(REF, {"workload.segments": [{"start_s": 0, "rate_rps": 140}], "workload.duration_s": 60,
                                  "database.concurrent_queries": 512})   # "if no other limits bind"
    out = run_fluid(cfg, bounded=False)
    assert out["backlog"] == pytest.approx(2400.0)
    assert out["arrived"] == pytest.approx(out["served"] + out["backlog"] + out["rejected"])


def test_connection_budget_allows_nine_full_pools_and_refuses_ten():
    api_only = C.connection_budget(REF, api_pods=9, workers_known=False)
    assert (api_only.available, api_only.max_api_pods_api_only, api_only.within_budget) == (72, 9, True)
    assert not C.connection_budget(REF, api_pods=10, workers_known=False).within_budget
    # worker pools are accounted separately: 2 × 4 connections leave room for 8 API pods
    with_workers = C.connection_budget(REF, api_pods=9)
    assert with_workers.max_api_pods == 8 and not with_workers.within_budget
    assert any("72" in line for line in with_workers.explain())


def test_ten_pods_are_refused_by_the_simulator():
    with pytest.raises(C.ConfigError, match="connection budget"):
        simulate(C.apply_overrides(REF, {"api.ready_pods": 10}), seed=1)


def test_replicas_stop_helping_once_the_database_saturates():
    cfg = C.apply_overrides(REF, {"database.connection_limit": 1000, "workload.segments": [{"start_s": 0, "rate_rps": 400}],
                                  "workload.duration_s": 120})
    served = {pods: run_fluid(C.apply_overrides(cfg, {"api.ready_pods": pods}))["served"] for pods in (4, 6, 10, 12, 16)}
    assert served[4] < served[6]
    assert served[10] == pytest.approx(served[12]) == pytest.approx(served[16])
    assert served[16] / 120 == pytest.approx(C.database_rate_rps(cfg), rel=1e-6)


def test_replicas_do_not_fix_a_saturated_confirmation_queue():
    slow = {"workers.rate_per_worker_rps": 60.0}     # 120 confirmations/s against a 140 requests/s burst
    ages = {pods: run_fluid(C.apply_overrides(REF, slow | {"api.ready_pods": pods}))["max_confirmation_age_s"] for pods in (6, 8)}
    assert ages[6] > REF["slo"]["confirmation_queue_age_s"] and ages[8] >= ages[6]


# -------------------------------------------------------------------------------- discrete events
def test_same_seed_same_result_and_other_seed_differs():
    a, b, other = simulate(short(), seed=7), simulate(short(), seed=7), simulate(short(), seed=8)
    assert a == b
    assert a["metrics"]["latency_ms"] != other["metrics"]["latency_ms"]


def test_requests_are_conserved_under_overload_with_bounded_retries():
    cfg = short({"api.queue_limit": 50, "retries.max_retries": 2, "retries.probability": 1.0}, rate=160.0)
    out = simulate(cfg, seed=3)
    c = out["counters"]
    assert out["conservation"]["holds"] and out["conservation"]["confirmation_holds"]
    assert c["rejected"] + c["timed_out"] > 0 and c["retries"] > 0
    assert c["retries"] <= 2 * c["arrivals"]          # retries are counted separately and are bounded per request
    assert c["attempts"] == c["arrivals"] + c["retries"]


def test_zero_arrivals_produce_no_latency_observations():
    out = simulate(short(rate=0.0), seed=1)
    m = out["metrics"]
    assert out["counters"]["arrivals"] == 0 and m["latency_ms"] == {"p50": None, "p95": None, "p99": None, "samples": 0}
    assert m["failed_request_fraction"] is None and all(s["p95_ms"] is None for s in out["series"])


def test_cache_outage_falls_back_to_the_database_and_raises_its_load():
    cfg = short(duration=400.0)
    base = simulate(cfg, seed=1)
    down = simulate(cfg, seed=1, interventions=[{"at_s": 0, "kind": "cache_down"}])
    assert down["metrics"]["accept_slo_met"], "the soft dependency must not stop bookings at quiet demand"
    assert down["metrics"]["failed_request_fraction"] == 0
    assert down["metrics"]["latency_ms"]["p50"] > base["metrics"]["latency_ms"]["p50"]
    assert sum(s["db_in_use"] for s in down["series"]) > sum(s["db_in_use"] for s in base["series"])
    # recomputed database capacity: every request now reads the database
    assert C.database_rate_rps(cfg, hit_rate=0.0) < C.database_rate_rps(cfg) and C.database_rate_rps(cfg, hit_rate=0.0) == pytest.approx(10 / 0.066)


def test_cache_outage_during_the_burst_is_capacity_conditional():
    cfg = C.apply_overrides(REF, {"api.ready_pods": 8})
    assert simulate(cfg, seed=1)["metrics"]["accept_slo_met"]
    down = simulate(cfg, seed=1, interventions=[{"at_s": 0, "kind": "cache_down"}])
    assert not down["metrics"]["accept_slo_met"]     # 140 requests/s is too close to the ~152 requests/s the database can absorb without the cache
    assert down["conservation"]["holds"]


def test_queue_outage_separates_accepting_from_confirming():
    out = simulate(short(duration=400.0), seed=1, interventions=[{"at_s": 100, "kind": "queue_down"}, {"at_s": 200, "kind": "queue_up"}])
    m = out["metrics"]
    assert m["accept_slo_met"] and not m["confirmation_slo_met"]
    assert out["counters"]["unpublished"] > 0 and out["conservation"]["confirmation_holds"]


def test_database_outage_fails_requests_instead_of_hanging():
    out = simulate(short(), seed=1, interventions=[{"at_s": 60, "kind": "database_down"}, {"at_s": 120, "kind": "database_up"}])
    assert out["counters"]["failed_dependency"] > 0 and not out["metrics"]["accept_slo_met"] and out["conservation"]["holds"]


def test_readiness_delay_applies_to_scale_ups():
    out = simulate(short(), seed=1, interventions=[{"at_s": 60, "kind": "set_replicas", "value": 5}])
    ready = {s["t"]: s["ready_pods"] for s in out["series"]}
    assert ready[75.0] == 4 and ready[105.0] == 5      # requested at 60 s, ready 30 s later
    assert out["scale_log"] == [{"t": 60.0, "from": 4, "to": 5, "source": "intervention"}]


def test_scale_steps_and_bounds_are_enforced():
    out = simulate(short(), seed=1, interventions=[{"at_s": 30, "kind": "set_replicas", "value": 50}])
    assert out["scale_log"][0]["to"] == 5            # max_step 1
    out = simulate(short({"api.ready_pods": 8}), seed=1, interventions=[{"at_s": 30, "kind": "set_replicas", "value": 9}])
    assert out["scale_log"] == []                    # maximum 8 (and the connection budget) hold


def test_outside_calibrated_range_is_reported():
    out = simulate(short(rate=400.0, duration=60.0, warmup=10.0), seed=1)
    assert out["outside_calibrated_range"] and "outside" in out["outside_calibrated_range"][0]
    assert simulate(short(), seed=1)["outside_calibrated_range"] == []


def test_overrides_are_copy_on_write_and_validated():
    before = copy.deepcopy(REF)
    changed = C.apply_overrides(REF, {"cache.hit_rate": 0.5})
    assert REF == before and changed["cache"]["hit_rate"] == 0.5 and C.digest(changed) != C.digest(REF)
    for bad in ({"api.ready_pods": -1}, {"nope.key": 1}, {"cache.hit_rate": "0.5; DROP"}, {"api.ready_pods": True},
                {"service_time_distribution": "magic"}, {"workload.segments": [{"start_s": 5, "rate_rps": 1}]}):
        with pytest.raises(C.ConfigError):
            C.apply_overrides(REF, bad)


def test_unknown_intervention_is_refused():
    with pytest.raises(C.ConfigError):
        simulate(short(), seed=1, interventions=[{"at_s": 1, "kind": "delete_database"}])


@settings(max_examples=25, deadline=None)
@given(rate=st.floats(0, 220), pods=st.integers(1, 8), limit=st.integers(0, 300), seed=st.integers(0, 10_000),
       retries=st.integers(0, 3), hit=st.floats(0, 1))
def test_property_queues_stay_nonnegative_and_requests_are_conserved(rate, pods, limit, seed, retries, hit):
    cfg = short({"api.ready_pods": pods, "api.queue_limit": limit, "retries.max_retries": retries, "retries.probability": 0.5,
                 "cache.hit_rate": hit}, rate=rate, duration=40.0, warmup=5.0)
    out = simulate(cfg, seed=seed)
    assert out["conservation"]["holds"] and out["conservation"]["confirmation_holds"]
    assert all(v >= 0 for v in out["counters"].values())
    for s in out["series"]:
        assert 0 <= s["queue"] <= limit and s["in_flight"] >= 0 and s["confirmation_queue"] >= 0 and 0 <= s["db_in_use"] <= 10
    lat = out["metrics"]["latency_ms"]
    assert (lat["samples"] == 0) == (lat["p95"] is None)


@settings(max_examples=40, deadline=None)
@given(rate=st.floats(0, 500), pods=st.integers(0, 9), seconds=st.integers(1, 300))
def test_property_fluid_model_conserves_mass(rate, pods, seconds):
    cfg = C.apply_overrides(REF, {"api.ready_pods": pods, "workload.segments": [{"start_s": 0, "rate_rps": rate}], "workload.duration_s": seconds})
    out = run_fluid(cfg)
    assert out["backlog"] >= 0 and out["confirmation_backlog"] >= 0
    assert out["arrived"] == pytest.approx(out["served"] + out["backlog"] + out["rejected"], abs=1e-6)
    assert out["served"] == pytest.approx(out["confirmed"] + out["confirmation_backlog"], abs=1e-6)


def _short(overrides=None):
    return C.apply_overrides(C.reference_config(), {"workload.duration_s": 300.0, "workload.warmup_s": 0.0, **(overrides or {})})


def test_failover_is_a_bounded_outage_with_a_standby_and_an_open_one_without():
    calm = simulate(_short(), seed=1)
    assert calm["dependencies"]["state_seconds"] == {"available": 300.0, "degraded": 0.0, "unavailable": 0.0}
    assert calm["dependencies"]["failovers"] == [] and calm["counters"]["failed_dependency"] == 0

    with_standby = simulate(_short(), seed=1, interventions=[{"kind": "database_failover", "at_s": 100}])
    event = with_standby["dependencies"]["failovers"][0]
    assert (event["at_s"], event["restored_at_s"], event["outage_s"], event["restored_within_run"]) == (100.0, 130.0, 30.0, True)
    assert with_standby["dependencies"]["state_seconds"]["unavailable"] == 30.0
    assert event["failed_requests_during"] == with_standby["counters"]["failed_dependency"] > 0
    assert with_standby["conservation"]["holds"] and not with_standby["metrics"]["accept_slo_met"]

    quicker = simulate(_short(), seed=1, interventions=[{"kind": "database_failover", "at_s": 100, "value": 5}])
    assert quicker["dependencies"]["failovers"][0]["outage_s"] == 5.0
    assert quicker["counters"]["failed_dependency"] < with_standby["counters"]["failed_dependency"]

    alone = simulate(_short({"database.standby": 0}), seed=1, interventions=[{"kind": "database_failover", "at_s": 100}])
    event = alone["dependencies"]["failovers"][0]
    assert event["restored_at_s"] is None and event["restored_within_run"] is False and event["outage_s"] == 200.0
    assert alone["dependencies"]["state_seconds"]["unavailable"] == 200.0 and alone["conservation"]["holds"]
    assert sum(alone["dependencies"]["state_seconds"].values()) == 300.0
    assert any("split-brain" in text for text in alone["limitations"]) and alone["dependencies"]["unknown_seconds"] == 0.0
    # an explicit restore ends an outage that no standby could end
    repaired = simulate(_short({"database.standby": 0}), seed=1,
                        interventions=[{"kind": "database_failover", "at_s": 100}, {"kind": "database_up", "at_s": 160}])
    assert repaired["dependencies"]["failovers"][0]["restored_at_s"] == 160.0
    assert repaired["dependencies"]["state_seconds"]["unavailable"] == 60.0


def test_write_quorum_degrades_first_and_fails_only_below_the_quorum():
    three = _short({"database.members": 3, "database.quorum": 2})
    one_down = simulate(three, seed=1, interventions=[{"kind": "database_member_down", "at_s": 100}])
    assert one_down["dependencies"]["state_seconds"] == {"available": 100.0, "degraded": 200.0, "unavailable": 0.0}
    assert one_down["counters"]["failed_dependency"] == 0                       # the quorum still holds: no request fails
    two_down = simulate(three, seed=1, interventions=[{"kind": "database_member_down", "at_s": 100}, {"kind": "database_member_down", "at_s": 120},
                                                      {"kind": "database_member_up", "at_s": 160}])
    assert two_down["dependencies"]["state_seconds"] == {"available": 100.0, "degraded": 160.0, "unavailable": 40.0}
    assert two_down["counters"]["failed_dependency"] > 0 and two_down["conservation"]["holds"]
    assert two_down["dependencies"]["database"]["members_up_at_end"] == 2
    # a single-member database has no redundancy to lose: one member down is an outage
    single = simulate(_short(), seed=1, interventions=[{"kind": "database_member_down", "at_s": 100}])
    assert single["dependencies"]["state_seconds"]["unavailable"] == 200.0
    with pytest.raises(C.ConfigError):
        C.apply_overrides(C.reference_config(), {"database.members": 2, "database.quorum": 3})
    with pytest.raises(C.ConfigError):
        simulate(_short(), seed=1, interventions=[{"kind": "_failover_complete", "at_s": 1, "event": 0}])    # the internal step cannot be injected


def test_a_missing_price_or_currency_makes_the_cost_unknown_not_zero():
    from aci.twin import experiments

    priced = simulate(_short(), seed=1)["metrics"]["modeled_cost"]
    assert priced["status"] == "modelled" and priced["amount"] > 0 and priced["currency"] == "USD"
    for label, change in (("no table", lambda c: c.pop("price_table")), ("no rate", lambda c: c["price_table"].pop("api_pod_hour")),
                          ("no currency", lambda c: c["price_table"].pop("currency")), ("rate is text", lambda c: c["price_table"].update(api_pod_hour="cheap"))):
        config = copy.deepcopy(_short())
        change(config)
        result = simulate(config, seed=1)
        cost = result["metrics"]["modeled_cost"]
        assert cost["amount"] is None and cost["status"] == "unknown" and "capacity-seconds are still reported" in cost["reason"], label
        assert result["metrics"]["capacity_seconds"] > 0, label
        assert experiments.summarize(result)["modeled_cost"] is None, label
    assert experiments.paired([None, None, None], [1.0, 2.0, 3.0])["mean"] is None          # no difference is invented from unknown costs


def test_a_request_mix_changes_database_load_and_confirmations_and_stays_conserved():
    base = simulate(REF, seed=3)
    assert base["counters"]["read_only_completed"] == 0
    mixed = simulate(C.apply_overrides(REF, {"workload.read_only_fraction": 0.5}), seed=3)
    k = mixed["counters"]
    assert 0.45 < k["read_only_completed"] / k["completed"] < 0.55          # the configured share, within sampling noise
    assert mixed["conservation"]["holds"] and mixed["conservation"]["confirmation_holds"]
    assert k["published"] + k["unpublished"] + k["confirmation_rejected"] == k["completed"] - k["read_only_completed"]   # reads confirm nothing
    assert mixed["metrics"]["latency_ms"]["p95"] < base["metrics"]["latency_ms"]["p95"]           # reads skip the booking write
    assert simulate(C.apply_overrides(REF, {"workload.read_only_fraction": 0.5}), seed=3)["counters"] == k   # reproducible
    with pytest.raises(C.ConfigError):
        C.apply_overrides(REF, {"workload.read_only_fraction": 1.5})


def test_a_read_only_request_survives_a_database_outage_only_when_the_cache_answers_it():
    outage = [{"kind": "database_failover", "at_s": 400}]
    reads = simulate(C.apply_overrides(REF, {"workload.read_only_fraction": 1.0, "cache.hit_rate": 1.0, "database.standby": 0}), seed=2, interventions=outage)
    assert reads["counters"]["failed_dependency"] == 0 and reads["counters"]["published"] == 0
    misses = simulate(C.apply_overrides(REF, {"workload.read_only_fraction": 1.0, "cache.hit_rate": 0.0, "database.standby": 0}), seed=2, interventions=outage)
    assert misses["counters"]["failed_dependency"] > 0                     # a miss needs the database, like any other request


def test_results_without_a_usable_price_still_match_the_schemas_the_api_declares():
    # The API cannot produce this case (a scenario cannot change the price table), so the declared schemas are
    # checked here against what the simulation returns when the price is unknown.
    import jsonschema

    from aci.api.responses import SCHEMAS
    from aci.twin import experiments, plans

    def check(name, value):
        jsonschema.Draft202012Validator({"$ref": f"#/components/schemas/{name}", "components": {"schemas": SCHEMAS}}).validate(value)

    config = copy.deepcopy(_short())
    config.pop("price_table")
    run = experiments.run_once(config, seed=1)
    assert run["metrics"]["modeled_cost"]["amount"] is None and experiments.summarize(run)["modeled_cost"] is None
    check("RunResult", json.loads(json.dumps(run | {"summary": experiments.summarize(run)})))

    bench = experiments.benchmark(config, history=None, seeds=[1, 2])
    assert bench["price_table"] is None
    for row in bench["summary"]:
        assert row["modeled_cost"] == {"mean": None, "min": None, "max": None, "n": 0} and row["capacity_seconds"]["n"] == 2
    check("BenchmarkResult", json.loads(json.dumps(bench)))

    plan = plans.compare(config, seeds=[1])
    assert all(c["metrics"]["modeled_cost"] is None for c in plan["candidates"] if c.get("metrics"))
    check("PlanResult", json.loads(json.dumps(plan)))


def test_a_recommendation_to_keep_the_current_replicas_has_no_first_step():
    import jsonschema

    from aci.api.responses import SCHEMAS
    from aci.cli.ops import recommendation_text
    from aci.twin import plans

    plan = plans.compare(copy.deepcopy(_short()), seeds=[1])
    rec = plan["recommendation"]
    assert plan["decision"] == "no-action" and "no action" in rec["candidate"] and rec["first_step"] is None and rec["steps_required"] == 0
    jsonschema.Draft202012Validator({"$ref": "#/components/schemas/PlanResult", "components": {"schemas": SCHEMAS}}).validate(json.loads(json.dumps(plan)))
    assert recommendation_text(plan) == f" — {rec['candidate']}; no step is needed."          # the report used to read first_step['from']
    stepped = plan | {"recommendation": rec | {"first_step": {"operation": "set_replicas", "from": 4, "to": 5}}}
    assert recommendation_text(stepped).endswith("only the first step 4→5 may be proposed.")
    assert recommendation_text(plan | {"recommendation": None}) == ""


def test_a_fault_the_model_cannot_apply_is_refused_before_anything_runs():
    from aci.twin.des import check_interventions

    for good in ({"kind": "set_replicas", "at_s": 30, "value": 50}, {"kind": "set_replicas", "at_s": 0, "value": 5.0},
                 {"kind": "set_hit_rate", "at_s": 30, "value": 0}, {"kind": "database_slowdown", "at_s": 30, "factor": 3.5},
                 {"kind": "database_slowdown", "at_s": 30}, {"kind": "database_failover", "at_s": 30},
                 {"kind": "database_failover", "at_s": 30, "value": 0}, {"kind": "cache_down", "at_s": 12.5}):
        check_interventions([good])
    for bad, why in (({"kind": "set_replicas", "at_s": 30}, "whole number"), ({"kind": "set_replicas", "at_s": 30, "value": "many"}, "whole number"),
                     ({"kind": "set_replicas", "at_s": 30, "value": 4.5}, "whole number"), ({"kind": "set_replicas", "at_s": 30, "value": True}, "whole number"),
                     ({"kind": "set_hit_rate", "at_s": 30}, "between 0 and 1"), ({"kind": "set_hit_rate", "at_s": 30, "value": 7}, "between 0 and 1"),
                     ({"kind": "database_slowdown", "at_s": 30, "factor": -1}, "above 0"), ({"kind": "database_slowdown", "at_s": 30, "factor": "x"}, "above 0"),
                     ({"kind": "cache_down", "at_s": 30, "factor": 2}, "database_slowdown only"),
                     ({"kind": "database_failover", "at_s": 30, "value": -5}, "zero or more"),
                     ({"kind": "cache_down", "at_s": "soon"}, "at_s"), ({"kind": "cache_down"}, "at_s"), ({"kind": "cache_down", "at_s": -1}, "at_s"),
                     ({"kind": "cache_down", "at_s": float("nan")}, "at_s"), ({"kind": "cache_down", "at_s": float("inf")}, "at_s"),
                     ({"kind": "cache_down", "at_s": 30, "duration_s": 60}, "unknown fields"), ({"kind": "meteor", "at_s": 30}, "unknown or malformed"),
                     ("cache_down", "unknown or malformed")):
        with pytest.raises(C.ConfigError, match=why):
            check_interventions([bad])
        with pytest.raises(C.ConfigError, match=why):                 # the simulator itself refuses it too
            simulate(_short(), seed=1, interventions=[bad])
    with pytest.raises(C.ConfigError, match="must be a list"):
        check_interventions({"kind": "cache_down", "at_s": 1})
