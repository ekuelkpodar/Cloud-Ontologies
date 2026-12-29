"""Calibrate the workload twin from observations, validate it on later windows and keep a held-out test apart
(enterprise brief W04).

What is separate here, on purpose:

- the model's structure (aci.twin.des and its configuration keys),
- estimated parameters (this module's output, each with a confidence interval and the number of samples behind it),
- observations (a dataset that declares its origin: "generated" by this module, or "measured" by someone else),
- scenarios (untouched: a calibrated configuration is a new configuration, never a change to a scenario).

A dataset is split by time into calibration, validation and test windows. Parameters come from the calibration
windows only. The validation windows decide whether the model may be called validated. The test windows are read
by `evaluate_heldout` alone, after the model is fixed.

States: uncalibrated (the shipped defaults), unsupported (too little data, or the data does not fit the model's
structure), calibrated (fitted; validation failed or was not possible), validated (validation passed), degraded
(a validated model that later failed a held-out or drift check).

Nothing here measures anything. A model fitted to generated data is labelled as such and `gate` never lets it
support a high-risk recommendation.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import random
import statistics
from typing import Any

import numpy as np
from scipy import stats

from ..store.db import Database
from .config import MODEL_VERSION, ConfigError, apply_overrides, digest
from .des import simulate

SCHEMA = "twin-observations/1"
UNITS = {"spans": "ms", "latency": "ms", "rate": "requests/s", "duration": "s"}
COMPONENTS = {"cpu_ms": "api.cpu_ms", "cache_hit_ms": "cache.hit_ms", "cache_miss_read_ms": "cache.miss_read_ms", "db_write_ms": "database.write_ms"}
MIN_SPANS = 200                    # per component, in the calibration windows
MIN_CALIBRATION_WINDOWS, MIN_VALIDATION_WINDOWS, MIN_TEST_WINDOWS = 2, 2, 1
MAX_WINDOWS, MAX_SPANS_PER_WINDOW = 200, 5000
P95_TARGET = 0.20                  # relative error on validation loads; an aim, not a promise
IDENTIFIED_HALF_WIDTH = 0.10       # a parameter whose 95% interval is wider than ±10% of its value is reported as weakly identified
HEAVY_TAIL_MARGIN = 0.02           # nats per sample by which a log-normal must beat the chosen family before the fit is called a mismatch
STATES = ("uncalibrated", "calibrated", "validated", "degraded", "unsupported")


class DatasetError(ValueError):
    """The dataset cannot be used as written."""


# ---------------------------------------------------------------------------------------------- datasets
def _finite(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def check_dataset(dataset) -> None:
    if not isinstance(dataset, dict) or dataset.get("schema") != SCHEMA:
        raise DatasetError(f"a dataset declares schema {SCHEMA!r}")
    if dataset.get("origin") not in ("generated", "measured"):
        raise DatasetError('a dataset declares its origin: "generated" or "measured"')
    if dataset["origin"] == "generated" and not isinstance(dataset.get("generator"), dict):
        raise DatasetError("a generated dataset names its generator")
    if dataset["origin"] == "measured" and "generator" in dataset:
        raise DatasetError("a dataset that names a generator is not measured")
    if not isinstance(dataset.get("source"), str) or not dataset["source"].strip():
        raise DatasetError("a dataset names its source")
    if dataset.get("units") != UNITS:
        raise DatasetError(f"units must be exactly {UNITS}; convert before importing")
    windows = dataset.get("windows")
    if not isinstance(windows, list) or not windows or len(windows) > MAX_WINDOWS:
        raise DatasetError(f"a dataset has between 1 and {MAX_WINDOWS} windows")
    last = -math.inf
    for i, w in enumerate(windows):
        def bad(why: str, i=i) -> DatasetError:
            return DatasetError(f"window {i}: {why}")
        if not isinstance(w, dict) or not _finite(w.get("start_s")) or not _finite(w.get("duration_s")) or w["duration_s"] <= 0:
            raise bad("needs start_s and a positive duration_s")
        if w["start_s"] < last:
            raise bad("windows are in time order and do not overlap")
        last = w["start_s"] + w["duration_s"]
        if w.get("missing") is True:
            continue
        if not _finite(w.get("arrival_rate_rps")) or w["arrival_rate_rps"] <= 0 or not isinstance(w.get("api_pods"), int) or isinstance(w["api_pods"], bool) or w["api_pods"] < 1:
            raise bad("needs a positive arrival_rate_rps and a whole number of api_pods")
        latency = w.get("latency_ms")
        if not isinstance(latency, dict) or not all(_finite(latency.get(p)) and latency[p] >= 0 for p in ("p50", "p95", "p99")) \
                or not latency["p50"] <= latency["p95"] <= latency["p99"]:
            raise bad("needs latency_ms with ordered p50, p95 and p99")
        if not _finite(w.get("throughput_rps")) or w["throughput_rps"] < 0:
            raise bad("needs throughput_rps")
        spans = w.get("spans", {})
        if not isinstance(spans, dict) or set(spans) - set(COMPONENTS):
            raise bad(f"spans are keyed by {sorted(COMPONENTS)}")
        for name, values in spans.items():
            if not isinstance(values, list) or len(values) > MAX_SPANS_PER_WINDOW or not all(_finite(v) and v >= 0 for v in values):
                raise bad(f"spans.{name} is a list of at most {MAX_SPANS_PER_WINDOW} non-negative numbers")
        for name in ("cache_hits", "cache_misses"):
            if name in w and (not isinstance(w[name], int) or isinstance(w[name], bool) or w[name] < 0):
                raise bad(f"{name} is a count")
        counts = w.get("arrival_counts_per_s")
        if counts is not None and (not isinstance(counts, list) or len(counts) > 7200 or not all(isinstance(c, int) and not isinstance(c, bool) and c >= 0 for c in counts)):
            raise bad("arrival_counts_per_s is a list of counts")


def dataset_digest(dataset: dict) -> str:
    return hashlib.sha256(json.dumps(dataset, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:32]


def _at_load(config: dict, rate: float, pods: int, duration: float, warmup: float) -> dict:
    return apply_overrides(config, {"api.ready_pods": pods, "workload.duration_s": duration, "workload.warmup_s": warmup,
                                    "workload.segments": [{"start_s": 0, "rate_rps": rate}]})


def _observe(config: dict, rate: float, pods: int, duration: float, warmup: float, seed: int) -> dict:
    out = simulate(_at_load(config, rate, pods, duration, warmup), seed=seed)
    latency = out["metrics"]["latency_ms"]
    return {"p50": latency["p50"], "p95": latency["p95"], "p99": latency["p99"], "throughput_rps": out["counters"]["completed"] / duration}


DEFAULT_PLAN = (  # (requests/s, API pods, regime); in time order, so the later windows are the ones held back
    (30, 4, "steady"), (45, 4, "steady"), (55, 4, "steady"), (40, 4, "steady"),
    (50, 4, "steady"), (60, 5, "shifted demand"),
    (52, 4, "steady"), (95, 6, "unseen burst"),
)


def generate_observations(truth: dict, *, seed: int = 0, plan=DEFAULT_PLAN, duration_s: float = 240.0, warmup_s: float = 30.0,
                          requests_sampled: int = 500, span_family: str = "gamma", missing: tuple[int, ...] = ()) -> dict:
    """A dataset drawn from a known configuration, for testing calibration against ground truth. Spans are sampled from
    the truth's stage-time distributions (`span_family="lognormal"` gives them a heavier tail than the model can
    represent); window latencies come from simulating the truth. The result is labelled generated and can never be
    declared measured without editing it."""
    if span_family not in ("gamma", "lognormal"):
        raise ValueError('span_family is "gamma" or "lognormal"')
    rng = np.random.default_rng(seed)
    cv = float(truth["service_time_cv"])
    means = {"cpu_ms": truth["api"]["cpu_ms"], "cache_hit_ms": truth["cache"]["hit_ms"], "cache_miss_read_ms": truth["cache"]["miss_read_ms"],
             "db_write_ms": truth["database"]["write_ms"]}

    def draw(mean: float, size: int) -> list[float]:
        if size == 0 or mean <= 0:
            return []
        if span_family == "gamma":
            shape = 1.0 / cv ** 2
            values = rng.gamma(shape, mean / shape, size)
        else:
            sigma = math.sqrt(math.log(1 + (2.5 * cv) ** 2))
            values = rng.lognormal(math.log(mean) - sigma ** 2 / 2, sigma, size)
        return [round(float(v), 4) for v in values]

    windows, at = [], 0.0
    for i, (rate, pods, regime) in enumerate(plan):
        window: dict = {"index": i, "start_s": at, "duration_s": duration_s, "regime": regime}
        at += duration_s
        if i in missing:
            windows.append(window | {"missing": True})
            continue
        hits = int(rng.binomial(requests_sampled, truth["cache"]["hit_rate"]))
        observed = _observe(truth, rate, pods, duration_s, warmup_s, seed=seed * 1000 + i)
        windows.append(window | {
            "arrival_rate_rps": float(rate), "api_pods": int(pods), "throughput_rps": round(observed["throughput_rps"], 4),
            "latency_ms": {p: round(observed[p], 4) for p in ("p50", "p95", "p99")},
            "cache_hits": hits, "cache_misses": requests_sampled - hits,
            "arrival_counts_per_s": [int(c) for c in rng.poisson(rate, int(duration_s))],
            "spans": {"cpu_ms": draw(means["cpu_ms"], requests_sampled), "db_write_ms": draw(means["db_write_ms"], requests_sampled),
                      "cache_hit_ms": draw(means["cache_hit_ms"], hits), "cache_miss_read_ms": draw(means["cache_miss_read_ms"], requests_sampled - hits)}})
    return {"schema": SCHEMA, "origin": "generated", "source": "aci.twin.calibrate.generate_observations",
            "generator": {"truth_config_digest": digest(truth), "seed": seed, "span_family": span_family, "model_version": MODEL_VERSION},
            "units": dict(UNITS), "collection": {"interval_s": duration_s, "warmup_s": warmup_s, "bias": "none: sampled from the generating distributions",
                                                "workload": "single booking path"},
            "windows": windows}


# ---------------------------------------------------------------------------------------------- estimation
def split_windows(dataset: dict, fractions: tuple[float, float] = (0.5, 0.25)) -> dict[str, list[int]]:
    """Usable windows in time order: the first share calibrates, the next validates, the rest is the held-out test."""
    usable = [i for i, w in enumerate(dataset["windows"]) if not w.get("missing")]
    a = max(1, round(len(usable) * fractions[0]))
    b = max(a + 1, round(len(usable) * (fractions[0] + fractions[1])))
    return {"calibration": usable[:a], "validation": usable[a:b], "test": usable[b:]}


def _estimate(samples: list[float]) -> dict:
    n = len(samples)
    mean = statistics.fmean(samples)
    sd = statistics.stdev(samples) if n > 1 else 0.0
    half = 1.96 * sd / math.sqrt(n)
    return {"n": n, "value": mean, "ci95": [max(0.0, mean - half), mean + half], "cv": sd / mean if mean > 0 else 0.0,
            "identified": mean > 0 and half / mean <= IDENTIFIED_HALF_WIDTH}


def _wilson(successes: int, n: int) -> list[float]:
    z, p = 1.96, successes / n
    centre, half = (p + z * z / (2 * n)) / (1 + z * z / n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [max(0.0, centre - half), min(1.0, centre + half)]


def _family_scores(fit: dict[str, dict], held: dict[str, list[float]]) -> dict:
    """Mean log-likelihood per sample, on validation spans, of each family with the calibration windows' moments."""
    totals, n = {"gamma": 0.0, "exponential": 0.0, "lognormal": 0.0}, 0
    for name, values in held.items():
        mean, cv = fit[name]["value"], max(0.05, fit[name]["cv"])
        x = np.maximum(np.array(values, dtype=float), 1e-9)
        if len(x) < 30 or mean <= 0:
            continue
        shape = 1.0 / cv ** 2
        sigma = math.sqrt(math.log(1 + cv ** 2))
        totals["gamma"] += float(stats.gamma.logpdf(x, shape, scale=mean / shape).sum())
        totals["exponential"] += float(stats.expon.logpdf(x, scale=mean).sum())
        totals["lognormal"] += float(stats.lognorm.logpdf(x, sigma, scale=mean * math.exp(-sigma ** 2 / 2)).sum())
        n += len(x)
    return {k: (v / n if n else None) for k, v in totals.items()} | {"samples": n}


def _drawn(config: dict, parameters: dict, draw: int) -> dict:
    """The configuration with each estimated mean and the hit rate drawn once from its sampling distribution, so that a
    set of runs spreads over what the data leaves uncertain and not only over the simulator's own randomness."""
    rng = random.Random(f"parameters/{draw}")
    out = copy.deepcopy(config)
    for key in (*COMPONENTS.values(), "cache.hit_rate"):
        low, high = parameters[key]["ci95"]
        section, name = key.split(".")
        value = rng.gauss(parameters[key]["value"], (high - low) / 3.92)
        out[section][name] = min(1.0, max(0.0, value)) if key == "cache.hit_rate" else max(0.1, value)
    return out


def _predict(config: dict, parameters: dict, window: dict, seeds: int, warmup: float) -> dict:
    runs = [_observe(_drawn(config, parameters, s), window["arrival_rate_rps"], window["api_pods"], window["duration_s"], warmup, seed=7000 + s)
            for s in range(seeds)]
    return {metric: {"median": statistics.median(r[metric] for r in runs), "low": min(r[metric] for r in runs), "high": max(r[metric] for r in runs)}
            for metric in ("p50", "p95", "p99", "throughput_rps")}


def _compare(config: dict, parameters: dict, window: dict, seeds: int, warmup: float, envelope: dict) -> dict:
    predicted = _predict(config, parameters, window, seeds, warmup)
    observed = {**window["latency_ms"], "throughput_rps": window["throughput_rps"]}
    inside = envelope["arrival_rate_rps"][0] <= window["arrival_rate_rps"] <= envelope["arrival_rate_rps"][1] \
        and envelope["api_pods"][0] <= window["api_pods"] <= envelope["api_pods"][1]
    return {"window": window.get("index"), "regime": window.get("regime"), "arrival_rate_rps": window["arrival_rate_rps"], "api_pods": window["api_pods"],
            "inside_validity_envelope": inside, "observed": observed, "predicted": predicted,
            "relative_error": {m: (abs(predicted[m]["median"] - observed[m]) / observed[m] if observed[m] else None) for m in observed},
            "inside_predicted_range": {m: predicted[m]["low"] <= observed[m] <= predicted[m]["high"] for m in observed}}


def _summary(rows: list[dict], seeds: int) -> dict[str, Any]:
    errors = [r["relative_error"]["p95"] for r in rows if r["relative_error"]["p95"] is not None]
    hits = [r["inside_predicted_range"][m] for r in rows for m in ("p50", "p95", "p99")]
    return {"windows": len(rows), "p95_relative_error_max": max(errors) if errors else None, "p95_relative_error_mean": statistics.fmean(errors) if errors else None,
            "range_coverage": sum(hits) / len(hits) if hits else None, "range_nominal_coverage": (seeds - 1) / (seeds + 1),
            "range_is": f"lowest to highest of {seeds} runs, each with its own seed and its own draw of the estimated parameters"}


def calibrate(dataset: dict, base_config: dict, *, seeds: int = 9, sensitivity: bool = True) -> dict:
    """Fit the base configuration's stage times, cache hit rate and variability to the calibration windows, choose the
    service-time family on the validation windows and decide the model's state from validation error. Returns the
    calibration report; the test windows are named in it and not read."""
    check_dataset(dataset)
    if not 3 <= seeds <= 25:
        raise ValueError("seeds is between 3 and 25")
    split = split_windows(dataset)
    windows = dataset["windows"]
    warmup = float(dataset.get("collection", {}).get("warmup_s", 0.0))
    warnings: list[str] = []
    report: dict = {"model_version": MODEL_VERSION, "base_config_digest": digest(base_config),
                    "data": {"origin": dataset["origin"], "source": dataset["source"], "dataset_digest": dataset_digest(dataset), "split": split,
                             "split_rule": "by time: first half calibrates, next quarter validates, the rest is the held-out test",
                             "missing_windows": [i for i, w in enumerate(windows) if w.get("missing")],
                             "regimes": {part: sorted({str(windows[i].get("regime")) for i in indices}) for part, indices in split.items()},
                             "collection": dataset.get("collection")},
                    "warnings": warnings, "target": {"p95_relative_error": P95_TARGET, "note": "an aim on validation loads, not a guarantee"}}

    def unsupported(reason: str) -> dict:
        return report | {"state": "unsupported", "reason": reason, "model_id": hashlib.sha256((report["data"]["dataset_digest"] + reason).encode()).hexdigest()[:16]}

    if len(split["calibration"]) < MIN_CALIBRATION_WINDOWS or len(split["validation"]) < MIN_VALIDATION_WINDOWS or len(split["test"]) < MIN_TEST_WINDOWS:
        return unsupported(f"too few usable windows: {len(split['calibration'])} to calibrate, {len(split['validation'])} to validate, {len(split['test'])} held out; "
                           f"needs {MIN_CALIBRATION_WINDOWS}, {MIN_VALIDATION_WINDOWS} and {MIN_TEST_WINDOWS}")
    pooled = {name: [v for i in split["calibration"] for v in windows[i].get("spans", {}).get(name, [])] for name in COMPONENTS}
    short = sorted(name for name, values in pooled.items() if len(values) < MIN_SPANS)
    if short:
        return unsupported(f"too few stage-time samples in the calibration windows for {short}: each needs {MIN_SPANS}")
    hits = sum(windows[i].get("cache_hits", 0) for i in split["calibration"])
    misses = sum(windows[i].get("cache_misses", 0) for i in split["calibration"])
    if hits + misses < MIN_SPANS:
        return unsupported(f"too few cache observations in the calibration windows: {hits + misses}, needs {MIN_SPANS}")

    fit = {name: _estimate(values) for name, values in pooled.items()}
    hit_rate = hits / (hits + misses)
    parameters: dict[str, Any] = {COMPONENTS[name]: {k: fit[name][k] for k in ("value", "ci95", "n", "identified")} | {"unit": "ms", "method": "sample mean, normal interval"}
                  for name in COMPONENTS}
    interval = _wilson(hits, hits + misses)
    parameters["cache.hit_rate"] = {"value": hit_rate, "ci95": interval, "n": hits + misses, "unit": "fraction", "method": "proportion, Wilson interval",
                                    "identified": (interval[1] - interval[0]) / 2 <= IDENTIFIED_HALF_WIDTH}
    share = {"cpu_ms": fit["cpu_ms"]["value"], "cache_hit_ms": hit_rate * fit["cache_hit_ms"]["value"],
             "cache_miss_read_ms": (1 - hit_rate) * fit["cache_miss_read_ms"]["value"], "db_write_ms": fit["db_write_ms"]["value"]}
    cv = sum(share[name] * fit[name]["cv"] for name in COMPONENTS) / sum(share.values())
    spread = max(f["cv"] for f in fit.values()) - min(f["cv"] for f in fit.values())
    parameters["service_time_cv"] = {"value": cv, "per_stage": {name: fit[name]["cv"] for name in COMPONENTS}, "unit": "ratio",
                                     "method": "stage coefficients of variation weighted by each stage's share of the mean service time",
                                     "identified": spread <= 0.3, "n": sum(f["n"] for f in fit.values())}
    if spread > 0.3:
        warnings.append(f"stage variabilities differ by {spread:.2f}; the model has one coefficient of variation for every stage")
    for key, p in parameters.items():
        if not p["identified"] and key != "service_time_cv":
            warnings.append(f"{key} is weakly identified: its 95% interval is wider than ±{IDENTIFIED_HALF_WIDTH:.0%} of its value ({p['n']} samples)")

    held = {name: [v for i in split["validation"] for v in windows[i].get("spans", {}).get(name, [])] for name in COMPONENTS}
    scores = _family_scores(fit, held)
    usable = {k: scores[k] for k in ("gamma", "exponential") if scores[k] is not None}
    family = max(usable, key=lambda k: usable[k]) if usable else "gamma"
    mismatch = bool(usable) and scores["lognormal"] is not None and scores["lognormal"] - usable[family] > HEAVY_TAIL_MARGIN
    distribution = {"chosen": family, "chosen_on": "validation windows, by mean log-likelihood per sample", "mean_log_likelihood": scores,
                    "candidates_the_model_can_run": ["gamma", "exponential"], "reference_only": ["lognormal"], "structure_mismatch": mismatch}
    if not usable:
        warnings.append("no stage-time samples in the validation windows: the service-time family was not compared and gamma is assumed")
    if mismatch:
        warnings.append("a log-normal describes the stage times better than any family the model can run: tail latencies will be underestimated")

    counts = [windows[i]["arrival_counts_per_s"] for i in split["calibration"] if windows[i].get("arrival_counts_per_s")]
    dispersion = statistics.fmean(statistics.pvariance(c) / statistics.fmean(c) for c in counts if statistics.fmean(c) > 0) if counts else None
    arrivals = {"index_of_dispersion": dispersion, "assumed": "poisson", "checked": dispersion is not None}
    if dispersion is None:
        warnings.append("no per-second arrival counts: the Poisson arrival assumption was not checked")
    elif not 0.7 <= dispersion <= 1.3:
        warnings.append(f"arrivals have index of dispersion {dispersion:.2f}; the model assumes Poisson arrivals (1.0), so queueing is {'under' if dispersion > 1 else 'over'}estimated")

    fitted = [windows[i] for i in split["calibration"] + split["validation"]]
    envelope = {"arrival_rate_rps": [min(w["arrival_rate_rps"] for w in fitted), max(w["arrival_rate_rps"] for w in fitted)],
                "api_pods": [min(w["api_pods"] for w in fitted), max(w["api_pods"] for w in fitted)],
                "meaning": "loads seen while calibrating and validating; a prediction outside it is an extrapolation"}
    try:
        config = apply_overrides(base_config, {COMPONENTS[name]: fit[name]["value"] for name in COMPONENTS}
                                 | {"cache.hit_rate": hit_rate, "service_time_cv": min(3.0, max(0.05, cv)), "service_time_distribution": family})
    except ConfigError as exc:
        return unsupported(f"the estimates are outside what the model accepts: {exc}")
    config["calibration"] = {"status": "calibrated", "evidence": f"dataset {report['data']['dataset_digest']} ({dataset['origin']})",
                             "valid_arrival_rate_rps": envelope["arrival_rate_rps"], "valid_api_pods": envelope["api_pods"]}

    rows = [_compare(config, parameters, windows[i], seeds, warmup, envelope) for i in split["validation"]]
    validation: dict[str, Any] = _summary(rows, seeds) | {"rows": rows}
    passed = validation["p95_relative_error_max"] is not None and validation["p95_relative_error_max"] <= P95_TARGET and not mismatch
    state = "validated" if passed else "calibrated"
    config["calibration"]["status"] = state
    sens = []
    if sensitivity:
        hardest = max((windows[i] for i in split["validation"]), key=lambda w: w["arrival_rate_rps"] / w["api_pods"])
        centre = _observe(config, hardest["arrival_rate_rps"], hardest["api_pods"], hardest["duration_s"], warmup, seed=7000)["p95"]
        for key in (*COMPONENTS.values(), "cache.hit_rate"):
            low, high = parameters[key]["ci95"]
            moved = []
            for bound in (low, high):
                section, name = key.split(".")
                bounded = copy.deepcopy(config)
                bounded[section][name] = max(bound, 0.1) if key == "database.write_ms" else bound
                moved.append(_observe(bounded, hardest["arrival_rate_rps"], hardest["api_pods"], hardest["duration_s"], warmup, seed=7000)["p95"])
            sens.append({"parameter": key, "p95_ms_at_interval_low": moved[0], "p95_ms_at_interval_high": moved[1],
                         "p95_change_fraction": (max(moved) - min(moved)) / centre if centre else None})
        sens.sort(key=lambda r: -(r["p95_change_fraction"] or 0))
    body: dict[str, Any] = report | {"state": state, "parameters": parameters, "distribution": distribution, "arrivals": arrivals, "validity_envelope": envelope,
                     "validation": validation, "sensitivity": {"at": "the validation window with the highest load per pod", "rows": sens},
                     "config": config, "config_digest": digest(config),
                     "not_estimated": ["api.concurrency_per_pod", "database.concurrent_queries", "api.readiness_delay_s", "database.failover_time_s",
                                       "workers.rate_per_worker_rps", "retries.*", "price_table"],
                     "not_estimated_note": "kept from the base configuration; failure, recovery, readiness and cost parameters need their own observations"}
    return body | {"model_id": hashlib.sha256((body["data"]["dataset_digest"] + body["config_digest"]).encode()).hexdigest()[:16]}


def evaluate_heldout(model: dict, dataset: dict, *, seeds: int = 9) -> dict:
    """Compare a fixed model with the test windows it never saw. Windows outside the validity envelope are reported
    apart: they show how the model extrapolates and do not count towards the pass."""
    check_dataset(dataset)
    if model.get("state") not in ("calibrated", "validated", "degraded") or dataset_digest(dataset) != model["data"]["dataset_digest"]:
        raise DatasetError("held-out evaluation needs a fitted model and the dataset it was fitted on")
    warmup = float(dataset.get("collection", {}).get("warmup_s", 0.0))
    rows = [_compare(model["config"], model["parameters"], dataset["windows"][i], seeds, warmup, model["validity_envelope"]) for i in model["data"]["split"]["test"]]
    inside, outside = [r for r in rows if r["inside_validity_envelope"]], [r for r in rows if not r["inside_validity_envelope"]]
    summary = _summary(inside, seeds)
    worst = summary["p95_relative_error_max"]
    passed = None if not inside or worst is None else bool(worst <= P95_TARGET)
    return {"model_id": model["model_id"], "data_origin": model["data"]["origin"], "inside_envelope": summary | {"rows": inside},
            "outside_envelope": _summary(outside, seeds) | {"rows": outside, "note": "extrapolation: reported, not counted"},
            "passed": passed, "state_after": model["state"] if passed in (True, None) else "degraded",
            "note": "no test window lies inside the validity envelope, so nothing was decided" if passed is None else None}


def gate(model: dict | None, *, arrival_rate_rps: float, api_pods: int, heldout: dict | None = None) -> dict:
    """Whether this model may support a high-risk recommendation at this load. Every reason that blocks is listed."""
    reasons = []
    if model is None or model.get("state") != "validated":
        reasons.append(f"the model is {model.get('state') if model else 'uncalibrated'}, not validated")
    if model is not None and model.get("data", {}).get("origin") != "measured":
        reasons.append("the model was fitted to generated data, not to measurements")
    if heldout is None or heldout.get("passed") is not True:
        reasons.append("no held-out evaluation inside the validity envelope has passed")
    envelope = (model or {}).get("validity_envelope")
    if envelope and not (envelope["arrival_rate_rps"][0] <= arrival_rate_rps <= envelope["arrival_rate_rps"][1] and envelope["api_pods"][0] <= api_pods <= envelope["api_pods"][1]):
        reasons.append(f"{arrival_rate_rps:g} requests/s on {api_pods} pods is outside the loads the model was validated for")
    return {"high_risk_recommendations_allowed": not reasons, "reasons": reasons}


# ---------------------------------------------------------------------------------------------- registry
def register(db: Database, tenant_id: str, actor: str, model: dict, now: str) -> dict:
    """Record a calibration run. The same run recorded twice is one row."""
    with db.transaction():
        if db.one("SELECT model_id FROM twin_models WHERE tenant_id = ? AND model_id = ?", (tenant_id, model["model_id"])) is None:
            db.insert("twin_models", {"tenant_id": tenant_id, "model_id": model["model_id"], "state": model["state"], "data_origin": model["data"]["origin"],
                                      "dataset_digest": model["data"]["dataset_digest"], "created_at": now, "created_by": actor,
                                      "document": json.dumps(model, sort_keys=True), "heldout": None})
    found = get(db, tenant_id, model["model_id"])
    assert found is not None
    return found


def record_heldout(db: Database, tenant_id: str, model_id: str, heldout: dict) -> dict:
    with db.transaction():
        row = get(db, tenant_id, model_id)
        if row is None:
            raise KeyError(model_id)
        db.execute("UPDATE twin_models SET heldout = ?, state = ? WHERE tenant_id = ? AND model_id = ?",
                   (json.dumps(heldout, sort_keys=True), heldout["state_after"], tenant_id, model_id))
    found = get(db, tenant_id, model_id)
    assert found is not None
    return found


def get(db: Database, tenant_id: str, model_id: str) -> dict | None:
    row = db.one("SELECT * FROM twin_models WHERE tenant_id = ? AND model_id = ?", (tenant_id, model_id))
    if row is None:
        return None
    return {"model_id": row["model_id"], "state": row["state"], "data_origin": row["data_origin"], "dataset_digest": row["dataset_digest"],
            "created_at": row["created_at"], "created_by": row["created_by"], "report": json.loads(row["document"]) | {"state": row["state"]},
            "heldout": json.loads(row["heldout"]) if row["heldout"] else None}


def listing(db: Database, tenant_id: str) -> list[dict]:
    return db.query("SELECT model_id, state, data_origin, dataset_digest, created_at, created_by FROM twin_models WHERE tenant_id = ? ORDER BY created_at, model_id", (tenant_id,))
