"""M5 — forecasting baselines and rolling-origin evaluation (brief §8.2)."""

from __future__ import annotations

import json

import pytest

from aci.twin import forecast as F
from tests.conftest import ROOT

STEP = 15.0


def fixture_series() -> list[float]:
    doc = json.loads((ROOT / "fixtures/traces/metrics.json").read_text())
    return [v for _, v in next(s for s in doc["series"] if s["name"] == "http.server.request.rate")["points"]]


def test_wape_definition_and_bias_sign():
    out = F.wape([100, 50, 50], [90, 60, 50])
    assert out["wape"] == pytest.approx(20 / 200) and out["mae"] == pytest.approx(20 / 3) and out["bias"] == pytest.approx(0.0)
    assert F.wape([10, 10], [14, 12])["bias"] == pytest.approx(3.0)        # over-forecast is positive
    assert F.wape([10, 10], [6, 8])["bias"] == pytest.approx(-3.0)


def test_wape_is_undefined_with_mae_when_the_denominator_is_zero():
    out = F.wape([0, 0, 0], [1, 2, 3])
    assert out["wape"] is None and out["defined"] is False and out["mae"] == pytest.approx(2.0) and "zero" in out["reason"]
    assert F.wape([], [])["n"] == 0


def test_rolling_origin_windows_do_not_overlap_and_selection_uses_validation_only():
    values = fixture_series()
    ev = F.evaluate(values, step_s=STEP)
    w = ev["windows"]
    assert w["train"][1] == w["validation"][0] and w["validation"][1] == w["test"][0] and w["test"][1] == len(values)
    by_h = {h["horizon_s"]: h for h in ev["horizons"]}
    assert set(by_h) == {300, 900, 3600}
    for h in (300, 900):
        assert by_h[h]["selected"] == "seasonal-naive" and by_h[h]["selected_on"] == "validation window"
        scores = {m["model"]: m["test"]["wape"] for m in by_h[h]["models"]}
        assert scores["seasonal-naive"] < 0.1 < scores["last-value"]          # compared with the strongest baseline per horizon
        assert by_h[h]["strongest_on_test"] == "seasonal-naive"
    for h in ev["horizons"]:
        for m in h["models"]:
            assert m["interval"]["test_coverage"] is None or 0 <= m["interval"]["test_coverage"] <= 1
    assert ev["tree_model"]["trained"] is False and "seasons" in ev["tree_model"]["reason"]


def test_a_forecast_never_uses_points_after_its_origin():
    values = fixture_series()
    origin = 500
    a = F.forecast(values[: origin + 1], step_s=STEP, horizon_s=900)
    tampered = values[: origin + 1] + [9999.0] * (len(values) - origin - 1)
    b = F.forecast(tampered, step_s=STEP, origin_index=origin, horizon_s=900)
    assert a["points"] == b["points"] and len(a["points"]) == 60
    assert a["training_window"]["last_index"] == origin and a["model_revision"] == F.MODEL_REVISION


def test_delayed_data_only_sees_lagged_points():
    values = F.synthetic_cases()["delayed-data"]
    fresh, late = F.forecast(values, step_s=STEP, horizon_s=300), F.forecast(values, step_s=STEP, horizon_s=300, lag_steps=8)
    assert late["training_window"]["last_index"] == fresh["training_window"]["last_index"] - 8 and late["feature_lag_steps"] == 8
    changed = values[:-8] + [7777.0] * 8
    assert F.forecast(changed, step_s=STEP, horizon_s=300, lag_steps=8)["points"] == late["points"]


@pytest.mark.parametrize("case", ["periodic", "quiet", "burst", "regime-change", "missing-data", "delayed-data"])
def test_named_cases_evaluate_without_inventing_numbers(case):
    values = F.synthetic_cases()[case]
    ev = F.evaluate(values, step_s=STEP, lag_steps=4 if case == "delayed-data" else 0)
    h5 = ev["horizons"][0]
    if case == "quiet":
        assert all(m["test"]["wape"] is None and m["test"]["mae"] == 0 for m in h5["models"]) and h5["selected"] is None
        assert h5["label"] == "exploratory" and "withheld" in h5["automated_recommendations"]
    elif case in ("periodic", "missing-data", "delayed-data"):
        assert h5["selected"] == "seasonal-naive"
    elif case == "burst":
        best = min(m["test"]["wape"] for m in h5["models"])
        assert best > 0.15                      # an unprecedented burst is not forecast by any baseline; the error is reported, not hidden
    else:
        seasonal = next(m for m in ev["horizons"][2]["models"] if m["model"] == "seasonal-naive")
        assert seasonal["validation"]["bias"] < -10   # right after a level shift the hour-old value under-forecasts: the sign is kept
    if case == "missing-data":
        assert ev["missing_points"] > 0


def test_no_observation_gives_unknown_not_zero():
    assert F.forecast([None, None, None], step_s=STEP)["status"] == "unknown"
    with pytest.raises(ValueError):
        F.forecast([1.0, 2.0], step_s=STEP, model="oracle")
