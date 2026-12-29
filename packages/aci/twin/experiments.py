"""Experiments: one reproducible simulation run, the four-controller benchmark, and their storage as async jobs.

Everything a run needs is in its manifest: scenario and snapshot ids, configuration digest, model versions,
controller description, seeds, demand-history reference and the fixture-pack digest. Re-running the manifest gives
the same numbers (tests assert this).
"""

from __future__ import annotations

import json
import random
import statistics
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from ucio.identity import opaque_id
from ucio.temporal import parse_ts

from ..api import service
from ..ingestion.envelope import Ref
from ..store import metrics as metric_store
from ..store.db import Database
from . import config as cfg
from . import controllers, plans, scenario
from .des import Stopped, check_interventions, simulate
from .forecast import MODEL_REVISION as FORECAST_REVISION

MAX_SEEDS = 20
MAX_JOB_SECONDS = 300.0
DEMAND_SERIES = "http.server.request.rate"
SUMMARY_METRICS = ("capacity_seconds", "p50_ms", "p95_ms", "p99_ms", "failed_request_fraction", "time_outside_slo_s",
                   "max_confirmation_queue_age_s", "time_to_recover_s", "scale_events", "modeled_cost")


def demand_history(db: Database, tenant: str, snapshot: dict, step_s: float) -> dict:
    """Demand observed before the scenario's start. The scenario replays the hour of the snapshot from its top, so
    history is every point of the booking request-rate series earlier than that and known at the snapshot."""
    booking = Ref(provider="catalog", native_kind="catalog/Microservice", native_id="booking-api").resource_id(tenant)
    series = [s for s in metric_store.list_series(db, tenant, booking) if s["name"] == DEMAND_SERIES]
    if not series:
        return {"available": False, "values": [], "reason": "no request-rate series is linked to the booking service"}
    as_of = parse_ts(snapshot["as_of"])
    start = as_of.replace(minute=0, second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = [r for r in db.query("SELECT ts, value, received_at FROM metric_points WHERE tenant_id = ? AND series_id = ? AND ts < ? ORDER BY ts",
                                (tenant, series[0]["series_id"], service.norm_ts(start))) if r["received_at"] <= snapshot["known_at"]]
    values = [r["value"] for r in rows]
    return {"available": bool(values), "values": values, "series_id": series[0]["series_id"], "unit": series[0]["unit"],
            "origin": series[0]["origin"], "first_ts": rows[0]["ts"] if rows else None, "last_ts": rows[-1]["ts"] if rows else None,
            "points": len(values), "scenario_start": start, "step_s": step_s}


def summarize(result: dict) -> dict:
    m = result["metrics"]
    return {"capacity_seconds": m["capacity_seconds"], "p50_ms": m["latency_ms"]["p50"], "p95_ms": m["latency_ms"]["p95"],
            "p99_ms": m["latency_ms"]["p99"], "failed_request_fraction": m["failed_request_fraction"],
            "time_outside_slo_s": m["time_outside_slo_s"], "max_confirmation_queue_age_s": m["max_confirmation_queue_age_s"],
            "time_to_recover_s": m["time_to_recover_s"], "scale_events": m["scale_events"], "modeled_cost": m["modeled_cost"]["amount"],
            "accept_slo_met": m["accept_slo_met"], "confirmation_slo_met": m["confirmation_slo_met"]}


def run_once(config: dict, *, controller: str = "fixed", seed: int = 1, interventions=(), history: list[float] | None = None,
             options: dict | None = None, should_stop=None) -> dict:
    ctl = controllers.build(controller, config, history, **(options or {}))
    result = simulate(config, seed=seed, controller=ctl, interventions=list(interventions), should_stop=should_stop)
    result["controller"] = ctl.describe()
    if hasattr(ctl, "trace"):
        result["controller"]["decision_trace"] = ctl.trace[:200]
    return result


def paired(values: list[float], baseline: list[float], seed: int = 0, resamples: int = 2000) -> dict:
    """Mean paired difference (candidate − baseline, same seeds) with a bootstrap 95% interval."""
    pairs = [(v, b) for v, b in zip(values, baseline, strict=True) if v is not None and b is not None]
    if not pairs:
        return {"n": 0, "mean": None, "ci95": None, "note": "no comparable pairs"}
    diffs = [v - b for v, b in pairs]
    mean = statistics.fmean(diffs)
    if len(diffs) < 3:
        return {"n": len(diffs), "mean": mean, "ci95": None, "note": "fewer than three matched seeds: no interval reported"}
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choices(diffs, k=len(diffs))) for _ in range(resamples))
    return {"n": len(diffs), "mean": mean, "ci95": [means[int(0.025 * resamples)], means[int(0.975 * resamples) - 1]],
            "method": f"paired bootstrap, {resamples} resamples"}


TIMELINE_METRICS = ("p95_ms", "confirmation_queue", "ready_pods", "arrival_rps")
REFUSAL_REASONS = {"rejected": "refused at admission (queue full)", "timed_out": "timed out waiting", "failed": "failed while being served"}


def _timeline(per_seed: list[list[dict]]) -> list[dict]:
    """One row per reporting interval every seed reached: mean, lowest and highest seed for each metric."""
    out = []
    for rows in zip(*per_seed, strict=False):                      # a stopped run is shorter: only shared intervals are kept
        point: dict[str, Any] = {"t": rows[0]["t"], "seeds": len(rows)}
        for key in TIMELINE_METRICS:
            seen = [r[key] for r in rows if r[key] is not None]
            point[key] = {"mean": round(statistics.fmean(seen), 3), "min": round(min(seen), 3), "max": round(max(seen), 3)} if seen else None
        out.append(point)
    return out


def _refusals(per_seed: list[list[dict]]) -> dict:
    """Requests not served, by reason, as a mean count per run and as a share of arrivals."""
    arrivals = statistics.fmean(sum(r["arrivals"] for r in rows) for rows in per_seed) if per_seed else 0.0
    out: dict[str, Any] = {"arrivals_per_run": arrivals, "reasons": {}}
    for key, label in REFUSAL_REASONS.items():
        mean = statistics.fmean(sum(r[key] for r in rows) for rows in per_seed) if per_seed else 0.0
        out["reasons"][key] = {"label": label, "mean_per_run": mean, "share_of_arrivals": (mean / arrivals) if arrivals else None}
    return out


def benchmark(config: dict, *, history: list[float] | None, seeds: list[int], interventions=(), should_stop=None, progress=None) -> dict:
    """Same workload, initial state, observation delay, bounds, startup delay and seeds for every controller."""
    if not seeds or len(seeds) > MAX_SEEDS:
        raise cfg.ConfigError(f"between 1 and {MAX_SEEDS} seeds are required")
    budget = cfg.connection_budget(config)
    assert budget.max_api_pods is not None   # worker pools are counted (workers_known defaults to True)
    peak = min(config["api"]["max_replicas"], budget.max_api_pods)
    arms: list[tuple[str, dict, str, dict]] = [("fixed", config, "fixed", {}),
            ("fixed-peak", cfg.apply_overrides(config, {"api.ready_pods": peak}), "fixed", {}),
            ("reactive", config, "reactive", {}), ("forecast", config, "forecast", {}), ("mpc", config, "mpc", {})]
    runs: dict[str, list[dict]] = {}
    series_by_arm: dict[str, list[list[dict]]] = {}
    descriptions = {}
    done, total = 0, len(arms) * len(seeds)
    for name, arm_config, kind, options in arms:
        runs[name] = []
        for seed in seeds:
            result = run_once(arm_config, controller=kind, seed=seed, interventions=interventions, history=history, options=options,
                              should_stop=should_stop)
            descriptions[name] = result["controller"] | {"initial_replicas": arm_config["api"]["ready_pods"]}
            descriptions[name].pop("decision_trace", None)
            descriptions[name].pop("prediction_residuals", None)      # per run: kept with each seed's row below
            runs[name].append({"seed": seed, **summarize(result), "conservation_holds": result["conservation"]["holds"],
                               **({"prediction_residuals": result["controller"]["prediction_residuals"]}
                                  if "prediction_residuals" in result["controller"] else {})})
            series_by_arm.setdefault(name, []).append(result["series"])
            done += 1
            if progress:
                progress(done, total)
    table = []
    for name, rows in runs.items():
        entry: dict[str, Any] = {"controller": name, "runs": len(rows),
                 "accept_slo_met_runs": sum(r["accept_slo_met"] for r in rows), "confirmation_slo_met_runs": sum(r["confirmation_slo_met"] for r in rows)}
        for key in SUMMARY_METRICS:
            seen = [r[key] for r in rows if r[key] is not None]
            entry[key] = {"mean": statistics.fmean(seen) if seen else None, "min": min(seen) if seen else None,
                          "max": max(seen) if seen else None, "n": len(seen)}
        entry["meets_all_objectives"] = entry["accept_slo_met_runs"] == len(rows) and entry["confirmation_slo_met_runs"] == len(rows)
        table.append(entry)
    comparisons = {}
    for base in ("fixed", "fixed-peak"):
        comparisons[f"vs_{base}"] = {
            name: {key: paired([r[key] for r in runs[name]], [r[key] for r in runs[base]])
                   for key in ("capacity_seconds", "p95_ms", "failed_request_fraction", "time_outside_slo_s", "modeled_cost")}
            for name in runs if name != base}
    feasible = [e for e in table if e["meets_all_objectives"]]
    cheapest = min(feasible, key=lambda e: e["capacity_seconds"]["mean"]) if feasible else None
    return {"kind": "benchmark", "seeds": seeds, "controllers": descriptions, "summary": table, "runs": runs,
            "paired_differences": comparisons,
            "timelines": {name: _timeline(per_seed) for name, per_seed in series_by_arm.items()},
            "timeline_note": "Per reporting interval: mean over the matched seeds, with the lowest and highest seed as the band. "
                             "The band is the spread of these seeds, not a confidence interval.",
            "refusals": {name: _refusals(per_seed) for name, per_seed in series_by_arm.items()},
            "baselines": {"fixed": "replicas held at the scenario's current value (no action)",
                          "fixed-peak": f"replicas held at {peak}, the largest count the bounds and connection budget allow: the strongest no-scaling baseline"},
            "finding": (f"'{cheapest['controller']}' is the cheapest arm that met both objectives in every seed"
                        if cheapest else "no arm met both objectives in every seed"),
            "cheapest_feasible": cheapest["controller"] if cheapest else None,
            "price_table": config.get("price_table"),
            "notes": ["Synthetic workload and parameters: differences are properties of this model, not measured savings.",
                      "Modelled cost is a hypothetical rate × modelled pod-seconds; it is not a billed amount and counts API pods only.",
                      "'reactive' is a Python approximation of HPA behaviour, not Kubernetes HPA.",
                      "One controller acts per run; none competes with another reconciler."]}


# ------------------------------------------------------------------------------------- storage
class Runner:
    """In-process job runner. One worker thread: jobs run one at a time, are cancellable and have a time budget."""

    def __init__(self, db: Database, clock, synchronous: bool = False, max_seconds: float = MAX_JOB_SECONDS):
        self.db, self.clock, self.synchronous, self.max_seconds = db, clock, synchronous, max_seconds
        self.pool = None if synchronous else ThreadPoolExecutor(max_workers=1, thread_name_prefix="aci-experiment")
        self.futures: dict[str, Future] = {}
        self.lock = threading.Lock()

    def submit(self, tenant: str, actor: str, *, scenario_id: str, kind: str, request: dict, idempotency_key: str | None = None) -> dict:
        sc = scenario.resolve(self.db, tenant, scenario_id)          # NotFound for another tenant's scenario
        request = validate_request(kind, request)
        overrides = request.get("overrides") or {}
        if not isinstance(overrides, dict):
            raise cfg.ConfigError("overrides must be an object of twin parameters")
        config = cfg.apply_overrides(sc["config"], overrides)            # refused with the request, not when the job runs
        if kind == "plan-comparison":
            plans.check_request(config, request.get("weights"), request.get("candidates"))
        body = json.dumps(request, sort_keys=True)
        if idempotency_key:
            prior = self.db.one("SELECT experiment_id, scenario_id, kind, request FROM experiments WHERE tenant_id = ? AND idempotency_key = ?",
                                (tenant, idempotency_key))
            if prior:
                if (prior["scenario_id"], prior["kind"], prior["request"]) != (scenario_id, kind, body):
                    raise service.Conflict("this idempotency key was used for a different experiment request")
                return get(self.db, tenant, prior["experiment_id"]) | {"idempotent_replay": True}
        now = self.clock.now()
        count = self.db.scalar("SELECT COUNT(*) FROM experiments WHERE tenant_id = ?", (tenant,))
        experiment_id = opaque_id("x", tenant, scenario_id, kind, body, str(count))
        self.db.insert("experiments", {"experiment_id": experiment_id, "tenant_id": tenant, "scenario_id": scenario_id, "kind": kind,
                                       "status": "queued", "request": body, "idempotency_key": idempotency_key, "created_by": actor,
                                       "created_at": now})
        if self.synchronous:
            self._run(tenant, experiment_id, sc, kind, request)
        else:
            assert self.pool is not None   # a pool exists whenever the runner is not synchronous
            with self.lock:
                self.futures[experiment_id] = self.pool.submit(self._run, tenant, experiment_id, sc, kind, request)
        return get(self.db, tenant, experiment_id)

    def wait(self, experiment_id: str, timeout: float) -> None:
        future = self.futures.get(experiment_id)
        if future is not None:
            try:
                future.result(timeout=timeout)
            except Exception:   # noqa: BLE001 — the job records its own failure; a wait timeout is not an error
                pass

    def recover(self) -> int:
        """Called once when the service starts. A job still stored as queued or running belongs to a process that no
        longer exists (jobs run in-process, one service per store): mark it failed so nobody waits for it."""
        now = self.clock.now()
        rows = self.db.query("SELECT tenant_id, experiment_id FROM experiments WHERE status IN ('queued', 'running')")
        with self.lock:
            lost = [r for r in rows if r["experiment_id"] not in self.futures]
        for r in lost:
            self._set(r["tenant_id"], r["experiment_id"], status="failed", finished_at=now,
                      error="interrupted: the service stopped before this job finished; submit it again")
        return len(lost)

    def cancel(self, tenant: str, experiment_id: str) -> dict:
        row = get(self.db, tenant, experiment_id)
        if row["status"] in ("queued", "running"):
            self.db.execute("UPDATE experiments SET cancel_requested = 1 WHERE tenant_id = ? AND experiment_id = ?", (tenant, experiment_id))
        return get(self.db, tenant, experiment_id)

    def _set(self, tenant: str, experiment_id: str, **fields) -> None:
        cols = ", ".join(f"{k} = ?" for k in fields)
        self.db.execute(f"UPDATE experiments SET {cols} WHERE tenant_id = ? AND experiment_id = ?", (*fields.values(), tenant, experiment_id))

    def _run(self, tenant: str, experiment_id: str, sc: dict, kind: str, request: dict) -> None:
        started = time.monotonic()

        def should_stop() -> bool:
            if time.monotonic() - started > self.max_seconds:
                return True
            return bool(self.db.scalar("SELECT cancel_requested FROM experiments WHERE tenant_id = ? AND experiment_id = ?", (tenant, experiment_id)))

        if should_stop():
            self._set(tenant, experiment_id, status="canceled", finished_at=self.clock.now())
            return
        self._set(tenant, experiment_id, status="running", started_at=self.clock.now())

        def progress_in(unit: str):
            def report(done: int, total: int) -> None:
                self._set(tenant, experiment_id, progress=json.dumps({"done": done, "total": total, "unit": unit}))
            return report

        try:
            history = demand_history(self.db, tenant, sc["snapshot"], float(sc["config"]["control"]["interval_s"]))
            config = cfg.apply_overrides(sc["config"], request.get("overrides") or {})
            interventions = sc["interventions"] + (request.get("interventions") or [])
            if kind == "run":
                result = run_once(config, controller=request["controller"], seed=request["seed"], interventions=interventions,
                                  history=history["values"], options=request.get("options"), should_stop=should_stop)
                result["summary"] = summarize(result)
            elif kind == "benchmark":
                result = benchmark(config, history=history["values"], seeds=request["seeds"], interventions=interventions, should_stop=should_stop,
                                   progress=progress_in("simulation runs"))
            else:
                result = plans.compare(config, history=history["values"], seeds=request["seeds"], interventions=interventions,
                                       weights=request.get("weights"), candidates=request.get("candidates"), should_stop=should_stop,
                                       progress=progress_in("candidates"))
                progress_in("candidates")(len(result["candidates"]), len(result["candidates"]))
            manifest = {"experiment_id": experiment_id, "kind": kind, "tenant_id": tenant, "scenario_id": sc["scenario_id"],
                        "snapshot": sc["snapshot"], "config_digest": cfg.digest(config), "config": config, "interventions": interventions,
                        "request": request, "model_version": cfg.MODEL_VERSION, "forecast_revision": FORECAST_REVISION,
                        "demand_history": {k: v for k, v in history.items() if k != "values"},
                        "graph_inputs": sc["graph_inputs"], "result_digest": service.sha256(result),
                        "replay": "aci simulate --manifest <this file> reproduces result_digest"}
            self._set(tenant, experiment_id, status="succeeded", result=json.dumps(result, sort_keys=True),
                      manifest=json.dumps(manifest, sort_keys=True), finished_at=self.clock.now())
        except Stopped:
            status = "timed_out" if time.monotonic() - started > self.max_seconds else "canceled"
            self._set(tenant, experiment_id, status=status, finished_at=self.clock.now(),
                      error="time budget exceeded" if status == "timed_out" else "canceled on request")
        except cfg.ConfigError as exc:
            self._set(tenant, experiment_id, status="failed", error=str(exc), finished_at=self.clock.now())
        except Exception as exc:   # noqa: BLE001 — a job must always reach a terminal state
            self._set(tenant, experiment_id, status="failed", error=f"internal error ({type(exc).__name__})", finished_at=self.clock.now())


def validate_request(kind: str, request: dict) -> dict:
    allowed = {"run": {"controller", "seed", "options", "overrides", "interventions"},
               "benchmark": {"seeds", "overrides", "interventions"},
               "plan-comparison": {"seeds", "weights", "candidates", "overrides", "interventions"}}
    if kind not in allowed:
        raise cfg.ConfigError("kind must be run, benchmark or plan-comparison")
    if set(request) - allowed[kind]:
        raise cfg.ConfigError(f"unknown fields for a {kind} experiment: {sorted(set(request) - allowed[kind])}")
    out = dict(request)
    check_interventions(out.get("interventions") or [])          # refused with the request, not when the job runs
    if kind == "run":
        out.setdefault("controller", "fixed")
        out.setdefault("seed", 1)
        if out["controller"] not in controllers.CONTROLLERS:
            raise cfg.ConfigError(f"controller must be one of {list(controllers.CONTROLLERS)}")
        if isinstance(out["seed"], bool) or not isinstance(out["seed"], int) or not (0 <= out["seed"] < 2**31):
            raise cfg.ConfigError("seed must be a non-negative integer")
    else:
        out.setdefault("seeds", [1, 2, 3] if kind == "benchmark" else [1, 2])
        seeds = out["seeds"]
        if not isinstance(seeds, list) or not (1 <= len(seeds) <= MAX_SEEDS) or len(set(seeds)) != len(seeds) or any(
                isinstance(s, bool) or not isinstance(s, int) or not (0 <= s < 2**31) for s in seeds):
            raise cfg.ConfigError(f"seeds must be 1 to {MAX_SEEDS} distinct non-negative integers")
    return out


def get(db: Database, tenant: str, experiment_id: str, *, include_series: bool = True) -> dict:
    row = db.one("SELECT * FROM experiments WHERE tenant_id = ? AND experiment_id = ?", (tenant, experiment_id))
    if row is None:
        raise service.NotFound("experiment not found")
    result = json.loads(row["result"]) if row["result"] else None
    if result and not include_series:
        result.pop("series", None)
    return {"experiment_id": row["experiment_id"], "scenario_id": row["scenario_id"], "kind": row["kind"], "status": row["status"],
            "request": json.loads(row["request"]), "result": result, "manifest": json.loads(row["manifest"]) if row["manifest"] else None,
            "error": row["error"], "created_by": row["created_by"], "created_at": row["created_at"], "started_at": row["started_at"],
            "finished_at": row["finished_at"], "progress": json.loads(row["progress"]) if row["progress"] else None,
            "limitations": (result or {}).get("limitations") or (result or {}).get("notes") or []}


def list_experiments(db: Database, tenant: str, limit: int = 50) -> list[dict]:
    return db.query("SELECT experiment_id, scenario_id, kind, status, created_by, created_at, finished_at FROM experiments "
                    "WHERE tenant_id = ? ORDER BY created_at DESC, experiment_id LIMIT ?", (tenant, min(max(limit, 1), 200)))


def replay(manifest: dict, history: list[float] | None) -> dict:
    """Recompute a stored experiment from its manifest alone (plus the referenced demand history)."""
    kind, request, config = manifest["kind"], manifest["request"], manifest["config"]
    if cfg.digest(config) != manifest["config_digest"]:
        raise cfg.ConfigError("the manifest's configuration does not match its digest")
    if kind == "run":
        result = run_once(config, controller=request["controller"], seed=request["seed"], interventions=manifest["interventions"],
                          history=history, options=request.get("options"))
        result["summary"] = summarize(result)
    elif kind == "benchmark":
        result = benchmark(config, history=history, seeds=request["seeds"], interventions=manifest["interventions"])
    else:
        result = plans.compare(config, history=history, seeds=request["seeds"], interventions=manifest["interventions"],
                               weights=request.get("weights"), candidates=request.get("candidates"))
    digest = service.sha256(result)
    written_by = manifest.get("model_version")
    out = {"result": result, "result_digest": digest, "matches": digest == manifest["result_digest"],
           "model_version": cfg.MODEL_VERSION, "manifest_model_version": written_by, "same_model_version": written_by == cfg.MODEL_VERSION}
    if not out["same_model_version"]:
        out["note"] = (f"The manifest was written by model {written_by}; this is {cfg.MODEL_VERSION}. A different result is expected "
                       "and says nothing about tampering.")
    return out
