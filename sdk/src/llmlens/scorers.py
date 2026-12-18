"""Ready-made scorers. Each returns a function `(item, output) -> float | None`.

Paths like "expected.answer" or "output.citations" are read with `pick`.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable

Scorer = Callable[[dict[str, Any], Any], Any]


def pick(item: dict[str, Any], output: Any, path: str) -> Any:
    root, _, rest = path.partition(".")
    value: Any = output if root == "output" else item.get(root)
    for part in rest.split(".") if rest else []:
        if isinstance(value, dict):
            value = value.get(part)
        else:
            value = getattr(value, part, None)
    return value


def _norm(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def _named(fn: Scorer, name: str) -> Scorer:
    fn.__name__ = name  # type: ignore[attr-defined]
    return fn


def exact_match(expected: str = "expected", actual: str = "output", name: str = "exact_match") -> Scorer:
    return _named(lambda item, out: float(_norm(pick(item, out, expected)) == _norm(pick(item, out, actual))), name)


def contains_all(expected: str, actual: str = "output", name: str = "contains_all") -> Scorer:
    """Share of the expected phrases (a list) found in the output text."""

    def score(item: dict[str, Any], out: Any) -> float | None:
        phrases = pick(item, out, expected) or []
        if not phrases:
            return None
        text = _norm(pick(item, out, actual))
        return sum(1 for p in phrases if _norm(p) in text) / len(phrases)

    return _named(score, name)


def numeric_close(expected: str, actual: str, rel_tol: float = 0.01, name: str = "numeric_close") -> Scorer:
    def score(item: dict[str, Any], out: Any) -> float | None:
        e, a = pick(item, out, expected), pick(item, out, actual)
        if e is None:
            return None
        try:
            e, a = float(e), float(a)
        except (TypeError, ValueError):
            return 0.0
        return float(abs(e - a) <= rel_tol * max(abs(e), 1e-9))

    return _named(score, name)


JUDGE_PROMPT = """You are grading an answer produced by an AI system against a reference answer.

<question>{question}</question>
<reference_answer>{reference}</reference_answer>
<system_answer>{answer}</system_answer>

Grade the system answer on:
- correctness: 1 if it states the same facts as the reference (wording may differ; extra correct detail is fine), 0.5 if partly right or incomplete, 0 if wrong, contradicting the reference, or a refusal when the reference has an answer.
- If the reference says the information is not available, an answer that says so scores 1, and any invented answer scores 0.

Reply with JSON only: {{"correctness": <0|0.5|1>, "reason": "<one sentence>"}}"""


def llm_judge(
    client: Any,
    question: str = "input.question",
    reference: str = "expected.answer",
    answer: str = "output.answer",
    model: str = "claude-opus-5-5",
    name: str = "judge_correctness",
) -> Scorer:
    """LLM-as-judge correctness on a 0 / 0.5 / 1 scale, using structured JSON output."""

    schema = {
        "type": "object",
        "properties": {
            "correctness": {"type": "number", "enum": [0, 0.5, 1]},
            "reason": {"type": "string"},
        },
        "required": ["correctness", "reason"],
        "additionalProperties": False,
    }

    def score(item: dict[str, Any], out: Any) -> dict[str, Any]:
        prompt = JUDGE_PROMPT.format(
            question=pick(item, out, question),
            reference=pick(item, out, reference),
            answer=pick(item, out, answer),
        )
        response = client.messages.create(
            model=model,
            max_tokens=2000,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": prompt}],
        )
        text = next((b.text for b in response.content if b.type == "text"), "{}")
        data = json.loads(text)
        return {name: float(data["correctness"])}

    return _named(score, name)
