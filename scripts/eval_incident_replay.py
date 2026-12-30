"""Replay generated incidents through the incident advice and write the result.

    .venv/bin/python scripts/eval_incident_replay.py --out docs/enterprise/benchmarks/incident-replay.json

Everything is generated; see the module docstring of aci.governance.incident_eval for what a correct answer does
and does not show. The held-out seeds were run once, after the cases and the scoring were fixed.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from aci.governance import incident_eval


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    parser.add_argument("--development", action="store_true", help="replay the development seeds instead of the held-out ones")
    args = parser.parse_args()
    started = time.perf_counter()
    report = incident_eval.evaluate(incident_eval.DEVELOPMENT_SEEDS if args.development else incident_eval.HELD_OUT_SEEDS)
    report |= {"split": "development" if args.development else "held-out", "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "seconds": round(time.perf_counter() - started, 1)}
    text = json.dumps(report, indent=1) + "\n"
    if args.out:
        args.out.write_text(text)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
