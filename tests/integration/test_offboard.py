"""Tenant offboarding removes every row of one tenant and nothing of another; a backup restores to the same answers."""
import json
import re

from aci.api import questions
from aci.cli.main import main
from aci.graph.projection import Projector
from aci.store import offboard
from tests.conftest import A, B
from ucio.paths import repo_root


def test_every_tenant_table_is_listed():
    declared = set()
    for f in sorted((repo_root() / "packages/aci/store/migrations").glob("*.sql")):
        for m in re.finditer(r"CREATE TABLE (\w+) \((.*?)\n\);", f.read_text(), re.S):
            if "tenant_id" in m.group(2):
                declared.add(m.group(1))
    assert declared == set(offboard.TENANT_TABLES) and len(offboard.TENANT_TABLES) == len(declared)


def test_offboarding_removes_one_tenant_only(loader):
    demo = loader                       # own store: this test deletes
    demo.run()
    db = demo.db
    now = demo.clock.now()
    rival_rows = offboard.tenant_rows(db, B)
    rival_answer = questions.answer(db, B, 1, now=now)["answer"]
    assert offboard.tenant_rows(db, A)["events"] > 0

    out = offboard.offboard_tenant(db, A)
    assert out["removed_total"] > 0 and out["remaining_total"] == 0
    assert offboard.tenant_rows(db, B) == rival_rows
    assert questions.answer(db, B, 1, now=now)["answer"] == rival_answer
    assert Projector(db, demo.clock).verify()["consistent"]
    assert offboard.offboard_tenant(db, A)["removed_total"] == 0           # repeating it finds nothing


def test_cli_reports_first_and_deletes_only_on_exact_confirmation(tmp_path, capsys):
    d = str(tmp_path / "data")
    assert main(["ingest", "--data-dir", d, "--fresh"]) == 0
    capsys.readouterr()
    assert main(["offboard", "--data-dir", d, "--tenant", A, "--json"]) == 0
    dry = json.loads(capsys.readouterr().out)
    assert dry["dry_run"] is True and dry["rows_total"] > 0
    try:
        main(["offboard", "--data-dir", d, "--tenant", A, "--confirm", "something-else"])
        raise AssertionError("a wrong confirmation must stop")
    except SystemExit as exc:
        assert "nothing was deleted" in str(exc)
    assert main(["offboard", "--data-dir", d, "--tenant", A, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["rows_total"] == dry["rows_total"]
    assert main(["offboard", "--data-dir", d, "--tenant", A, "--confirm", A, "--json"]) == 0
    done = json.loads(capsys.readouterr().out)
    assert done["removed_total"] == dry["rows_total"] and done["remaining_total"] == 0 and done["projection_consistent"] is True


def test_backup_restores_to_the_same_answers(tmp_path, capsys):
    d, restored = str(tmp_path / "data"), tmp_path / "restored"
    assert main(["ingest", "--data-dir", d, "--fresh"]) == 0
    capsys.readouterr()
    assert main(["query", "cq", "1", "--data-dir", d, "--json"]) == 0
    original = json.loads(capsys.readouterr().out)
    backup = tmp_path / "backups" / "store.sqlite"
    assert main(["backup", "--data-dir", d, "--out", str(backup), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["integrity_check"] == "ok" and report["events"] > 0 and (backup.stat().st_mode & 0o777) == 0o600
    try:
        main(["backup", "--data-dir", d, "--out", str(backup)])
        raise AssertionError("an existing backup must not be overwritten")
    except SystemExit as exc:
        assert "never overwrites" in str(exc)

    restored.mkdir()
    (restored / "ucio.sqlite").write_bytes(backup.read_bytes())
    assert main(["projection-rebuild", "--data-dir", str(restored), "--json"]) == 0
    rebuilt = json.loads(capsys.readouterr().out)
    assert rebuilt["identical"] is True and rebuilt["consistent_with_store"] is True
    assert main(["query", "cq", "1", "--data-dir", str(restored), "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == original
