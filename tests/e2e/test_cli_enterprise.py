"""CLI access to posture, drift, runbooks, incident hypotheses and failure scenarios: read-only advice."""
import json

import pytest

from aci.cli.main import main
from aci.store.db import open_database
from tests.conftest import Ids


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    path = str(tmp_path_factory.mktemp("cli-enterprise") / "demo")
    assert main(["ingest", "--data-dir", path, "--fresh"]) == 0
    return path


def run(capsys, *argv):
    capsys.readouterr()
    code = main(list(argv))
    return code, capsys.readouterr().out


def rows(data):
    db = open_database(f"sqlite:///{data}/ucio.sqlite")
    return {t: db.scalar(f"SELECT COUNT(*) FROM {t}") for t in ("events", "structural_findings", "incidents", "proposals", "posture_exceptions")}


def test_the_commands_answer_and_write_nothing(data, capsys):
    ids, before = Ids(), rows(data)
    code, out = run(capsys, "posture", "--data-dir", data)
    assert code == 0 and "6 fail, 0 stale, 21 unknown, 10 pass" in out and "Not a compliance statement" in out and "did not read AWS::IAM::Role" in out
    code, out = run(capsys, "posture", "--data-dir", data, "--status", "fail", "--json")
    assert code == 0 and {r["status"] for r in json.loads(out)["results"]} == {"fail"}
    code, out = run(capsys, "posture", "--data-dir", data, "--rule", "kubernetes.version-supported", "--kubernetes-minors", "0.0")
    assert code == 0 and " unknown, 0 pass" in out and " fail " in out
    code, out = run(capsys, "drift", "--data-dir", data, "--since", "2026-01-01T09:00:00Z")
    assert code == 0 and "ownership_change" in out and "nothing was recorded" in out and "authorizes nothing" in out
    code, out = run(capsys, "runbooks", "--data-dir", data)
    assert code == 0 and "scale-within-bounds" in out and out.count("none: described for a person") == 4 and "secret access or rotation" in out
    code, out = run(capsys, "incident", "--data-dir", data, "--service", ids.booking, "--symptom", "latency", "--symptom", "saturation", "--since", "2026-01-01T09:00:00Z")
    assert code == 0 and "outcome: abstain" in out and "only the stated symptom" in out and "nothing was recorded" in out
    code, out = run(capsys, "cascade", "--data-dir", data, "--stop", ids.orders)
    assert code == 0 and "booking" in out.lower() and "a scenario, not a forecast" in out and "Nothing was changed" in out
    assert rows(data) == before                                               # advice only: no finding, incident, proposal or event was written
    rival = run(capsys, "posture", "--data-dir", data, "--tenant", "demo-rival", "--json")
    assert ids.orders not in rival[1]


def test_what_the_commands_refuse(data, capsys):
    ids = Ids()
    for argv in (["posture", "--data-dir", data, "--rule", "made.up"], ["drift", "--data-dir", data, "--since", "2027-01-01T00:00:00Z"],
                 ["incident", "--data-dir", data, "--service", "r_nothere", "--symptom", "errors"], ["cascade", "--data-dir", data, "--stop", "r_nothere"],
                 ["incident", "--data-dir", data, "--tenant", "demo-rival", "--service", ids.booking, "--symptom", "errors"]):
        with pytest.raises(SystemExit) as refused:
            main(argv)
        assert refused.value.code not in (0, None), argv
    with pytest.raises(SystemExit):
        main(["incident", "--data-dir", data, "--service", ids.booking, "--symptom", "it feels slow"])
