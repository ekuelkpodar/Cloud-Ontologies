"""The benchmark roll-up: its schema, and that nothing synthetic is given a verdict against a target."""
import json
import sys

import jsonschema
import pytest

from tests.conftest import ROOT

sys.path.insert(0, str(ROOT / "scripts"))
import enterprise_benchmarks as bench  # noqa: E402

COMMITTED = ROOT / "docs/enterprise/benchmarks"


@pytest.fixture(scope="module")
def fresh():
    return bench.build(quick=True)


def honest(report):
    jsonschema.validate(report, bench.SCHEMA)
    ids = [r["id"] for r in report["results"]]
    assert len(ids) == len(set(ids))
    for r in report["results"]:
        if r["status"] == "measured":
            assert r["value"] is not None and r["classification"] == "synthetic" and r["uncertainty"] and r["scope"], r["id"]     # nothing here was measured on a real system
        else:
            assert r["value"] is None and r["needed"], r["id"]
        if r["target"]:
            assert r["verdict"] == "NOT EVALUATED" and r["needed"], r["id"]            # no target has the data it asks for
        assert r["verdict"] != "pass", r["id"]
    summary = report["summary"]
    assert summary["targets_passed"] == 0 and summary["targets_not_evaluated"] == summary["targets"] >= 6
    assert summary["by_classification"]["lab"] == summary["by_classification"]["production"] == 0


def test_a_fresh_report_follows_the_schema_and_claims_no_target(fresh):
    honest(fresh)
    by_id = {r["id"]: r for r in fresh["results"]}
    assert by_id["planner.plan.wall"]["status"] == "measured" and by_id["cascade.simulate.wall"]["value"] > 0 and by_id["api.inventory.p95"]["unit"] == "ms"
    first, repeat = by_id["ingest.http.first.rate"], by_id["ingest.http.repeat.rate"]
    assert first["value"] > 0 and repeat["value"] > 0 and first["unit"] == "envelopes/s" and "not a throughput figure for a deployment" in first["uncertainty"]
    assert by_id["target.ingestion_throughput"]["status"] == "NOT EVALUATED" and "not scored against this" in by_id["target.ingestion_throughput"]["needed"]
    assert by_id["target.inventory_recall"]["status"] == "NOT EVALUATED" and "independently labeled" in by_id["target.inventory_recall"]["needed"]
    assert by_id["anomaly.symmetry_break.recall"]["status"] == "NOT EVALUATED"          # no labelled case, so no ratio
    if "forecast.wape.300s" in by_id:                                                   # absent where `experiments/` is left out, as in the container image
        wape = by_id["forecast.wape.300s"]
        assert wape["value"] < 0.15 and wape["verdict"] == "NOT EVALUATED"              # under the target on synthetic data, and still no verdict
    else:
        assert by_id["forecast.wape"]["status"] == "blocked" and "make benchmark" in by_id["forecast.wape"]["needed"]
    text = bench.markdown(fresh)
    assert "0 passed" in text and "**NOT EVALUATED**" in text and "GENERATED" in text


def test_the_committed_report_and_schema_are_the_generated_ones():
    assert json.loads((COMMITTED / "result.schema.json").read_text()) == bench.SCHEMA
    committed = json.loads((COMMITTED / "report.json").read_text())
    honest(committed)
    assert committed["environment"]["quick"] is False and (COMMITTED / "report.md").read_text() == bench.markdown(committed)


def test_wilson_intervals_match_known_values_and_sit_only_on_counted_proportions():
    assert bench.wilson(50, 100) == [0.403832, 0.596168]                               # the textbook case: 50 of 100
    assert bench.wilson(40, 40) == [0.912378, 1.0] and bench.wilson(0, 40) == [0.0, 0.087622]   # all or none of 40 is not certainty
    low, high = bench.wilson(40, 141)
    assert low < 40 / 141 < high
    with pytest.raises(ValueError):
        bench.wilson(0, 0)
    committed = json.loads((COMMITTED / "report.json").read_text())
    with_interval = [r for r in committed["results"] if "interval_95" in r]
    assert len(with_interval) >= 20 and all(r["unit"] == "ratio" and r["interval_95"][0] <= r["value"] <= r["interval_95"][1] for r in with_interval)
    assert not [r for r in with_interval if r["id"].startswith(("forecast.", "posture.")) or r["status"] != "measured"]   # an error measure or a census gets none
    assert any("Wilson" in n and "generator only" in n for n in committed["notes"])
