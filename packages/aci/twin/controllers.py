"""The four controllers of the benchmark (brief §9). Each sees the same delayed observations and is
bound by the same replica bounds, step limit, readiness delay and connection budget (enforced by the simulator).

    FixedReplicas          — no action
    ReactiveController     — a Python approximation of Kubernetes HPA behaviour. An APPROXIMATION: it is not HPA.
    ForecastController     — sizes for the forecast demand one lead time ahead
    RecedingHorizonController — grid search over bounded targets on the fluid model; only the first step is applied
"""

from __future__ import annotations

import math

from . import config as cfg
from .fluid import run_fluid
from .forecast import SeasonalNaive

DEFAULT_WEIGHTS = {"compute": 1.0, "latency": 4.0, "failed": 6.0, "churn": 0.15, "uncertainty": 0.5}
WEIGHT_UNITS = {
    "compute": "pod-seconds in the horizon ÷ (maximum replicas × horizon seconds)",
    "latency": "fraction of horizon seconds in which utilisation exceeds the ceiling or a backlog exists (stand-in for P95 exceedance)",
    "failed": "requests the fluid model rejects ÷ requests arriving in the horizon",
    "churn": "replica changes in the first step ÷ maximum step",
    "uncertainty": "extra latency cost under the high-demand scenario",
}


class FixedReplicas:
    def __init__(self, replicas: int | None = None):
        self.replicas = replicas
        self.name = "fixed" if replicas is None else f"fixed-{replicas}"

    def decide(self, obs: dict):
        return None

    def describe(self) -> dict:
        return {"name": self.name, "kind": "fixed", "note": "no scaling action"}


class ReactiveController:
    """Utilisation-target scaling: desired = ceil(ready × utilisation ÷ target), with a tolerance band and a
    scale-down stabilisation window. Modelled on the documented HPA algorithm; it is an approximation and does not
    reproduce HPA's metric pipeline, pod-readiness handling or missing-metric rules."""
    name = "reactive"

    def __init__(self, target_utilization: float = 0.6, tolerance: float = 0.1, scale_down_stabilization_s: float = 300.0):
        self.target, self.tolerance, self.window = target_utilization, tolerance, scale_down_stabilization_s
        self.recommendations: list[tuple[float, int]] = []

    def decide(self, obs: dict):
        seen = obs["observed"]
        if seen is None or seen["utilization"] is None:
            return None                                # missing metric: no change
        ratio = seen["utilization"] / self.target
        if seen["queue"] > 0:
            ratio = max(ratio, 1.0 + self.tolerance + 1e-9)   # a backlog means the utilisation metric is saturated
        want = seen["ready"] if abs(ratio - 1.0) <= self.tolerance else math.ceil(seen["ready"] * ratio)
        self.recommendations.append((obs["t"], want))
        self.recommendations = [(t, w) for t, w in self.recommendations if t > obs["t"] - self.window]
        stabilized = max(w for _, w in self.recommendations)   # scale down only to the highest recent recommendation
        return max(want, stabilized) if want < obs["desired"] else want

    def describe(self) -> dict:
        return {"name": self.name, "kind": "reactive", "approximation_of": "Kubernetes HorizontalPodAutoscaler",
                "is_real_hpa": False, "target_utilization": self.target, "tolerance": self.tolerance,
                "scale_down_stabilization_s": self.window,
                "not_modelled": ["metrics-server sampling", "pod readiness and missing-metric rules", "behavior policies"]}


class _DemandModel:
    """Seasonal-naive demand lookup over (history before the run) + (delayed observations during the run)."""

    def __init__(self, config: dict, history: list[float] | None, period_s: float = 3600.0, start_offset_s: float = 0.0):
        self.step = float(config["control"]["interval_s"])
        self.history = list(history or [])
        self.model = SeasonalNaive(int(round(period_s / self.step)))
        self.residual_high = 0.0
        self.made: dict[int, float] = {}      # first prediction made for each future interval of the run
        self.latest: list[float] = []

    def residuals(self) -> dict:
        """Prediction error of this run: demand later observed minus the first prediction made for that interval (at
        least one interval ahead). Only intervals whose demand was observed before the run ended are counted."""
        errors = [self.latest[t] - p for t, p in sorted(self.made.items()) if t < len(self.latest)]
        if not errors:
            return {"samples": 0, "unit": "requests/s", "note": "no prediction was followed by an observation in this run"}
        absolute = sorted(abs(e) for e in errors)
        return {"samples": len(errors), "unit": "requests/s", "bias": round(sum(errors) / len(errors), 4),
                "mean_absolute_error": round(sum(absolute) / len(absolute), 4),
                "p95_absolute_error": round(absolute[min(len(absolute) - 1, math.ceil(0.95 * len(absolute)) - 1)], 4),
                "max_absolute_error": round(absolute[-1], 4),
                "definition": "observed demand minus the first prediction made for that control interval, one interval or more ahead; "
                              "positive bias means demand was under-predicted"}

    def series(self, obs: dict) -> list[float]:
        return self.history + [o["arrival_rps"] for o in obs["history"]]

    def predict(self, obs: dict, offset_s: float) -> float | None:
        """Demand `offset_s` after the current control time. Observations are `delay` old: the gap is forecast, too."""
        values = self.series(obs)
        if not values:
            return None
        visible = len(values) - 1
        now_index = len(self.history) + int(round(obs["t"] / self.step)) - 1
        target = now_index + int(math.ceil(offset_s / self.step))
        seasonal = self.model.predict(values + [None] * max(0, target - visible), visible, max(target, visible))
        recent = values[visible]
        # a level shift the seasonal pattern does not know about is carried forward: never forecast below what was just observed
        prior = self.model.predict(values, visible - 1, visible) if visible >= 1 else recent
        shift = max(0.0, recent - prior) if prior is not None else 0.0
        value = max(0.0, seasonal + shift)
        self.latest = values
        if target > visible and target not in self.made:
            self.made[target] = value
        return value


class ForecastController:
    name = "forecast"

    def __init__(self, config: dict, history: list[float] | None = None, target_utilization: float = 0.7):
        self.config, self.target = config, target_utilization
        self.demand = _DemandModel(config, history)
        api = config["api"]
        self.lead_s = float(api["readiness_delay_s"]) + float(config["control"]["interval_s"])
        self.pod_rate = cfg.pod_rate_rps(config)

    def decide(self, obs: dict):
        predicted = [self.demand.predict(obs, off) for off in (0.0, self.lead_s, 2 * self.lead_s, 3 * self.lead_s, 4 * self.lead_s)]
        peaks = [p for p in predicted if p is not None]
        if not peaks:
            return None
        # with a step limit, a ramp needs several lead times: size for the largest demand within that window
        return math.ceil(max(peaks) / (self.pod_rate * self.target))

    def describe(self) -> dict:
        return {"name": self.name, "kind": "forecast", "forecast_model": "seasonal-naive + observed level shift",
                "target_utilization": self.target, "lead_time_s": self.lead_s, "history_points": len(self.demand.history),
                "prediction_residuals": self.demand.residuals()}


class RecedingHorizonController:
    """Grid search. Each interval: forecast demand, enumerate bounded replica targets (no-op included), simulate the
    horizon with the fluid model under a nominal and a high-demand scenario, drop hard violations, rank the rest by the
    documented weighted cost and apply only the first step. Re-evaluated on every new observation."""
    name = "mpc"

    def __init__(self, config: dict, history: list[float] | None = None, horizon_s: float = 180.0, weights: dict | None = None,
                 utilization_ceiling: float = 0.72, high_demand_factor: float = 1.1):
        self.config, self.horizon = config, horizon_s
        self.weights = {**DEFAULT_WEIGHTS, **(weights or {})}
        self.ceiling, self.high = utilization_ceiling, high_demand_factor
        self.demand = _DemandModel(config, history)
        self.step_s = float(config["control"]["interval_s"])
        self.infeasible_intervals = 0
        self.trace: list[dict] = []
        api = config["api"]
        budget = cfg.connection_budget(config)
        assert budget.max_api_pods is not None   # worker pools are counted (workers_known defaults to True)
        self.lo, self.hi = api["min_replicas"], min(api["max_replicas"], budget.max_api_pods)
        self.max_step = api["max_step"]

    def _evaluate(self, obs: dict, target: int, factor: float) -> dict:
        desired0, step, max_step = obs["desired"], self.step_s, self.max_step

        def plan(t):
            k = int((t - obs["t"]) // step) + 1                       # one bounded step per control interval
            delta = max(-max_step * k, min(max_step * k, target - desired0))
            return desired0 + delta

        def demand(t):
            d = self.demand.predict(obs, t - obs["t"])
            return (d or 0.0) * factor

        seen = obs["observed"] or {}
        pending = [obs["t"] + self.config["api"]["readiness_delay_s"]] * obs["starting"]
        out = run_fluid(self.config, replicas_plan=plan, demand=demand, start_s=obs["t"], duration_s=self.horizon, dt=step / 3,
                        initial_backlog=float(seen.get("queue") or 0), initial_ready=obs["ready"], pending_ready=pending)
        pod_rate, db_rate = cfg.pod_rate_rps(self.config), cfg.database_rate_rps(self.config)

        def is_hot(s):      # backlog, pods above the utilisation ceiling, or the database within 5% of its throughput limit
            return s["backlog"] > 1e-9 or s["arrival_rps"] > self.ceiling * s["ready_pods"] * pod_rate or s["arrival_rps"] > 0.95 * db_rate

        hot = sum(1 for s in out["series"] if is_hot(s))
        last = out["series"][-1]
        return {"hot_fraction": hot / len(out["series"]), "rejected_fraction": out["rejected"] / out["arrived"] if out["arrived"] else 0.0,
                "max_wait_s": out["max_wait_s"], "pod_seconds": out["capacity_seconds"], "end_hot": is_hot(last),
                "end_backlog": last["backlog"] > 1e-9 or last["arrival_rps"] > last["capacity_rps"]}

    def decide(self, obs: dict):
        if obs["observed"] is None and not self.demand.history:
            return None
        w, rows = self.weights, []
        for target in range(self.lo, self.hi + 1):
            nominal, high = self._evaluate(obs, target, 1.0), self._evaluate(obs, target, self.high)
            first = max(-self.max_step, min(self.max_step, target - obs["desired"]))
            cost = (w["compute"] * nominal["pod_seconds"] / (self.hi * self.horizon) + w["latency"] * nominal["hot_fraction"]
                    + w["failed"] * nominal["rejected_fraction"] + w["churn"] * abs(first) / self.max_step
                    + w["uncertainty"] * max(0.0, high["hot_fraction"] - nominal["hot_fraction"]))
            # required service objective as a hard gate: by the end of the horizon the plan must be under the utilisation
            # ceiling with no backlog (nominal), must not be over capacity in the high-demand scenario, and reject nothing
            violations = []
            if nominal["end_hot"]:
                violations.append("utilisation ceiling or backlog at the end of the horizon")
            if high["end_backlog"]:
                violations.append("demand above capacity at the end of the horizon in the high-demand scenario")
            if nominal["rejected_fraction"] > 0 or high["rejected_fraction"] > 0:
                violations.append("requests rejected in the horizon")
            rows.append({"target": target, "first_step": obs["desired"] + first, "cost": cost, "violations": violations,
                         "hot_fraction": nominal["hot_fraction"], "hot_fraction_high": high["hot_fraction"]})
        feasible = [r for r in rows if not r["violations"]]
        if feasible:
            best = min(feasible, key=lambda r: (r["cost"], abs(r["target"] - obs["desired"]), r["target"]))
        else:   # nothing meets the objective inside the horizon: least-bad step, recorded as infeasible (never reported as meeting it)
            self.infeasible_intervals += 1
            best = min(rows, key=lambda r: (r["hot_fraction_high"], r["hot_fraction"], -r["target"]))
        if len(self.trace) < 400:
            self.trace.append({"t": obs["t"], "chosen_target": best["target"], "first_step": best["first_step"],
                               "feasible_candidates": len(feasible), "candidates": len(rows)})
        return best["first_step"]

    def describe(self) -> dict:
        return {"name": self.name, "kind": "receding-horizon grid search", "planning_model": "fluid", "horizon_s": self.horizon,
                "weights": self.weights, "weight_units": WEIGHT_UNITS, "utilization_ceiling": self.ceiling,
                "uncertainty_scenarios": {"nominal": 1.0, "high_demand": self.high},
                "hard_gates": ["replica bounds", "step limit", "connection budget", "objective cleared by end of horizon"],
                "infeasible_intervals": self.infeasible_intervals, "history_points": len(self.demand.history),
                "prediction_residuals": self.demand.residuals(),
                "note": "The utilisation ceiling stands in for the P95 objective inside the planner; outcomes are measured by the discrete-event run."}


def build(kind: str, config: dict, history: list[float] | None = None, **options):
    if kind == "fixed":
        return FixedReplicas(options.get("replicas"))
    if kind == "reactive":
        return ReactiveController(**{k: v for k, v in options.items() if k in ("target_utilization", "tolerance", "scale_down_stabilization_s")})
    if kind == "forecast":
        return ForecastController(config, history, **{k: v for k, v in options.items() if k in ("target_utilization",)})
    if kind == "mpc":
        return RecedingHorizonController(config, history, **{k: v for k, v in options.items()
                                                             if k in ("horizon_s", "weights", "utilization_ceiling", "high_demand_factor")})
    raise cfg.ConfigError(f"unknown controller '{kind}' (fixed, reactive, forecast, mpc)")


CONTROLLERS = ("fixed", "reactive", "forecast", "mpc")
