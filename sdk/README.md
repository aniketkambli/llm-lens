# llmlens (Python SDK)

Zero-dependency tracing and evaluation for LLM apps. Sends to an [llm-lens](../README.md) server.

```python
import anthropic, llmlens

llmlens.init(endpoint="http://localhost:8100", api_key="dev-key", project="demo")
client = llmlens.wrap_anthropic(anthropic.Anthropic())   # every LLM call becomes a span

@llmlens.trace("answer_question")
def answer(question: str) -> str:
    with llmlens.span("retrieve", kind="retrieval", input=question) as s:
        docs = search(question)
        s.set_output([d.id for d in docs])
    reply = client.messages.create(model="claude-opus-5-5", max_tokens=2000, messages=[...])
    return reply.content[0].text
```

- **Spans** nest through `contextvars`, so async code and threads started inside a span work as expected.
- **Export** runs on a background thread in batches with retries. Tracing never raises into your app; with no
  `endpoint`, spans are built but not sent.
- **Cost** is computed per LLM span from token usage (including prompt-cache reads and writes) and the price
  table in `pricing.py`.

## Evals

```python
run = llmlens.evaluate(
    name="hybrid+rerank",
    dataset=items,                         # [{"id", "input", "expected"}, ...]
    task=lambda item: answer(item["input"]["question"]),
    scorers=[llmlens.scorers.llm_judge(client), llmlens.scorers.contains_all("expected.facts", "output.answer")],
    config={"retrieval": "hybrid", "rerank": True},
)
print(run.summary)
```

## CI gate

```bash
llmlens gate --endpoint $LENS_URL --run $NEW --baseline $BASE --metric judge_correctness --max-drop 0.02
```

Exits with 1 when a metric drops by more than the threshold.
