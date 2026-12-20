"""Demand forecasting baselines and rolling-origin evaluation (brief §8.2).

Models are deliberately simple and inspectable: last value, seasonal naive and moving average.
A forecast made at origin index `o` for horizon `h` steps uses only points at or before `o − lag`
(`lag` models delayed telemetry), so no feature is newer than the prediction time.

A tree model is not trained: the fixture history holds fewer than three seasons, which does not
warrant it. `tree_model_status()` states this instead of pretending.
"""

from __future__ import annotations

import math
import random
from typing import Any

MODEL_REVISION = "forecast-1.0.0"
HORIZONS_S = (300, 900, 3600)
MIN_SEASONS_FOR_TREE = 8


def wape(actual: list[float], predicted: list[float]) -> dict:
    """sum(|actual − predicted|) / sum(|actual|). Undefined (with MAE) when the denominator is zero."""
    pairs = [(a, p) for a, p in zip(actual, predicted, strict=True) if a is not None and p is not None]
    if not pairs:
        return {"wape": None, "defined": False, "mae": None, "bias": None, "n": 0, "reason": "no comparable points"}
    abs_err = sum(abs(a - p) for a, p in pairs)
    denom = sum(abs(a) for a, _ in pairs)
    mae = abs_err / len(pairs)
    bias = sum(p - a for a, p in pairs) / len(pairs)      # sign preserved: positive = over-forecast
    if denom == 0:
        return {"wape": None, "defined": False, "mae": mae, "bias": bias, "n": len(pairs), "reason": "sum of |actual| is zero"}
    return {"wape": abs_err / denom, "defined": True, "mae": mae, "bias": bias, "n": len(pairs)}


def _last_seen(values: list, upto: int):
    for i in range(min(upto, len(values) - 1), -1, -1):
        if values[i] is not None:
            return values[i]
    return None


class LastValue:
    name = "last-value"

    def fit(self, train: list) -> LastValue:
        return self

    def predict(self, values: list, visible: int, target: int):
        return _last_seen(values, visible)

    def params(self) -> dict:
        return {}


class MovingAverage:
    name = "moving-average"
    CANDIDATES = (4, 20, 60)

    def __init__(self, window: int | None = None):
        self.window = window

    def fit(self, train: list) -> MovingAverage:
        """The window is chosen on the training window only (one-step-ahead error), i.e. inside the fold."""
        if self.window is None:
            best = None
            for w in self.CANDIDATES:
                errs = [abs(train[i] - self._mean(train, i - 1, w)) for i in range(w, len(train))
                        if train[i] is not None and self._mean(train, i - 1, w) is not None]
                score = sum(errs) / len(errs) if errs else math.inf
                if best is None or score < best[0]:
                    best = (score, w)
            self.window = best[1] if best else self.CANDIDATES[0]
        return self

    @staticmethod
    def _mean(values: list, upto: int, window: int):
        seen = [v for v in values[max(0, upto - window + 1): upto + 1] if v is not None]
        return sum(seen) / len(seen) if seen else None

    def predict(self, values: list, visible: int, target: int):
        return self._mean(values, visible, self.window or self.CANDIDATES[0])

    def params(self) -> dict:
        return {"window_steps": self.window}


class SeasonalNaive:
    name = "seasonal-naive"

    def __init__(self, period: int):
        self.period = period

    def fit(self, train: list) -> SeasonalNaive:
        return self

    def predict(self, values: list, visible: int, target: int):
        k = target - self.period
        while k > visible:
            k -= self.period
        while k >= 0:
            if values[k] is not None:
                return values[k]
            k -= self.period
        return _last_seen(values, visible)      # less than one season of history: fall back, never invent

    def params(self) -> dict:
        return {"period_steps": self.period}


def models(period: int) -> list:
    return [LastValue(), SeasonalNaive(period), MovingAverage()]


def tree_model_status(n_points: int, period: int) -> dict:
    seasons = n_points / period if period else 0
    return {"model": "gradient-tree", "trained": False, "status": "planned",
            "reason": f"{seasons:.1f} seasons of history; at least {MIN_SEASONS_FOR_TREE} are required before a tree model is trained"}


def _quantile(sorted_values: list[float], q: float):
    if not sorted_values:
        return None
    pos = q * (len(sorted_values) - 1)
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    return sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * (pos - lo)


def evaluate(values: list, *, step_s: float, period_s: float = 3600.0, horizons_s=HORIZONS_S, lag_steps: int = 0,
             train_fraction: float = 0.5, validation_fraction: float = 0.25, interval: float = 0.8) -> dict:
    """Rolling-origin evaluation with train / validation / untouched test windows.

    Per horizon: fit each model on the training window, roll the origin through the validation window to pick
    the best baseline and to collect residuals for the interval, then roll through the test window once.
    """
    n, period = len(values), int(round(period_s / step_s))
    train_end, val_end = int(n * train_fraction), int(n * (train_fraction + validation_fraction))
    out: dict[str, Any] = {"model_revision": MODEL_REVISION, "points": n, "step_s": step_s, "period_steps": period, "lag_steps": lag_steps,
           "windows": {"train": [0, train_end], "validation": [train_end, val_end], "test": [val_end, n]},
           "missing_points": sum(1 for v in values if v is None), "horizons": [], "tree_model": tree_model_status(n, period),
           "note": "Forecast accuracy says nothing about the effect of an intervention."}
    for horizon_s in horizons_s:
        h = int(round(horizon_s / step_s))
        entry: dict[str, Any] = {"horizon_s": horizon_s, "horizon_steps": h, "models": []}

        def roll(model, start, end, h=h):
            actual, pred = [], []
            for target in range(max(start, h + lag_steps), end):
                visible = target - h - lag_steps
                if visible < 0 or values[target] is None:
                    continue
                p = model.predict(values, visible, target)
                if p is None:
                    continue
                actual.append(values[target])
                pred.append(p)
            return actual, pred

        for model in models(period):
            model.fit(values[:train_end])
            va, vp = roll(model, train_end, val_end)
            residuals = sorted(a - p for a, p in zip(va, vp, strict=True))
            lo_q, hi_q = _quantile(residuals, (1 - interval) / 2), _quantile(residuals, 1 - (1 - interval) / 2)
            ta, tp = roll(model, val_end, n)
            covered = [lo_q is not None and p + lo_q <= a <= p + hi_q for a, p in zip(ta, tp, strict=True)]
            entry["models"].append({
                "model": model.name, "params": model.params(), "validation": wape(va, vp), "test": wape(ta, tp),
                "interval": {"nominal": interval, "residual_low": lo_q, "residual_high": hi_q,
                             "test_coverage": (sum(covered) / len(covered)) if covered else None, "n": len(covered)}})
        ranked = [m for m in entry["models"] if m["validation"]["defined"]]
        if ranked:
            best = min(ranked, key=lambda m: (m["validation"]["wape"], m["model"]))
            entry["selected"] = best["model"]
            entry["selected_on"] = "validation window"
            strongest = min((m for m in entry["models"] if m["test"]["defined"]), key=lambda m: m["test"]["wape"], default=None)
            entry["strongest_on_test"] = strongest["model"] if strongest else None
            entry["selected_test_wape"] = best["test"]["wape"]
            entry["label"] = "evaluated" if best["test"]["n"] >= 20 else "exploratory"
        else:
            entry["selected"], entry["label"] = None, "exploratory"
            entry["reason"] = "the validation window holds no comparable points for this horizon"
        if entry["label"] == "exploratory":
            entry["automated_recommendations"] = "withheld: too few test points at this horizon"
        out["horizons"].append(entry)
    return out


def forecast(values: list, *, step_s: float, origin_index: int | None = None, horizon_s: float = 900.0, period_s: float = 3600.0,
             model: str | None = None, lag_steps: int = 0, interval: float = 0.8) -> dict:
    """Point and interval forecast for every step up to the horizon, made at `origin_index` (default: the last point)."""
    n = len(values)
    origin = n - 1 if origin_index is None else origin_index
    period, h = int(round(period_s / step_s)), int(round(horizon_s / step_s))
    visible = origin - lag_steps
    if visible < 0 or _last_seen(values, visible) is None:
        return {"status": "unknown", "reason": "no observation is available at the prediction time", "points": []}
    history = values[: visible + 1]
    by_name = {m.name: m for m in models(period)}
    seasons = len(history) / period
    chosen = model or ("seasonal-naive" if seasons >= 1 else "moving-average")
    if chosen not in by_name:
        raise ValueError(f"unknown forecast model '{chosen}'")
    m = by_name[chosen].fit(history)
    # residuals from one-step-per-horizon backtest on the visible history only
    residuals = []
    for target in range(max(h, len(history) - 4 * h), len(history)):
        p = m.predict(history, target - h, target)
        if p is not None and history[target] is not None:
            residuals.append(history[target] - p)
    residuals.sort()
    lo_q, hi_q = _quantile(residuals, (1 - interval) / 2), _quantile(residuals, 1 - (1 - interval) / 2)
    points = []
    for k in range(1, h + 1):
        p = m.predict(values[: visible + 1] + [None] * (k + lag_steps), visible, visible + lag_steps + k)
        points.append({"offset_s": k * step_s, "point": p, "low": None if lo_q is None else max(0.0, p + lo_q),
                       "high": None if hi_q is None else max(0.0, p + hi_q)})
    return {"status": "ok", "model": chosen, "model_revision": MODEL_REVISION, "params": m.params(), "horizon_s": horizon_s,
            "interval": {"nominal": interval, "basis": f"{len(residuals)} backtest residuals from the visible history",
                         "available": lo_q is not None},
            "training_window": {"first_index": 0, "last_index": visible, "points": len(history), "seasons": round(seasons, 2)},
            "feature_lag_steps": lag_steps, "label": "evaluated" if seasons >= 2 and len(residuals) >= 20 else "exploratory",
            "points": points}


# ------------------------------------------------------------------------------------ test cases
def synthetic_cases(seed: int = 0, step_s: float = 15.0) -> dict[str, list]:
    """Small labelled synthetic series covering the cases the brief names. Not telemetry."""
    rng, per_hour = random.Random(seed), int(3600 / step_s)

    def noise():
        return rng.uniform(-2.0, 2.0)

    def season(i):
        return 140.0 if 20 <= i % per_hour < 60 else 50.0

    n = 4 * per_hour
    periodic = [season(i) + noise() for i in range(n)]
    quiet = [0.0] * n
    burst = [50.0 + noise() for _ in range(n)]
    for i in range(n - 100, n - 60):
        burst[i] = 140.0 + noise()                              # one burst with no precedent
    regime = [(50.0 if i < n // 2 else 90.0) + noise() for i in range(n)]
    missing = [None if (i % 17 == 0 or n - 300 <= i < n - 280) else v for i, v in enumerate(periodic)]
    return {"periodic": periodic, "quiet": quiet, "burst": burst, "regime-change": regime, "missing-data": missing,
            "delayed-data": list(periodic)}
