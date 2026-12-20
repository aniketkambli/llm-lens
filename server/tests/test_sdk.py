"""SDK behaviour that needs no server."""

import asyncio
import json
from types import SimpleNamespace

import llmlens
from llmlens.core import exporter
from llmlens.pricing import cost_usd


def capture():
    out = []
    exporter.on_export = out.append
    return out


def test_nested_spans_form_one_trace():
    out = capture()

    @llmlens.trace("root")
    def root(x):
        with llmlens.span("child", kind="retrieval") as s:
            s.set_output([1, 2])
        return x * 2

    assert root(3) == 6
    (trace,) = out
    assert trace["name"] == "root"
    names = {s["name"]: s for s in trace["spans"]}
    assert names["child"]["parent_id"] == names["root"]["id"]
    assert trace["output"] == 6
    assert trace["input"] == {"x": 3}


def test_error_marks_trace_and_reraises():
    out = capture()

    @llmlens.trace("boom")
    def boom():
        raise ValueError("bad")

    try:
        boom()
    except ValueError:
        pass
    assert out[-1]["status"] == "error"
    assert "ValueError" in out[-1]["spans"][0]["error"]


def test_async_spans():
    out = capture()

    @llmlens.trace("async_root")
    async def run():
        with llmlens.span("inner"):
            await asyncio.sleep(0)
        return "ok"

    assert asyncio.run(run()) == "ok"
    assert len(out[-1]["spans"]) == 2


def test_anthropic_wrapper_records_usage_and_cost():
    out = capture()
    message = SimpleNamespace(
        model="claude-opus-5-5",
        stop_reason="end_turn",
        content=[SimpleNamespace(type="text", text="hi")],
        usage=SimpleNamespace(
            input_tokens=1000, output_tokens=500, cache_read_input_tokens=2000, cache_creation_input_tokens=0
        ),
    )
    fake = SimpleNamespace(
        messages=SimpleNamespace(create=lambda **kw: message),
        beta=SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: message)),
    )
    client = llmlens.wrap_anthropic(fake)
    client.messages.create(model="claude-opus-5-5", max_tokens=10, messages=[{"role": "user", "content": "x"}])
    span = out[-1]["spans"][0]
    assert span["kind"] == "llm"
    assert span["output_tokens"] == 500
    assert span["cost_usd"] == cost_usd("claude-opus-5-5", 1000, 500, 2000)
    assert out[-1]["cost_usd"] == span["cost_usd"]


def test_pricing_unknown_model_has_no_cost():
    assert cost_usd("some-other-model", 10, 10) is None
    assert cost_usd("claude-opus-5-5", 1_000_000, 0) == 4.0


def test_evaluate_scores_and_summary():
    capture()
    data = [
        {"id": "a", "input": {"q": "x"}, "expected": {"facts": ["alpha"]}},
        {"id": "b", "input": {"q": "y"}, "expected": {"facts": ["beta", "gamma"]}},
    ]
    run = llmlens.evaluate(
        name="t",
        dataset=data,
        task=lambda item: {"answer": "alpha beta"},
        scorers=[llmlens.scorers.contains_all("expected.facts", "output.answer")],
        upload=False,
    )
    assert run.summary["metrics"]["contains_all"] == 0.75
    assert all(r["trace_id"] for r in run.results)


def test_gate_on_saved_run_files(tmp_path, capsys, monkeypatch):
    from llmlens.cli import gate

    def run(name, correctness, items):
        return {
            "id": name, "name": name,
            "summary": {"metrics": {"judge_correctness": correctness, "refusal": 1.0}},
            "results": [{"item_id": i, "scores": {"judge_correctness": s, "refusal": None}} for i, s in items.items()],
        }

    base, same, worse = tmp_path / "base.json", tmp_path / "same.json", tmp_path / "worse.json"
    base.write_text(json.dumps(run("base", 0.95, {"q1": 1.0, "q2": 1.0})))
    same.write_text(json.dumps(run("same", 0.94, {"q1": 1.0, "q2": 1.0})))
    worse.write_text(json.dumps(run("worse", 0.80, {"q1": 1.0, "q2": 0.5})))
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    args = ["--baseline", str(base), "--metric", "judge_correctness", "--metric", "refusal", "--max-drop", "0.02"]
    assert gate(["--run", str(same), *args]) == 0
    assert gate(["--run", str(worse), *args]) == 1
    out = capsys.readouterr().out
    assert "FAIL judge_correctness" in out and "q2: judge_correctness 1 -> 0.5" in out
    assert "**Result: FAIL**" in summary.read_text()
    assert gate(["--run", "no-such-id", *args]) == 2  # not a file and no endpoint
