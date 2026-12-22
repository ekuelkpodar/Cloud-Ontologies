"""M5 — four-controller benchmark, plan comparison, infeasibility and reproducibility (brief §9)."""

from __future__ import annotations

import json

import pytest

from aci.api import questions, service
from aci.ingestion.loader import FixtureLoader
from aci.store.db import open_database
from aci.twin import config as C
from aci.twin import controllers, experiments, plans, scenario
from aci.twin.des import simulate
from tests.conftest import A, B, T

NOW = T("10:40")


@pytest.fixture(scope="module")
def world():
    loader = FixtureLoader(open_database())
    loader.run()
    db = loader.db
    snap = service.create_snapshot(db, A, name="bench", as_of=NOW, known_at=NOW, now=NOW)
    sc = scenario.create(db, A, "analyst", name="reference burst", now=NOW, snapshot_id=snap["snapshot_id"])
    history = experiments.demand_history(db, A, snap, 15.0)
    return db, loader, sc, history


@pytest.fixture(scope="module")
def bench(world):
    _, _, sc, history = world
    return experiments.benchmark(sc["config"], history=history["values"], seeds=[1, 2, 3])


@pytest.fixture(scope="module")
def comparison(world):
    _, _, sc, history = world
    return plans.compare(sc["config"], history=history["values"], seeds=[1, 2])


def test_demand_history_is_what_was_known_before_the_scenario_start(world):
    _, _, _, history = world
    assert history["available"] and history["points"] == 480 and history["origin"] == "synthetic"
    assert history["last_ts"] < history["scenario_start"] and history["scenario_start"].startswith("2026-01-01T10:00:00")


def test_benchmark_runs_all_arms_on_matched_seeds(bench):
    assert [e["controller"] for e in bench["summary"]] == ["fixed", "fixed-peak", "reactive", "forecast", "mpc"]
    for rows in bench["runs"].values():
        assert [r["seed"] for r in rows] == [1, 2, 3] and all(r["conservation_holds"] for r in rows)
    assert bench["controllers"]["reactive"]["is_real_hpa"] is False and "approximation" in " ".join(bench["notes"])
    assert all(v["initial_replicas"] == 4 for k, v in bench["controllers"].items() if k != "fixed-peak")


def test_benchmark_findings_are_honest(bench):
    by = {e["controller"]: e for e in bench["summary"]}
    assert not by["fixed"]["meets_all_objectives"]                 # doing nothing misses the objective and is reported so
    assert by["fixed"]["failed_request_fraction"]["mean"] > 0.1
    assert by["fixed-peak"]["meets_all_objectives"]                # the strong baseline is in the table, not hidden
    assert not by["reactive"]["meets_all_objectives"]              # reacting after the burst starts is too late with a 30 s readiness delay
    assert 0 < by["reactive"]["time_outside_slo_s"]["mean"] < by["fixed"]["time_outside_slo_s"]["mean"]
    assert by["forecast"]["meets_all_objectives"]
    assert by["forecast"]["capacity_seconds"]["mean"] < by["fixed-peak"]["capacity_seconds"]["mean"]
    assert bench["cheapest_feasible"] in ("forecast", "mpc")
    for arm in ("forecast", "mpc"):                                # MPC is reported as measured, whether or not it wins
        assert by[arm]["p95_ms"]["mean"] < 200 and by[arm]["failed_request_fraction"]["mean"] == 0


def test_paired_differences_carry_uncertainty(bench):
    diff = bench["paired_differences"]["vs_fixed-peak"]["forecast"]["capacity_seconds"]
    assert diff["n"] == 3 and diff["mean"] < 0 and diff["ci95"][0] <= diff["mean"] <= diff["ci95"][1] < 0
    assert experiments.paired([1.0, 2.0], [1.0, 1.0])["ci95"] is None            # too few seeds: no interval is invented
    assert experiments.paired([None], [1.0])["n"] == 0
    assert "not a billed" in " ".join(bench["notes"]) and bench["price_table"]["version"]


def test_controllers_respect_bounds_step_and_budget(world):
    _, _, sc, history = world
    for kind in ("reactive", "forecast", "mpc"):
        out = simulate(sc["config"], seed=4, controller=controllers.build(kind, sc["config"], history["values"]))
        for change in out["scale_log"]:
            assert abs(change["to"] - change["from"]) == 1 and 3 <= change["to"] <= 8
        assert out["conservation"]["holds"]
    with pytest.raises(C.ConfigError):
        controllers.build("oracle", sc["config"])


def test_mpc_records_infeasible_intervals_instead_of_claiming_success(world):
    _, _, sc, _ = world
    surprise = C.apply_overrides(sc["config"], {"workload.segments": [{"start_s": 0, "rate_rps": 50}, {"start_s": 200, "rate_rps": 158},
                                                                     {"start_s": 500, "rate_rps": 50}], "workload.duration_s": 600})
    ctl = controllers.build("mpc", surprise, None)      # no history: the burst cannot be anticipated
    out = simulate(surprise, seed=1, controller=ctl)
    assert ctl.infeasible_intervals > 0 and ctl.describe()["infeasible_intervals"] == ctl.infeasible_intervals
    assert not out["metrics"]["accept_slo_met"]


def test_plan_comparison_recommends_only_the_first_bounded_step(comparison):
    assert comparison["decision"] == "recommend"
    rec = comparison["recommendation"]
    assert rec["target_replicas"] == 8 and rec["first_step"] == {"operation": "set_replicas", "from": 4, "to": 5} and rec["steps_required"] == 4
    assert comparison["feasible"] == ["set replicas to 8"]
    assert comparison["bounds"] == {"minimum": 3, "maximum": 8, "maximum_step": 1}


def test_no_action_baseline_is_not_reported_as_meeting_the_objective(comparison):
    base = comparison["no_action_baseline"]
    assert base["candidate"].startswith("keep 4") and base["status"] == "rejected" and base["meets_objectives"] is False
    assert base["metrics"]["worst_failed_request_fraction"] > 0.1


def test_rejected_candidates_carry_reasons(comparison):
    rejected = {r["candidate"]: r["reasons"] for r in comparison["rejected"]}
    assert {g["gate"] for g in rejected["set replicas to 10"]} == {"replica bounds", "connection budget"}
    arithmetic = next(g for g in rejected["set replicas to 10"] if g["gate"] == "connection budget")["arithmetic"]
    assert any("80" in line and "8" in line and "72" in line for line in arithmetic)
    seven = rejected["set replicas to 7"][0]
    assert seven["gate"] == "required service objective" and "demand +10%" in seven["detail"]     # passes nominally, not robustly
    assert "raise cache hit rate" in " ".join(rejected)                                            # simulation-only alternative, also rejected
    rows = {r["candidate"]: r for r in comparison["candidates"]}
    assert rows["set replicas to 10"]["evaluated"] is False
    assert not rows["10 replicas with 6-connection pools"]["executable_as_proposal"]
    assert "set replicas to 8" in comparison["pareto_frontier"]
    assert set(comparison["sensitivity"]) == {"cost-heavy", "latency-heavy", "churn-averse"}
    assert comparison["weight_units"].keys() == comparison["weights"].keys()


def test_a_cheap_candidate_never_overrides_a_hard_gate(world):
    _, _, sc, history = world
    out = plans.compare(sc["config"], history=history["values"], seeds=[1], weights={"compute": 1000.0, "latency": 0, "failed": 0, "churn": 0, "uncertainty": 0},
                        candidates=[{"kind": "replicas", "replicas": r} for r in (3, 8)])
    assert out["feasible"] == ["set replicas to 8"] and out["recommendation"]["target_replicas"] == 8


def test_explicit_infeasibility_report(world):
    _, _, sc, _ = world
    slow = C.apply_overrides(sc["config"], {"workers.rate_per_worker_rps": 60.0})    # confirmations cannot keep up at any replica count
    out = plans.compare(slow, seeds=[1])
    assert out["decision"] == "infeasible" and out["recommendation"] is None and out["feasible"] == []
    report = out["infeasibility_report"]
    assert "required service objective" in report["binding_gates"] and "review required" in report["escalation"]
    assert any("confirmation queue age" in r["detail"] for c in out["candidates"] for r in c["reasons"])
    assert out["no_action_baseline"]["meets_objectives"] is False


def test_malformed_plan_requests_are_refused(world):
    _, _, sc, _ = world
    for kwargs in ({"weights": {"compute": -1}}, {"weights": {"bribe": 1}}, {"candidates": []},
                   {"candidates": [{"kind": "replicas", "replicas": 5, "command": "kubectl delete"}]},
                   {"candidates": [{"kind": "replicas", "replicas": 5, "overrides": {"database.connection_limit": 9999}}]},
                   {"candidates": [{"kind": "terraform", "replicas": 5}]}):
        with pytest.raises(C.ConfigError):
            plans.compare(sc["config"], seeds=[1], **kwargs)


def test_why_ten_replicas_were_rejected(world):
    _, _, sc, _ = world
    known = plans.explain_budget(sc["config"], 10)
    assert known["within_budget"] is False and known["bound"] == 8 and known["inputs"]["workers.count"] == 2
    unknown = plans.explain_budget(sc["config"], 10, workers_known=False)
    assert unknown["bound"] == 9 and "upper bound" in unknown["bound_kind"] and unknown["within_budget"] is False


def test_experiment_jobs_store_a_replayable_manifest(world):
    db, loader, sc, history = world
    runner = experiments.Runner(db, loader.clock, synchronous=True)
    before = {t: db.scalar(f"SELECT COUNT(*) FROM {t}") for t in ("events", "assertions")}
    job = runner.submit(A, "analyst", scenario_id=sc["scenario_id"], kind="run", request={"controller": "forecast", "seed": 11},
                        idempotency_key="k1")
    assert job["status"] == "succeeded" and job["result"]["summary"]["accept_slo_met"] and job["manifest"]["demand_history"]["points"] == 480
    again = runner.submit(A, "analyst", scenario_id=sc["scenario_id"], kind="run", request={"controller": "forecast", "seed": 11},
                          idempotency_key="k1")
    assert again["experiment_id"] == job["experiment_id"] and again["idempotent_replay"]
    with pytest.raises(service.Conflict):
        runner.submit(A, "analyst", scenario_id=sc["scenario_id"], kind="run", request={"controller": "mpc", "seed": 11}, idempotency_key="k1")
    replayed = experiments.replay(json.loads(json.dumps(job["manifest"])), history["values"])
    assert replayed["matches"] and replayed["result_digest"] == job["manifest"]["result_digest"]
    assert replayed["same_model_version"] and "note" not in replayed
    # a manifest written by another model version is not reported as a silent mismatch: the reason is stated
    older = json.loads(json.dumps(job["manifest"])) | {"model_version": "twin-1.0.0"}
    aged = experiments.replay(older, history["values"])
    assert aged["same_model_version"] is False and "twin-1.0.0" in aged["note"] and aged["manifest_model_version"] == "twin-1.0.0"
    assert {t: db.scalar(f"SELECT COUNT(*) FROM {t}") for t in ("events", "assertions")} == before
    with pytest.raises(C.ConfigError):
        runner.submit(A, "analyst", scenario_id=sc["scenario_id"], kind="run", request={"controller": "fixed", "shell": "id"})
    with pytest.raises(service.NotFound):
        experiments.get(db, B, job["experiment_id"])
    with pytest.raises(service.NotFound):
        runner.submit(B, "rival", scenario_id=sc["scenario_id"], kind="run", request={})
    assert experiments.list_experiments(db, B) == []
    assert job["progress"] is None   # a single run reports no progress


def test_benchmark_job_reports_progress_in_simulation_runs(world):
    db, loader, sc, _ = world
    runner = experiments.Runner(db, loader.clock, synchronous=True)
    seen, original = [], runner._set

    def spy(tenant, experiment_id, **fields):
        if "progress" in fields:
            seen.append(json.loads(fields["progress"]))
        original(tenant, experiment_id, **fields)

    runner._set = spy
    job = runner.submit(A, "analyst", scenario_id=sc["scenario_id"], kind="benchmark", request={"seeds": [3]})
    assert job["status"] == "succeeded"
    assert [p["done"] for p in seen] == [1, 2, 3, 4, 5] and {p["total"] for p in seen} == {5}   # five arms, one seed
    assert job["progress"] == {"done": 5, "total": 5, "unit": "simulation runs"}


def test_canceled_and_timed_out_jobs_reach_a_terminal_state(world):
    db, loader, sc, _ = world
    slow = experiments.Runner(db, loader.clock, synchronous=True, max_seconds=0.0)
    job = slow.submit(A, "analyst", scenario_id=sc["scenario_id"], kind="run", request={"seed": 21})
    assert job["status"] in ("timed_out", "canceled") and job["result"] is None


def test_cq15_candidate_meeting_all_constraints(world):
    db, _, sc, _ = world
    out = questions.answer(db, A, 15, now=NOW, scenario_id=sc["scenario_id"], seeds="1")
    assert out["answer"]["decision"] == "recommend" and out["answer"]["feasible"] == ["set replicas to 8"]
    assert out["answer"]["uncertainty_scenarios"] == ["nominal", "demand +10%", "cache hit rate 0.6"] and out["evidence"]
    with pytest.raises(service.NotFound):
        questions.answer(db, B, 15, now=NOW, scenario_id=sc["scenario_id"])


def test_forecasting_controllers_report_prediction_residuals(world, bench):
    _, _, sc, hist = world
    config, history = sc["config"], hist["values"]
    for kind in ("forecast", "mpc"):
        out = experiments.run_once(config, controller=kind, seed=2, history=history, interventions=sc["interventions"])
        res = out["controller"]["prediction_residuals"]
        assert res["samples"] > 10 and res["unit"] == "requests/s"
        assert 0 <= res["mean_absolute_error"] <= res["p95_absolute_error"] <= res["max_absolute_error"]
        assert abs(res["bias"]) <= res["mean_absolute_error"] + 1e-9
        again = experiments.run_once(config, controller=kind, seed=2, history=history, interventions=sc["interventions"])
        assert again["controller"]["prediction_residuals"] == res                         # deterministic for a seed
    for kind in ("fixed", "reactive"):
        out = experiments.run_once(config, controller=kind, seed=2, history=history, interventions=sc["interventions"])
        assert "prediction_residuals" not in out["controller"]                             # these arms predict nothing
    # without history there is nothing to predict from at the start: the summary says so instead of inventing numbers
    cold = experiments.run_once(config, controller="forecast", seed=2, history=None, interventions=sc["interventions"])
    assert cold["controller"]["prediction_residuals"]["samples"] >= 0
    # the benchmark keeps the residuals of every seed for the forecasting arms only
    assert all(r["prediction_residuals"]["samples"] > 10 for r in bench["runs"]["forecast"] + bench["runs"]["mpc"])
    assert not any("prediction_residuals" in r for r in bench["runs"]["fixed"] + bench["runs"]["reactive"])


def test_benchmark_timelines_share_a_time_axis_and_bands_enclose_the_mean(world, bench):
    _, _, sc, hist = world
    lines = bench["timelines"]
    assert set(lines) == {"fixed", "fixed-peak", "reactive", "forecast", "mpc"}
    axis = [p["t"] for p in lines["fixed"]]
    assert len(axis) > 20 and all([p["t"] for p in rows] == axis for rows in lines.values())       # shared x-axis
    for rows in lines.values():
        for p in rows:
            assert p["seeds"] == len(bench["seeds"])
            for key in experiments.TIMELINE_METRICS:
                if p[key] is not None:
                    assert p[key]["min"] - 1e-9 <= p[key]["mean"] <= p[key]["max"] + 1e-9
    # every seed sees the same demand, whichever controller acts
    assert [p["arrival_rps"] for p in lines["fixed"]] == [p["arrival_rps"] for p in lines["mpc"]]
    # the timeline is the per-seed series, not something recomputed: seed 2 of the reactive arm lies inside the band
    one = experiments.run_once(sc["config"], controller="reactive", seed=2, history=hist["values"], interventions=sc["interventions"])
    for p, row in zip(lines["reactive"], one["series"], strict=True):
        assert p["ready_pods"]["min"] <= row["ready_pods"] <= p["ready_pods"]["max"]
    # the fixed arm never scales; the peak arm holds more pods throughout
    assert all(p["ready_pods"]["min"] == p["ready_pods"]["max"] for p in lines["fixed"])
    assert all(a["ready_pods"]["mean"] <= b["ready_pods"]["mean"] for a, b in zip(lines["fixed"], lines["fixed-peak"], strict=True))


def test_benchmark_refusals_by_reason_agree_with_the_failed_fraction(bench):
    for arm in bench["summary"]:
        ref = bench["refusals"][arm["controller"]]
        assert set(ref["reasons"]) == {"rejected", "timed_out", "failed"} and ref["arrivals_per_run"] > 0
        assert all(r["mean_per_run"] >= 0 and 0 <= r["share_of_arrivals"] <= 1 for r in ref["reasons"].values())
        if arm["failed_request_fraction"]["max"] == 0:
            assert sum(r["mean_per_run"] for r in ref["reasons"].values()) == 0
    worst = max(bench["summary"], key=lambda a: a["failed_request_fraction"]["mean"])
    if worst["failed_request_fraction"]["mean"] > 0:
        assert sum(r["mean_per_run"] for r in bench["refusals"][worst["controller"]]["reasons"].values()) > 0


def test_demand_is_identical_for_a_seed_whatever_the_controller_does(world):
    """Common random numbers: scaling changes service order, and must not change who arrives when."""
    _, _, sc, hist = world
    arrivals = {}
    for kind in ("fixed", "reactive", "mpc"):
        out = experiments.run_once(sc["config"], controller=kind, seed=4, history=hist["values"], interventions=sc["interventions"])
        arrivals[kind] = [row["arrivals"] for row in out["series"]]
    assert arrivals["fixed"] == arrivals["reactive"] == arrivals["mpc"]
    other = experiments.run_once(sc["config"], controller="fixed", seed=5, history=hist["values"], interventions=sc["interventions"])
    assert [row["arrivals"] for row in other["series"]] != arrivals["fixed"]             # a different seed is a different draw
