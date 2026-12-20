#!/usr/bin/env bash
# Optional: cross-check the network-dynamics adapter against the real `unde` package.
#
#   UNDE_SRC=/path/to/Network-Dynamics-Engine scripts/unde-crosscheck.sh
#
# The engine has no licence, so it is never vendored or added to this project's dependencies. This script copies the
# checkout you point at into a temporary directory, installs the copy into a throwaway virtual environment there, runs
# the check and removes everything. Your checkout is not modified. Needs `uv` and network access to a package index.
set -euo pipefail
: "${UNDE_SRC:?set UNDE_SRC to a local checkout of the Network Dynamics Engine}"
root="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cp -r "$UNDE_SRC" "$work/src"
echo "engine commit: $(git -C "$work/src" rev-parse HEAD 2>/dev/null || echo unknown)"
uv venv -q --python 3.13 "$work/venv" 2>/dev/null || uv venv -q "$work/venv"
uv pip install -q --python "$work/venv/bin/python" "$work/src"
"$root/.venv/bin/python" - "$work/export.json" <<'PY'
import json, sys
from aci.graph.view import GraphView
from aci.ingestion.loader import FixtureLoader
from aci.integrations import unde
from aci.store.db import open_database
db = open_database()
FixtureLoader(db).run()
export = unde.export_snapshot(GraphView(db, "demo-freight", "2026-01-01T10:40:00Z"))
json.dump({k: v for k, v in export.items() if k != "index_to_id"}, open(sys.argv[1], "w"))   # integers only leave the workspace
PY
"$work/venv/bin/python" -I "$root/scripts/unde_live_check.py" "$root/packages/aci/integrations/unde.py" "$work/export.json"
