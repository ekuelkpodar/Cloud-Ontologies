"""The committed fixtures are exactly what scripts/build_fixtures.py produces (deterministic, synthetic)."""

import importlib.util
import json

from ucio.paths import fixtures_dir


def test_fixture_builder_is_deterministic_and_committed_files_match(tmp_path, repo_root, monkeypatch):
    spec = importlib.util.spec_from_file_location("build_fixtures", repo_root / "scripts/build_fixtures.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    module.main()
    built = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*") if p.is_file())
    assert built
    for rel in built:
        assert (fixtures_dir() / rel).read_bytes() == (tmp_path / rel).read_bytes(), f"{rel} drifted: run scripts/build_fixtures.py"


def test_every_fixture_document_is_marked_synthetic():
    for path in fixtures_dir().rglob("*.json"):
        doc = json.loads(path.read_text())
        if isinstance(doc, dict):
            assert doc.get("synthetic") is True, path
        else:  # normalized envelopes: fixture sources are forced to synthetic origin by the pipeline
            assert all(e["source"].startswith("fixture.") for e in doc), path
