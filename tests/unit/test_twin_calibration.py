"""Calibration against generated ground truth. Every dataset here is generated and labelled so; the one test that
relabels a dataset "measured" does it to exercise the gate's logic and says so."""
import copy

import pytest

from aci.twin import calibrate as C
from aci.twin.config import apply_overrides, reference_config
from tests.conftest import A, B, T

TRUE = {"api.cpu_ms": 38, "database.write_ms": 55, "cache.hit_rate": 0.7, "cache.hit_ms": 4.5, "cache.miss_read_ms": 28, "service_time_cv": 0.8}


@pytest.fixture(scope="module")
def truth():
    return apply_overrides(reference_config(), TRUE)


@pytest.fixture(scope="module")
def dataset(truth):
    return C.generate_observations(truth, seed=1)


@pytest.fixture(scope="module")
def model(dataset):
    return C.calibrate(dataset, reference_config())


def test_calibration_recovers_the_generating_parameters_and_validates(model, dataset):
    assert model["state"] == "validated" and model["warnings"] == [] and model["data"]["origin"] == "generated"
    for key, true in TRUE.items():
        p = model["parameters"][key]
        assert abs(p["value"] - true) / true < 0.06, (key, p["value"])
        if "ci95" in p:
            low, high = p["ci95"]
            assert low - 0.02 * true <= true <= high + 0.02 * true and p["identified"], key
    assert model["distribution"]["chosen"] == "gamma" and not model["distribution"]["structure_mismatch"]
    assert 0.9 < model["arrivals"]["index_of_dispersion"] < 1.1
    assert model["validation"]["p95_relative_error_max"] < C.P95_TARGET and model["validation"]["windows"] == 2
    assert model["validity_envelope"]["arrival_rate_rps"] == [30.0, 60.0] and model["validity_envelope"]["api_pods"] == [4, 5]
    assert model["config"]["calibration"]["status"] == "validated" and model["config"]["calibration"]["valid_arrival_rate_rps"] == [30.0, 60.0]
    assert model["sensitivity"]["rows"][0]["p95_change_fraction"] >= model["sensitivity"]["rows"][-1]["p95_change_fraction"]
    assert "database.concurrent_queries" in model["not_estimated"]
    again = C.calibrate(dataset, reference_config())
    assert again["model_id"] == model["model_id"] and again["config_digest"] == model["config_digest"] and again["validation"] == model["validation"]


def test_the_held_out_windows_are_not_read_by_calibration_and_are_judged_once(model, dataset):
    split = model["data"]["split"]
    assert split == {"calibration": [0, 1, 2, 3], "validation": [4, 5], "test": [6, 7]}
    assert not set(split["calibration"]) & set(split["validation"]) and not set(split["validation"]) & set(split["test"])
    tampered = copy.deepcopy(dataset)
    for i in split["test"]:                                              # change everything the test windows hold
        w = tampered["windows"][i]
        w["latency_ms"] = {k: v * 10 for k, v in w["latency_ms"].items()}
        w["spans"] = {k: [x * 5 for x in v] for k, v in w["spans"].items()}
        w["cache_hits"], w["cache_misses"] = 1, 499
    other = C.calibrate(tampered, reference_config())
    def fitted(m):
        return {k: v for k, v in m["config"].items() if k != "calibration"}       # the calibration block names the dataset, which did change
    assert fitted(other) == fitted(model) and other["parameters"] == model["parameters"] and other["validation"] == model["validation"]
    assert other["state"] == model["state"] and other["validity_envelope"] == model["validity_envelope"]
    held = C.evaluate_heldout(model, dataset)
    assert held["passed"] is True and held["state_after"] == "validated"
    assert [r["window"] for r in held["inside_envelope"]["rows"]] == [6] and [r["window"] for r in held["outside_envelope"]["rows"]] == [7]
    assert held["outside_envelope"]["rows"][0]["regime"] == "unseen burst" and "not counted" in held["outside_envelope"]["note"]
    assert C.evaluate_heldout(other, tampered)["state_after"] == "degraded"                   # the tampered test windows do fail, afterwards
    with pytest.raises(C.DatasetError, match="the dataset it was fitted on"):
        C.evaluate_heldout(model, tampered)


def test_a_structure_the_calibration_cannot_see_fails_validation_and_blocks(truth):
    hidden = apply_overrides(truth, {"database.concurrent_queries": 4})                      # database concurrency is not estimated from stage times
    data = C.generate_observations(hidden, seed=1)
    fitted = C.calibrate(data, reference_config(), sensitivity=False)
    assert fitted["state"] == "calibrated" and fitted["validation"]["p95_relative_error_max"] > C.P95_TARGET
    gate = C.gate(fitted, arrival_rate_rps=50, api_pods=4, heldout=C.evaluate_heldout(fitted, data))
    assert gate["high_risk_recommendations_allowed"] is False and any("not validated" in r for r in gate["reasons"])


def test_a_heavier_tail_than_the_model_can_run_is_named_and_not_validated(truth):
    fitted = C.calibrate(C.generate_observations(truth, seed=1, span_family="lognormal"), reference_config(), sensitivity=False)
    assert fitted["state"] == "calibrated" and fitted["distribution"]["structure_mismatch"]
    assert any("log-normal" in w for w in fitted["warnings"]) and any("weakly identified" in w for w in fitted["warnings"])


def test_too_little_data_is_unsupported_with_its_reason(truth, dataset):
    few = C.calibrate(C.generate_observations(truth, seed=1, plan=C.DEFAULT_PLAN[:4]), reference_config())
    assert few["state"] == "unsupported" and "too few usable windows" in few["reason"] and "config" not in few
    gaps = C.calibrate(C.generate_observations(truth, seed=1, missing=(0, 1, 2, 4)), reference_config())
    assert gaps["state"] == "unsupported" and gaps["data"]["missing_windows"] == [0, 1, 2, 4]
    thin = C.calibrate(C.generate_observations(truth, seed=1, requests_sampled=20), reference_config())
    assert thin["state"] == "unsupported" and "too few stage-time samples" in thin["reason"]
    assert C.gate(thin, arrival_rate_rps=40, api_pods=4)["high_risk_recommendations_allowed"] is False
    assert C.gate(None, arrival_rate_rps=40, api_pods=4)["reasons"][0].startswith("the model is uncalibrated")


def test_overdispersed_arrivals_and_unchecked_assumptions_are_reported(dataset):
    bursty = copy.deepcopy(dataset)
    for w in bursty["windows"]:
        w["arrival_counts_per_s"] = [c * 4 if i % 4 == 0 else 0 for i, c in enumerate(w["arrival_counts_per_s"])]
    assert any("index of dispersion" in w and "underestimated" in w for w in C.calibrate(bursty, reference_config(), sensitivity=False)["warnings"])
    silent = copy.deepcopy(dataset)
    for w in silent["windows"]:
        del w["arrival_counts_per_s"]
    assert any("was not checked" in w for w in C.calibrate(silent, reference_config(), sensitivity=False)["warnings"])


def test_the_gate_needs_measured_data_a_passed_held_out_test_and_a_load_inside_the_envelope(model, dataset):
    held = C.evaluate_heldout(model, dataset)
    blocked = C.gate(model, arrival_rate_rps=50, api_pods=4, heldout=held)
    assert blocked == {"high_risk_recommendations_allowed": False, "reasons": ["the model was fitted to generated data, not to measurements"]}
    # Not a measurement: the generated dataset is relabelled here only to reach the gate's other branches.
    relabelled = {k: v for k, v in dataset.items() if k != "generator"} | {"origin": "measured", "source": "test relabel of generated data"}
    as_measured = C.calibrate(relabelled, reference_config(), sensitivity=False)
    passed = C.evaluate_heldout(as_measured, relabelled)
    assert C.gate(as_measured, arrival_rate_rps=50, api_pods=4, heldout=passed) == {"high_risk_recommendations_allowed": True, "reasons": []}
    assert "outside the loads" in C.gate(as_measured, arrival_rate_rps=95, api_pods=6, heldout=passed)["reasons"][0]
    assert "held-out" in C.gate(as_measured, arrival_rate_rps=50, api_pods=4)["reasons"][0]


def test_datasets_that_misdeclare_themselves_are_refused(dataset):
    def changed(**fields):
        return copy.deepcopy(dataset) | fields
    for bad, why in ((changed(origin="measured"), "names a generator is not measured"), (changed(origin="real"), "declares its origin"),
                     (changed(units=C.UNITS | {"spans": "s"}), "units must be exactly"), (changed(schema="x"), "declares schema"),
                     (changed(source=" "), "names its source"), (changed(windows=[]), "between 1 and"), ("text", "declares schema")):
        with pytest.raises(C.DatasetError, match=why):
            C.calibrate(bad, reference_config())
    for edit, why in ((lambda w: w.update(start_s=-5.0), "time order"), (lambda w: w["spans"].update(cpu_ms=[-1.0]), "non-negative"),
                      (lambda w: w.update(latency_ms={"p50": 9, "p95": 5, "p99": 7}), "ordered"), (lambda w: w["spans"].update(gpu_ms=[1.0]), "keyed by"),
                      (lambda w: w.update(api_pods=True), "whole number"), (lambda w: w.update(arrival_rate_rps=float("nan")), "positive arrival_rate")):
        broken = copy.deepcopy(dataset)
        edit(broken["windows"][3])
        with pytest.raises(C.DatasetError, match=why):
            C.check_dataset(broken)
    with pytest.raises(ValueError):
        C.calibrate(dataset, reference_config(), seeds=1)


def test_the_registry_keeps_runs_per_tenant_and_records_a_failed_held_out_test_as_degraded(loader, model, dataset):
    db = loader.db
    stored = C.register(db, A, "operator@demo-freight", model, T("12:00"))
    assert stored["state"] == "validated" and stored["heldout"] is None and stored["report"]["config_digest"] == model["config_digest"]
    assert C.register(db, A, "someone-else", model, T("12:30"))["created_by"] == "operator@demo-freight"       # the same run is one row
    assert [m["model_id"] for m in C.listing(db, A)] == [model["model_id"]] and C.listing(db, B) == [] and C.get(db, B, model["model_id"]) is None
    held = C.evaluate_heldout(model, dataset)
    assert C.record_heldout(db, A, model["model_id"], held)["heldout"]["passed"] is True
    failed = held | {"passed": False, "state_after": "degraded"}
    after = C.record_heldout(db, A, model["model_id"], failed)
    assert after["state"] == "degraded" and after["report"]["state"] == "degraded"
    assert C.gate(after["report"], arrival_rate_rps=50, api_pods=4, heldout=after["heldout"])["high_risk_recommendations_allowed"] is False
    with pytest.raises(KeyError):
        C.record_heldout(db, B, model["model_id"], held)
    from aci.store.offboard import offboard_tenant
    assert offboard_tenant(db, A)["removed"]["twin_models"] == 1 and C.listing(db, A) == []
