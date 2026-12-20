"""CLI examples for forecast, simulate, compare, explain, export and the full demonstration (brief §12, §15)."""

from __future__ import annotations

import json

import pytest

from aci.cli.main import main


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("cli") / "demo")
    assert main(["ingest", "--data-dir", path, "--fresh"]) == 0
    return path


def run(capsys, *argv):
    capsys.readouterr()
    code = main(list(argv))
    return code, capsys.readouterr().out


def test_forecast_and_evaluation(data, capsys):
    code, out = run(capsys, "forecast", "--data-dir", data, "--horizon", "900")
    assert code == 0 and "seasonal-naive" in out and "requests/s" in out and "synthetic" in out
    code, out = run(capsys, "forecast", "--data-dir", data, "--evaluate")
    assert code == 0 and "horizon  5 min" in out and "tree model: not trained" in out


def test_simulate_and_replay(data, capsys):
    code, out = run(capsys, "simulate", "--data-dir", data, "--controller", "forecast", "--seed", "5", "--json")
    job = json.loads(out)
    assert code == 0 and job["status"] == "succeeded" and job["result"]["summary"]["accept_slo_met"]
    code, out = run(capsys, "simulate", "--data-dir", data, "--replay", job["experiment_id"], "--json")
    assert code == 0 and json.loads(out)["matches"] is True
    code, out = run(capsys, "simulate", "--data-dir", data, "--intervention", "queue_down")
    assert code == 0 and "confirmation objective met: False" in out


def test_explain_why_ten(data, capsys):
    code, out = run(capsys, "explain", "why-ten", "--data-dir", data, "--json")
    fact = json.loads(out)["facts"][0]
    assert code == 0 and fact["within_budget"] is False and any("72" in line for line in fact["answer"])


@pytest.mark.slow
def test_compare(data, capsys):
    code, out = run(capsys, "compare", "--data-dir", data, "--seeds", "1")
    assert code == 0 and "decision: recommend" in out and "set replicas to 10" in out


@pytest.mark.slow
def test_full_demonstration(tmp_path, capsys):
    path = str(tmp_path / "demo")
    code, out = run(capsys, "demo", "--data-dir", path)
    assert code == 0 and "FAILED CHECK" not in out and out.count("[ok]") == 14
    assert "Demonstration complete: all checks passed" in out
    manifest = json.loads((tmp_path / "demo/export/MANIFEST.json").read_text())
    names = set(manifest["files"])
    assert any(n.startswith("experiments/") for n in names) and any(n.startswith("decisions/") for n in names) and "metrics/series.json" in names
    assert (tmp_path / "demo/demo-transcript.txt").read_text().count("=== Step") == 8


def test_integration_matrix_command(data, capsys):
    code, out = run(capsys, "integrations", "--data-dir", data)
    assert code == 0 and "AEGIS-T2A" in out and "implemented but unverified" in out
    code, out = run(capsys, "integrations", "--data-dir", data, "--markdown")
    assert code == 0 and out.startswith("| Integration |")
