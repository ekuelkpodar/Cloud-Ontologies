#!/usr/bin/env bash
# Optional: validate this platform's `cloud-ontology-resources` export with the sibling Autonomous-Cyber-Defense
# repository's own reader.
#
#   ACD_SRC=/path/to/Autonomous-Cyber-Defense scripts/defense-crosscheck.sh
#
# Copies the checkout you point at into a temporary directory, installs its pinned requirements into a throwaway
# virtual environment there, runs the check and removes everything. Your checkout is not modified, no service is
# started and nothing is sent anywhere: the reader is a pure function. Only opaque references leave this workspace's
# process (the same document a person would hand over). Needs `uv` and network access to a package index.
set -euo pipefail
: "${ACD_SRC:?set ACD_SRC to a local checkout of Autonomous-Cyber-Defense}"
root="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cp -r "$ACD_SRC" "$work/src"
echo "sibling commit: $(git -C "$work/src" rev-parse HEAD 2>/dev/null || echo unknown)"
uv venv -q --python 3.13 "$work/venv" 2>/dev/null || uv venv -q "$work/venv"
uv pip install -q --python "$work/venv/bin/python" -r "$work/src/requirements.lock"
"$root/.venv/bin/python" - "$work/export.json" <<'PY'
import json, sys
from aci.graph.view import GraphView
from aci.ingestion.loader import FixtureLoader
from aci.integrations import defense
from aci.store.db import open_database
db = open_database()
FixtureLoader(db).run()
pages = []
for tenant in ("demo-freight", "demo-rival"):
    view, offset = GraphView(db, tenant, "2026-01-01T10:40:00Z"), 0
    while offset is not None:
        out = defense.export_resources(view, generated_at="2026-01-01T10:40:00Z", tenant_ref="ref-crosscheck", offset=offset)
        assert defense.check(out["envelope"]) == []
        pages.append(out["envelope"])
        offset = out["next_offset"]
json.dump({"tenant_ref": "ref-crosscheck", "pages": pages}, open(sys.argv[1], "w"))
PY
cd "$work/src" && PYTHONPATH="$work/src" "$work/venv/bin/python" "$root/scripts/defense_live_check.py" "$work/export.json"
