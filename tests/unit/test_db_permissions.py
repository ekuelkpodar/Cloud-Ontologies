"""A new SQLite store file is private to its owner; an existing file's mode is never changed."""
import os
import stat

from aci.store.db import open_database


def mode(path) -> int:
    return stat.S_IMODE(os.stat(path).st_mode)


def test_new_store_file_and_its_journal_files_are_owner_only(tmp_path):
    old = os.umask(0o022)
    try:
        db = open_database(f"sqlite:///{tmp_path / 'new.sqlite'}")
        db.execute("CREATE TABLE t (x INTEGER)")
        modes = {p.name: mode(p) for p in tmp_path.iterdir()}
        db.close()
    finally:
        os.umask(old)
    assert modes["new.sqlite"] == 0o600 and all(m & 0o077 == 0 for m in modes.values()), modes


def test_existing_file_mode_is_left_alone(tmp_path):
    path = tmp_path / "old.sqlite"
    open_database(f"sqlite:///{path}").close()
    os.chmod(path, 0o640)
    open_database(f"sqlite:///{path}").close()
    assert mode(path) == 0o640
