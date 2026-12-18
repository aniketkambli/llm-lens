"""`llmlens gate`: fail a CI job when an eval run regresses against a baseline.

    llmlens gate --endpoint http://lens:8100 --run <run id> --baseline <run id> \
        --metric judge_correctness --max-drop 0.02

Exit code 0 = pass, 1 = regression, 2 = usage or network error.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request


def _get(endpoint: str, path: str) -> dict:
    with urllib.request.urlopen(f"{endpoint.rstrip('/')}{path}", timeout=30) as resp:
        return json.loads(resp.read())


def gate(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="llmlens gate")
    p.add_argument("--endpoint", required=True)
    p.add_argument("--run", required=True, help="candidate run id")
    p.add_argument("--baseline", required=True, help="baseline run id")
    p.add_argument("--metric", action="append", required=True, help="metric to check (repeatable)")
    p.add_argument("--max-drop", type=float, default=0.0, help="largest allowed drop, absolute")
    args = p.parse_args(argv)
    try:
        cand = _get(args.endpoint, f"/api/eval-runs/{args.run}")["summary"]["metrics"]
        base = _get(args.endpoint, f"/api/eval-runs/{args.baseline}")["summary"]["metrics"]
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    failed = False
    for metric in args.metric:
        c, b = cand.get(metric), base.get(metric)
        if c is None or b is None:
            print(f"{metric}: missing in one of the runs")
            failed = True
            continue
        drop = b - c
        ok = drop <= args.max_drop
        failed |= not ok
        print(f"{'PASS' if ok else 'FAIL'} {metric}: baseline {b:.4f} -> candidate {c:.4f} (change {c - b:+.4f})")
    return 1 if failed else 0


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] != "gate":
        print("usage: llmlens gate --endpoint URL --run ID --baseline ID --metric NAME [--max-drop X]")
        sys.exit(2)
    sys.exit(gate(sys.argv[2:]))
