"""Score the structural anomaly engine on labelled generated cases and write the result.

    .venv/bin/python scripts/eval_structural_anomalies.py --out docs/enterprise/benchmarks/structural-anomalies.json

The held-out seeds were not looked at while the rules were written. Everything is generated; see the module
docstring of aci.graph.anomaly_eval for what a true and a false positive mean here.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from aci.graph import anomaly_eval


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path)
    parser.add_argument("--development", action="store_true", help="score the development seeds instead of the held-out ones")
    parser.add_argument("--repeats", type=int, default=2)
    args = parser.parse_args()
    seeds = anomaly_eval.DEVELOPMENT_SEEDS if args.development else anomaly_eval.HELD_OUT_SEEDS
    started = time.perf_counter()
    report = anomaly_eval.evaluate(seeds, repeats=args.repeats)
    report["gradual"] = anomaly_eval.evaluate_gradual(anomaly_eval.DEVELOPMENT_SEEDS if args.development else anomaly_eval.GRADUAL_HELD_OUT_SEEDS)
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
