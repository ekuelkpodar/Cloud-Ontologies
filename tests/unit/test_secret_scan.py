"""The credential-pattern check: what it catches, what it lets through on purpose, and that it never echoes a match."""
import importlib.util
import shutil
import subprocess
import sys

import pytest

from tests.conftest import ROOT

spec = importlib.util.spec_from_file_location("secret_scan", ROOT / "scripts/secret_scan.py")
scan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scan)

# Built at run time so that this file holds nothing the check would report.
FAKES = {
    "aws-access-key-id": "AK" + "IA" + "ABCDEFGHIJKLMNOP",
    "private-key-block": "-----BEGIN RSA " + "PRIVATE KEY-----",
    "github-token": "gh" + "p_" + "a" * 36,
    "slack-token": "xo" + "xb-" + "1234567890-abcdef",
    "google-api-key": "AI" + "za" + "B" * 35,
    "signed-jwt": "ey" + "J" + "a" * 24 + ".ey" + "J" + "b" * 24 + "." + "c" * 24,
    "url-with-password": "postgres" + "ql://app:" + "hunter2hunter2" + "@db.internal/app",
    "assigned-secret": "pass" + 'word = "' + "Zx9" * 6 + '"',
}


def test_each_format_is_caught_and_named_without_its_text():
    for name, text in FAKES.items():
        found = scan.scan_text(f"first line\nvalue: {text}\n")
        assert (2, name) in found, name
    assert scan.scan_text("nothing here\npassword = os.environ['DB_PASSWORD']\ntoken: str | None = None\n") == []
    assert scan.scan_text('url = "postgresql://localhost:5432/app"\nurl = "postgresql://${USER}:${PASSWORD}@db/app"\n') == []


def test_only_listed_fake_values_pass(tmp_path):
    allowed = sorted(scan.ALLOWED_VALUES)[0]
    assert scan.scan_text(f'"password": "{allowed}"') == []
    assert scan.scan_text(f'"password": "{allowed}x"') == [(1, "assigned-secret")]            # by exact value, not by prefix
    (tmp_path / "fixtures").mkdir()
    (tmp_path / "fixtures" / "a.json").write_text('{"api_key": "' + "Q7" * 12 + '"}\n')          # no path is exempt
    (tmp_path / "ok.py").write_text("x = 1\n")
    (tmp_path / "blob.bin").write_bytes(b"\0\1\2" + FAKES["aws-access-key-id"].encode())
    report = scan.scan(tmp_path)
    assert report["findings"] == [{"file": "fixtures/a.json", "line": 1, "pattern": "assigned-secret"}] and report["files_read"] == 2
    assert "not proof" in report["note"]


@pytest.mark.skipif(not (ROOT / ".git").exists(), reason="not a git checkout: there is no list of tracked files to check")
def test_the_repository_is_clean_and_the_command_prints_no_match(tmp_path):
    done = subprocess.run([sys.executable, str(ROOT / "scripts/secret_scan.py")], capture_output=True, text=True, cwd=ROOT)
    assert done.returncode == 0, done.stdout[-600:]
    assert " 0 findings" in done.stdout
    for text in FAKES.values():
        assert text not in done.stdout


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git to build a throwaway repository; the container image has none")
def test_the_history_mode_finds_a_value_that_was_committed_and_later_removed(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", *args],
                       check=True, capture_output=True)
    git("init", "-q")
    (tmp_path / "settings.py").write_text("region = 'eu'\nkey = '" + FAKES["aws-access-key-id"] + "'\n")
    git("add", "-A")
    git("commit", "-q", "-m", "add settings")
    (tmp_path / "settings.py").write_text("region = 'eu'\n")                     # removed again: gone from the tree, not from the history
    git("add", "-A")
    git("commit", "-q", "-m", "remove the key")
    assert scan.scan(tmp_path)["findings"] == []
    history = scan.scan_history(tmp_path)
    assert history["available"] is True and history["commits_read"] == 2 and history["shallow"] is False
    assert [(f["file"], f["pattern"]) for f in history["findings"]] == [("settings.py", "aws-access-key-id")] and len(history["findings"][0]["commit"]) == 12
    assert FAKES["aws-access-key-id"] not in str(history)                        # the match itself is never returned
    assert "other branches" in history["note"]
    done = subprocess.run([sys.executable, str(ROOT / "scripts/secret_scan.py"), "--history", "--json"], capture_output=True, text=True, cwd=ROOT)
    assert '"history"' in done.stdout and FAKES["aws-access-key-id"] not in done.stdout


def test_without_git_the_history_is_reported_as_not_read(tmp_path):
    (tmp_path / "a.txt").write_text("nothing\n")
    out = scan.scan_history(tmp_path)
    assert out["available"] is False and out["commits_read"] == 0 and "not read" in out["note"]      # never an empty result that looks like a clean one
