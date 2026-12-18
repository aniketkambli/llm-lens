"""Offline evaluation: run a task over a dataset, score every output, upload the run.

    run = llmlens.evaluate(
        name="hybrid+rerank",
        dataset=[{"id": "q1", "input": {...}, "expected": {...}}, ...],
        task=lambda item: answer(item["input"]["question"]),
        scorers=[llmlens.scorers.contains("expected.answer")],
        config={"retrieval": "hybrid", "rerank": True},
    )

Each item runs inside its own trace (tagged with the run id), so a bad score links straight to
the trace that produced it. Scores are numbers in [0, 1]; a scorer may also return None
(not applicable), which is left out of that metric's average.
"""

from __future__ import annotations

import json
import statistics
import time
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from .core import _jsonable, exporter, span

Scorer = Callable[[dict[str, Any], Any], "float | dict[str, float | None] | None"]


@dataclass
class EvalRun:
    id: str
    name: str
    dataset: str
    config: dict[str, Any]
    results: list[dict[str, Any]] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "dataset": self.dataset,
            "config": self.config,
            "summary": self.summary,
            "results": self.results,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }


def _score_item(scorers: list[Scorer], item: dict[str, Any], output: Any) -> dict[str, float | None]:
    scores: dict[str, float | None] = {}
    for scorer in scorers:
        name = getattr(scorer, "__name__", "score")
        try:
            value = scorer(item, output)
        except Exception as exc:  # a broken scorer should not sink the run
            scores[name] = None
            print(f"scorer {name} failed on {item.get('id')}: {exc}")
            continue
        if isinstance(value, dict):
            scores.update(value)
        else:
            scores[name] = value
    return scores


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    metrics: dict[str, list[float]] = {}
    for r in results:
        for k, v in (r.get("scores") or {}).items():
            if isinstance(v, (int, float)):
                metrics.setdefault(k, []).append(float(v))
    latencies = [r["latency_ms"] for r in results if r.get("latency_ms") is not None]
    costs = [r["cost_usd"] for r in results if r.get("cost_usd") is not None]
    summary: dict[str, Any] = {
        "items": len(results),
        "errors": sum(1 for r in results if r.get("error")),
        "metrics": {k: round(statistics.fmean(v), 4) for k, v in sorted(metrics.items())},
        "metric_counts": {k: len(v) for k, v in sorted(metrics.items())},
    }
    if latencies:
        lat = sorted(latencies)
        summary["latency_p50_ms"] = round(lat[len(lat) // 2], 1)
        summary["latency_p95_ms"] = round(lat[min(len(lat) - 1, int(len(lat) * 0.95))], 1)
    if costs:
        summary["cost_usd"] = round(sum(costs), 4)
    return summary


def evaluate(
    name: str,
    dataset: list[dict[str, Any]],
    task: Callable[[dict[str, Any]], Any],
    scorers: list[Scorer],
    config: dict[str, Any] | None = None,
    dataset_name: str = "default",
    concurrency: int = 4,
    upload: bool = True,
) -> EvalRun:
    run = EvalRun(id=uuid.uuid4().hex, name=name, dataset=dataset_name, config=config or {})

    def one(item: dict[str, Any]) -> dict[str, Any]:
        t0 = time.perf_counter()
        output: Any = None
        error: str | None = None
        with span(f"eval:{name}", "eval", item.get("input"), run_id=run.id, item_id=item.get("id")) as root:
            root.tag("eval", f"run:{run.id}")
            try:
                output = task(item)
                root.output = output
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
            latency = (time.perf_counter() - t0) * 1000
            # cost of the task alone, before any LLM-judge calls
            llm_costs = [s.cost_usd for s in root.walk() if s.cost_usd is not None]
            # score inside the item's trace, so a judge's model calls are part of this eval trace
            # instead of separate (untagged, production-looking) traces
            scores: dict[str, float | None] = {}
            if error is None:
                with span("score", "eval"):
                    scores = _score_item(scorers, item, output)
        return {
            "item_id": str(item.get("id")),
            "input": _jsonable(item.get("input")),
            "expected": _jsonable(item.get("expected")),
            "output": _jsonable(output),
            "scores": scores,
            "error": error,
            "latency_ms": round(latency, 1),
            "cost_usd": round(sum(llm_costs), 6) if llm_costs else None,
            "trace_id": root.trace_id,
        }

    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        run.results = list(pool.map(one, dataset))
    run.summary = summarize(run.results)
    if upload:
        upload_run(run)
    return run


def upload_run(run: EvalRun) -> None:
    if not exporter.endpoint:
        return
    exporter.flush()
    body = json.dumps({"project": exporter.project, "run": run.to_dict()}).encode()
    req = urllib.request.Request(
        f"{exporter.endpoint}/api/eval-runs",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {exporter.api_key or ''}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        resp.read()
