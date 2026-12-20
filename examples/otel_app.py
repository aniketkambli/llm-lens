"""An app that knows nothing about llm-lens: plain OpenTelemetry, pointed at llm-lens.

    pip install opentelemetry-sdk opentelemetry-exporter-otlp-proto-http
    python examples/otel_app.py   # then open http://localhost:8100/p/demo/traces

Real apps usually get these GenAI spans from an auto-instrumentation library (OpenLLMetry,
OpenInference, the official opentelemetry-instrumentation packages); here they are set by hand
so the example runs without a model or an API key.
"""

import json

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

provider = TracerProvider(resource=Resource.create({"service.name": "otel-example"}))
provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(
    endpoint="http://localhost:8100/v1/traces",
    headers={"Authorization": "Bearer dev-key"},   # the ingest key decides the project
)))
trace.set_tracer_provider(provider)
tracer = trace.get_tracer("example")

with tracer.start_as_current_span("answer_question") as root:
    root.set_attribute("input.value", "What does the warranty cover?")
    with tracer.start_as_current_span("search_docs") as s:
        s.set_attribute("db.system.name", "postgresql")
    with tracer.start_as_current_span("chat claude-haiku-5-5") as llm:
        llm.set_attribute("gen_ai.operation.name", "chat")
        llm.set_attribute("gen_ai.provider.name", "anthropic")
        llm.set_attribute("gen_ai.request.model", "claude-haiku-5-5")
        llm.set_attribute("gen_ai.system_instructions", json.dumps([{"type": "text", "content": "Answer only from the warranty text."}]))
        llm.set_attribute("gen_ai.input.messages", json.dumps([{"role": "user", "parts": [{"type": "text", "content": "What does the warranty cover?"}]}]))
        llm.set_attribute("gen_ai.output.messages", json.dumps([{"role": "assistant", "parts": [{"type": "text", "content": "Parts and labour for two years."}]}]))
        llm.set_attribute("gen_ai.usage.input_tokens", 850)
        llm.set_attribute("gen_ai.usage.output_tokens", 40)
    root.set_attribute("output.value", "Parts and labour for two years.")

provider.shutdown()  # flush before exit
print("sent")
