"""The recorded enterprise benchmark report, as committed with the code.

The report is a file written by `scripts/enterprise_benchmarks.py` at one commit on one machine. This module only
reads it: it runs no benchmark, and a deployment that ships without the file says so instead of showing figures.
"""

from __future__ import annotations

import json

from ucio.paths import repo_root

REPORT = ("docs", "enterprise", "benchmarks", "report.json")
SCHEMA = "enterprise-benchmark-report/1"
FIELDS = ("id", "workstream", "metric", "status", "classification", "value", "unit", "target", "verdict", "scope", "uncertainty", "source")


def benchmark_report() -> dict:
    """The committed report, or `available: false` with the reason. Never a computed or default figure."""
    empty: dict = {"available": False, "schema": SCHEMA, "environment": None, "summary": None, "notes": [], "results": [],
                   "recorded_not_live": True, "regenerate_with": "make enterprise-benchmarks"}
    path = repo_root().joinpath(*REPORT)
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return empty | {"reason": "this deployment does not ship the recorded report"}
    except ValueError:
        return empty | {"reason": "the recorded report is not readable"}
    if not isinstance(report, dict) or report.get("schema") != SCHEMA or not isinstance(report.get("results"), list):
        return empty | {"reason": "the recorded report has an unexpected format"}
    results = [{k: row.get(k) for k in FIELDS} | {"needed": row.get("needed"), "interval_95": row.get("interval_95")} for row in report["results"] if isinstance(row, dict)]
    return empty | {"available": True, "reason": None, "environment": report.get("environment"), "summary": report.get("summary"),
                    "notes": [str(n) for n in report.get("notes") or []], "results": results}
