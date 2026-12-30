"""The benchmark route serves the committed report unchanged, and says so when there is none."""
import json

from fastapi.testclient import TestClient

from aci.api import evidence
from aci.api.app import create_app
from tests.conftest import ROOT, auth


def test_the_committed_report_is_served_as_recorded():
    api = TestClient(create_app(load_demo=True))
    assert api.get("/v1/benchmarks/enterprise").status_code == 401
    out = api.get("/v1/benchmarks/enterprise", headers=auth("demo-freight-analyst")).json()
    committed = json.loads((ROOT / "docs/enterprise/benchmarks/report.json").read_text())
    assert out["available"] is True and out["recorded_not_live"] is True and out["summary"] == committed["summary"]
    assert out["environment"]["commit"] == committed["environment"]["commit"] and len(out["results"]) == len(committed["results"])
    by_id = {r["id"]: r for r in committed["results"]}
    for row in out["results"]:
        assert all(row[k] == by_id[row["id"]][k] for k in evidence.FIELDS)
        assert row["classification"] != "production"                                   # nothing here was measured on a real estate
        if row["target"] is not None:
            assert row["verdict"] == "NOT EVALUATED"                                   # no target has measured data behind it
        if row["status"] == "NOT EVALUATED":
            assert row["value"] is None and row["needed"]
    assert out["summary"]["targets_passed"] == 0 and any("synthetic" in n for n in out["notes"])


def test_a_missing_or_damaged_report_shows_no_figures(tmp_path, monkeypatch):
    monkeypatch.setattr(evidence, "repo_root", lambda: tmp_path)
    missing = evidence.benchmark_report()
    assert missing["available"] is False and missing["results"] == [] and missing["summary"] is None and "does not ship" in missing["reason"]
    folder = tmp_path / "docs/enterprise/benchmarks"
    folder.mkdir(parents=True)
    for text, reason in (("{not json", "not readable"), ('{"schema": "other/1", "results": []}', "unexpected format"), ("[]", "unexpected format")):
        (folder / "report.json").write_text(text)
        out = evidence.benchmark_report()
        assert out["available"] is False and out["results"] == [] and reason in out["reason"]
