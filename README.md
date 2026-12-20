# llm-lens

[![CI](https://github.com/aniketkambli/llm-lens/actions/workflows/ci.yml/badge.svg)](https://github.com/aniketkambli/llm-lens/actions/workflows/ci.yml)

**Live demo:** https://llm-lens.aniketkambli.site (a read-only snapshot; run it locally for the full app)

Tracing, cost tracking and evaluation for LLM applications: a small, self-hosted alternative to
LangSmith or Langfuse, built from scratch.

- **Python SDK** with zero dependencies: nested spans via `contextvars`, a drop-in wrapper for the
  Anthropic client that records every model call (prompt, reply, tokens, prompt-cache hits, cost, stop
  reason), and a background exporter that batches, retries and never raises into your app.
- **Server**: FastAPI + Postgres. Per-project ingest keys, trace storage with JSONB, and SQL for
  p50/p95 latency, error rate, cost per day and per model.
- **Dashboard**: React. Overview charts, searchable trace list, a waterfall view of each request
  (retrieval, reranking, LLM calls) with inputs and outputs, and eval runs compared item by item.
- **OpenTelemetry ingest**: any app already instrumented with OpenTelemetry can send traces to
  `/v1/traces` (OTLP/HTTP, protobuf or JSON) with no llm-lens code. Spans that follow the GenAI
  semantic conventions become LLM spans with model, tokens, prompt-cache usage, messages and cost.
- **Prompt versions**: every model call's system prompt is fingerprinted, so a prompt edit shows up as a
  new version on its own. The Prompts page lists each version's traffic, latency and cost, the eval
  scores it got, and a line diff of what changed.
- **Evals**: `llmlens.evaluate()` runs a task over a dataset with scorers (exact match, contains,
  numeric, LLM-as-judge with structured output), traces every item, and uploads the run. `llmlens gate`
  fails a CI job when a metric drops against a baseline.

Two other projects report to it: [RHP Lens](https://github.com/aniketkambli/rhp-lens) (RAG over IPO
prospectuses) and [Protocol2Study](https://github.com/aniketkambli/protocol2study) (clinical protocol
extraction). Their live traffic and eval runs are what the demo shows.

![Tour: the overview, one request as a waterfall, prompt versions with their eval scores, two eval runs compared](docs/demo.gif)

**In numbers:** the demo holds 458 traces (3,747 spans) and 11 eval runs from the two other projects;
everything they called cost $0.39 in model tokens, which llm-lens itself worked out per call.

```mermaid
flowchart LR
    app["Your app<br/>llmlens SDK"] -- "batched spans" --> ingest["POST /api/ingest"]
    otel["Any OpenTelemetry app<br/>GenAI spans"] -- "OTLP/HTTP" --> v1["POST /v1/traces"]
    ev["llmlens.evaluate()"] -- "runs + item scores" --> runs["POST /api/eval-runs"]
    ingest --> pg[("Postgres<br/>traces, spans, eval runs<br/>prompt fingerprints")]
    v1 --> pg
    runs --> pg
    pg --> ui["Dashboard<br/>overview, waterfall,<br/>prompts, eval compare"]
    files["Saved run files"] --> gate["llmlens gate<br/>GitHub Action"]
    gate --> pr["Pull request<br/>pass or fail"]
```

![One RHP Lens question as a trace: retrieval steps, reranking and the model call](docs/trace.jpg)

![Two eval runs compared item by item](docs/compare.png)

![Two versions of the RHP Lens answer prompt: eval scores side by side and the line diff of the change](docs/prompts.png)

## Architecture

```
your app ──(llmlens SDK: spans, batched HTTP)──▶ POST /api/ingest ──▶ Postgres (traces, spans)
any OTel app ──(OTLP exporter, GenAI spans)────▶ POST /v1/traces ───▶      (prompt_hash per LLM span)
                                                                      │
eval script ──(llmlens.evaluate)──▶ POST /api/eval-runs ──────────────▶ (eval_runs, eval_results)
                                                                      │
React dashboard ◀── GET /api/stats, /api/traces, /api/prompts, /api/eval-runs/compare ◀┘
```

## Use it

Install the SDK (zero dependencies), start a server (below), and wrap your client:

```bash
pip install "git+https://github.com/aniketkambli/llm-lens#subdirectory=sdk"
```

```python
import anthropic, llmlens

llmlens.init(endpoint="http://localhost:8100", api_key="dev-key", project="demo")
client = llmlens.wrap_anthropic(anthropic.Anthropic())

@llmlens.trace("answer")
def answer(question: str) -> str:
    with llmlens.span("retrieve", kind="retrieval", input=question) as s:
        docs = search(question)
        s.set_output([d.id for d in docs])
    reply = client.messages.create(model="claude-opus-5-5", max_tokens=2000,
                                   messages=[{"role": "user", "content": question}])
    return reply.content[0].text
```

See [sdk/README.md](sdk/README.md) for evals and the CI gate.

### Or send OpenTelemetry

An app that already uses OpenTelemetry needs only an exporter setting, no llm-lens code:

```python
OTLPSpanExporter(endpoint="http://localhost:8100/v1/traces", headers={"Authorization": "Bearer dev-key"})
```

or `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=http://localhost:8100/v1/traces` and
`OTEL_EXPORTER_OTLP_TRACES_HEADERS="Authorization=Bearer dev-key"`. [examples/otel_app.py](examples/otel_app.py)
is a runnable example. Mapping: `gen_ai.request.model` / `gen_ai.response.model` give the model,
`gen_ai.usage.*` the tokens (cache reads and writes included), `gen_ai.system_instructions`,
`gen_ai.input.messages` and `gen_ai.output.messages` the prompt and reply; spans with `db.system` or
`embeddings` become retrieval steps. Exporters send each span as it ends, so a trace can arrive over
several requests: the trace row is upserted and its totals recomputed from all its spans each time.

### Eval gate in CI

This repository is also a GitHub Action. It fails a pull request whose saved eval run scores worse than
the same file on the base branch, with no server and no model calls:

```yaml
- uses: actions/checkout@v7
  with: { fetch-depth: 0 }
- uses: aniketkambli/llm-lens@main
  with:
    run: evals/results/answers.json
    baseline-ref: origin/${{ github.base_ref }}
    metrics: judge_correctness citation_accuracy refusal
    max-drop: "0.02"
```

The job summary shows each metric before and after and the items whose score fell.
[RHP Lens](https://github.com/aniketkambli/rhp-lens/blob/main/.github/workflows/ci.yml) uses it, together
with a check that its saved evals were run with the prompt currently in the code.

### Prompt versions

Nothing to configure. A version is the fingerprint of the system prompt; the prompt it belongs to is the
step that made the call (the parent span's name, or a `prompt.name` attribute on the LLM span). When
you edit a prompt and run your evals again, the Prompts page puts the two versions side by side: the
score change on the same dataset, the change in latency and cost, and the diff.

## Run it locally

Needs Docker, [uv](https://docs.astral.sh/uv/) and Node 20+.

```bash
docker compose up -d db                       # Postgres on 127.0.0.1:5434
cd web && npm ci && npm run build && cd ..    # dashboard
cd server && uv sync
LENS_INGEST_KEYS="demo:dev-key" uv run uvicorn app.main:app --port 8100
# open http://localhost:8100
uv run pytest                                 # SDK and API tests (API tests use the dev database)
```

Or everything in containers: `docker compose --profile app up --build`.

## Design notes

- **Tracing must never break the app.** Export happens on a daemon thread with a bounded queue; a full
  queue drops traces with a warning, network errors are retried three times and then logged.
- **Cost is computed client-side** from token usage, including prompt-cache reads and writes, using a
  price table per model. Unknown models get no cost rather than a wrong one.
- **Keys are scoped**: an ingest key can only write to its own project. Read endpoints are public so the
  demo dashboard needs no login; put the server behind auth for private data.
- **Prompt versions are derived, not declared.** A Postgres generated column hashes each LLM span's system
  prompt, so old traces got versions too, and nobody has to remember to bump a version string. In the
  demo this found the RHP Lens answer prompt's two versions: the one change, telling the model to start
  its refusal with an exact sentence, took the refusal score from 88.9% to 100% on both retrieval setups, with every other score within about a point.
- **Eval items are traces too**, tagged `eval`, so a failing score links straight to the retrieval and
  model calls that produced it. They are excluded from production stats.

## What I'd do next

- **Online evals.** Score a sample of production traces with an LLM judge, so quality is tracked on real
  traffic and not only on the fixed dataset.
- **Alerts.** Notify when cost per request, p95 latency or the error rate crosses a threshold.
- **Auth and retention.** Read endpoints are public for the demo; a real deployment needs login per
  project and a retention policy for prompts and replies.

## Layout

| Path | What it is |
|---|---|
| `sdk/src/llmlens/` | SDK: `core.py` spans and exporter, `anthropic.py` client wrapper, `evals.py`, `scorers.py`, `cli.py` |
| `server/app/` | FastAPI app, SQL schema, request models; `otlp.py` maps OpenTelemetry spans |
| `action.yml` | The eval gate as a GitHub Action |
| `examples/otel_app.py` | A plain OpenTelemetry app sending to llm-lens |
| `server/tests/` | SDK unit tests, API round trips, OpenTelemetry ingest (spans made by the real OTel SDK) and prompt versions |
| `web/` | React + Vite + Tailwind dashboard |
