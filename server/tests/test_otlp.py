"""OpenTelemetry ingestion, with spans made and encoded by the real OpenTelemetry SDK.
Needs the dev database (docker compose up -d db)."""

import json
import os

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("LENS_INGEST_KEYS", "test-proj:test-key")

from app.config import settings  # noqa: E402

settings.cache_clear()
from app.main import app  # noqa: E402

from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans  # noqa: E402
from opentelemetry.sdk.resources import Resource  # noqa: E402
from opentelemetry.sdk.trace import TracerProvider  # noqa: E402
from opentelemetry.sdk.trace.export import SimpleSpanProcessor  # noqa: E402
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter  # noqa: E402
from opentelemetry.trace import Status, StatusCode  # noqa: E402

AUTH = {"Authorization": "Bearer test-key"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c
    from app import db

    with db.pool().connection() as conn:
        conn.execute("DELETE FROM traces WHERE project = 'test-proj'")
    db.close()


def make_spans(fail: bool = False):
    exporter = InMemorySpanExporter()
    provider = TracerProvider(resource=Resource.create({"service.name": "support-bot", "deployment.environment.name": "prod"}))
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("test")
    with tracer.start_as_current_span("answer_question") as root:
        with tracer.start_as_current_span("vector_search") as s:
            s.set_attribute("db.system.name", "postgresql")
        with tracer.start_as_current_span("chat claude-haiku-5-5") as llm:
            llm.set_attribute("gen_ai.operation.name", "chat")
            llm.set_attribute("gen_ai.provider.name", "anthropic")
            llm.set_attribute("gen_ai.request.model", "claude-haiku-5-5")
            llm.set_attribute("gen_ai.usage.input_tokens", 1200)
            llm.set_attribute("gen_ai.usage.output_tokens", 300)
            llm.set_attribute("gen_ai.usage.cache_read.input_tokens", 1000)
            llm.set_attribute("gen_ai.system_instructions", json.dumps([{"type": "text", "content": "Answer from the docs."}]))
            llm.set_attribute("gen_ai.input.messages", json.dumps([{"role": "user", "parts": [{"type": "text", "content": "Hi"}]}]))
            llm.set_attribute("gen_ai.output.messages", json.dumps([{"role": "assistant", "parts": [{"type": "text", "content": "Hello"}]}]))
            if fail:
                llm.set_status(Status(StatusCode.ERROR, "overloaded"))
        root.set_attribute("input.value", "Hi")
    return exporter.get_finished_spans()


def post_proto(client, spans):
    body = encode_spans(spans).SerializeToString()
    return client.post("/v1/traces", content=body, headers={**AUTH, "Content-Type": "application/x-protobuf"})


def test_otlp_protobuf_in_two_batches(client):
    spans = make_spans()
    trace_id = format(spans[0].context.trace_id, "032x")
    # children end first, so an exporter can send them before the root
    assert post_proto(client, spans[:2]).status_code == 200
    assert post_proto(client, spans[2:]).status_code == 200
    t = client.get(f"/api/traces/{trace_id}").json()
    assert t["name"] == "answer_question" and t["environment"] == "prod" and "otel" in t["tags"]
    assert t["span_count"] == 3 and t["input_tokens"] == 1200 and t["output_tokens"] == 300
    llm = next(s for s in t["spans"] if s["kind"] == "llm")
    assert llm["model"] == "claude-haiku-5-5" and llm["cache_read_tokens"] == 1000
    assert llm["cost_usd"] == pytest.approx((1200 * 0.10 + 300 * 0.50 + 1000 * 0.01) / 1e6)
    assert llm["input"]["system"][0]["content"] == "Answer from the docs."
    assert next(s for s in t["spans"] if s["name"] == "vector_search")["kind"] == "retrieval"


def test_otlp_json_and_errors(client):
    spans = make_spans(fail=True)
    from google.protobuf.json_format import MessageToDict

    body = MessageToDict(encode_spans(spans))
    import base64

    for rs in body["resourceSpans"]:
        for ss in rs["scopeSpans"]:
            for s in ss["spans"]:
                for k in ("traceId", "spanId", "parentSpanId"):
                    if s.get(k):
                        s[k] = base64.b64decode(s[k]).hex()  # OTLP/JSON carries ids as hex
    r = client.post("/v1/traces", json=body, headers=AUTH)
    assert r.status_code == 200
    t = client.get(f"/api/traces/{format(spans[0].context.trace_id, '032x')}").json()
    assert t["status"] == "error"
    assert next(s for s in t["spans"] if s["kind"] == "llm")["error"] == "overloaded"


def test_otlp_needs_key_and_valid_body(client):
    assert client.post("/v1/traces", content=b"x", headers={"Content-Type": "application/x-protobuf"}).status_code == 401
    assert client.post("/v1/traces", content=b"not protobuf", headers={**AUTH, "Content-Type": "application/x-protobuf"}).status_code == 400


def test_prompt_versions_from_system_prompts(client):
    """Two system prompts sent by one step become v1 and v2 of that step's prompt, with a line diff source."""
    def send(system: str):
        exporter = InMemorySpanExporter()
        provider = TracerProvider(resource=Resource.create({"service.name": "pv"}))
        provider.add_span_processor(SimpleSpanProcessor(exporter))
        tracer = provider.get_tracer("test")
        with tracer.start_as_current_span("summarise"):
            with tracer.start_as_current_span("chat") as llm:
                llm.set_attribute("gen_ai.request.model", "claude-haiku-5-5")
                llm.set_attribute("gen_ai.system_instructions", json.dumps([{"type": "text", "content": system}]))
        assert post_proto(client, exporter.get_finished_spans()).status_code == 200

    send("Summarise in one line.")
    send("Summarise in one line.")
    send("Summarise in two lines.\nCite the source.")
    fam = next(f for f in client.get("/api/prompts", params={"project": "test-proj"}).json() if f["prompt"] == "summarise")
    assert [(v["version"], v["calls"]) for v in fam["versions"]] == [(1, 2), (2, 1)]
    text = client.get(f"/api/prompts/{fam['versions'][1]['hash']}").json()["text"]
    assert "Cite the source." in text
    assert client.get("/api/prompts/nope").status_code == 404
