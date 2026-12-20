"""`llmlens gate`: fail a CI job when an eval run regresses against a baseline.

Runs come from an llm-lens server or from saved run files (`run.to_dict()` as JSON), so a CI job can
gate on results committed with the code, with no server and no model calls:

    llmlens gate --run evals/results/new.json --baseline base.json --metric judge_correctness --max-drop 0.02
    llmlens gate --endpoint http://lens:8100 --run <run id> --baseline <run id> --metric judge_correctness

When both runs carry per-item results, items whose score fell are listed too. In GitHub Actions the
report is also written to the job summary.

Exit code 0 = pass, 1 = regression, 2 = usage, file or network error.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path


def load_run(ref: str, endpoint: str | None) -> dict:
    """A run from a file path, or by id from the server."""
    path = Path(ref)
    if path.suffix == ".json" or path.exists():
        return json.loads(path.read_text())
    if not endpoint:
        raise ValueError(f"{ref} is not a file; give --endpoint to fetch runs by id")
    with urllib.request.urlopen(f"{endpoint.rstrip('/')}/api/eval-runs/{ref}", timeout=30) as resp:
        return json.loads(resp.read())


def item_drops(cand: dict, base: dict, metric: str, threshold: float = 1e-9) -> list[tuple[str, float, float]]:
    """(item id, baseline score, candidate score) for items whose score on `metric` fell."""
    before = {r["item_id"]: (r.get("scores") or {}).get(metric) for r in base.get("results") or []}
    out = []
    for r in cand.get("results") or []:
        b, c = before.get(r["item_id"]), (r.get("scores") or {}).get(metric)
        if b is not None and c is not None and b - c > threshold:
            out.append((r["item_id"], b, c))
    return out


def gate(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="llmlens gate")
    p.add_argument("--endpoint", help="llm-lens server, for runs given by id")
    p.add_argument("--run", required=True, help="candidate: run id or run JSON file")
    p.add_argument("--baseline", required=True, help="baseline: run id or run JSON file")
    p.add_argument("--metric", action="append", required=True, help="metric to check (repeatable)")
    p.add_argument("--max-drop", type=float, default=0.0, help="largest allowed drop, absolute")
    args = p.parse_args(argv)
    try:
        cand, base = load_run(args.run, args.endpoint), load_run(args.baseline, args.endpoint)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    cm, bm = cand["summary"].get("metrics", {}), base["summary"].get("metrics", {})
    title = f"{cand.get('name', args.run)} vs baseline {base.get('name', args.baseline)}"
    lines = [f"eval gate: {title} (max drop {args.max_drop})"]
    md = [f"### Eval gate: {title}", "", "| Metric | Baseline | Candidate | Change | |", "|---|---:|---:|---:|---|"]
    failed = False
    regressed_items: list[str] = []
    for metric in args.metric:
        c, b = cm.get(metric), bm.get(metric)
        if c is None or b is None:
            lines.append(f"FAIL {metric}: missing in one of the runs")
            md.append(f"| {metric} | {b} | {c} | | missing |")
            failed = True
            continue
        ok = b - c <= args.max_drop + 1e-9
        failed |= not ok
        lines.append(f"{'PASS' if ok else 'FAIL'} {metric}: baseline {b:.4f} -> candidate {c:.4f} (change {c - b:+.4f})")
        md.append(f"| {metric} | {b:.4f} | {c:.4f} | {c - b:+.4f} | {'pass' if ok else '**fail**'} |")
        for item, ib, ic in item_drops(cand, base, metric):
            regressed_items.append(f"{item}: {metric} {ib:g} -> {ic:g}")

    if regressed_items:
        lines.append(f"{len(regressed_items)} item score(s) fell:")
        lines += [f"  {r}" for r in regressed_items[:25]]
        md += ["", f"Items whose score fell ({len(regressed_items)}):", ""] + [f"- `{r}`" for r in regressed_items[:25]]
    lines.append("result: " + ("FAIL" if failed else "PASS"))
    md += ["", f"**Result: {'FAIL' if failed else 'PASS'}**", ""]
    print("\n".join(lines))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write("\n".join(md) + "\n")
    return 1 if failed else 0


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] != "gate":
        print("usage: llmlens gate --run ID|FILE --baseline ID|FILE --metric NAME [--max-drop X] [--endpoint URL]")
        sys.exit(2)
    sys.exit(gate(sys.argv[2:]))
