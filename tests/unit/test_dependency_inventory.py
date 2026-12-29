"""The committed dependency inventory matches the lock files and says what it is not."""
import importlib.util
import json

import pytest

from tests.conftest import ROOT

spec = importlib.util.spec_from_file_location("dependency_inventory", ROOT / "scripts/dependency_inventory.py")
inventory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inventory)


@pytest.mark.skipif(not (ROOT / "apps/web/package-lock.json").is_file() or not inventory.OUT.is_file(), reason="the web lock file or the inventory is not in this image")
def test_inventory_matches_the_lock_files_and_claims_no_scan():
    committed = json.loads(inventory.OUT.read_text())
    assert inventory.identity(committed) == inventory.identity(inventory.build())          # names, versions and scopes come only from the lock files
    pinned = [line for line in (ROOT / "requirements.lock").read_text().splitlines() if "==" in line and not line.startswith((" ", "#"))]
    assert sum(c["purl"].startswith("pkg:pypi/") for c in committed["components"]) == len(pinned) > 40
    properties = {p["name"]: p["value"] for p in committed["metadata"]["properties"]}
    assert properties["inventory:vulnerability-scan"] == "not performed" and properties["inventory:validated-against-official-schema"] == "false"
    text = inventory.PAGE.read_text()
    assert "no vulnerability scan" in text and "not a legal review" in text and "psycopg" in text     # the copyleft-style licences are listed for a person to read
    assert len({c["bom-ref"] for c in committed["components"]}) == len(committed["components"])
