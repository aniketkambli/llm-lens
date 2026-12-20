"""OpenTelemetry (OTLP/HTTP) trace ingestion.

Any app instrumented with OpenTelemetry can send traces here: point its OTLP exporter at
`<llm-lens>/v1/traces` with `Authorization: Bearer <ingest key>`. Both OTLP encodings are accepted
(protobuf, the exporters' default, and JSON), gzip or not.

Spans that follow the OpenTelemetry GenAI semantic conventions become LLM spans: model, token
usage (including prompt-cache reads and writes), system instructions, input and output messages,
and a cost from the same price table the SDK uses. Other spans keep their name, timing, status and
attributes. Spans of one trace may arrive over several requests (exporters send each span as it
ends), so the trace row is upserted and its totals recomputed from its spans every time.
"""

from __future__ import annotations

import base64
import gzip
import json
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from llmlens.pricing import cost_usd

GENAI_LLM_OPERATIONS = {"chat", "text_completion", "generate_content", "invoke_agent", "execute_tool"}


def decode_body(raw: bytes, content_type: str, content_encoding: str) -> dict[str, Any]:
    """The request as an OTLP/JSON-shaped dict (ids as hex), whatever encoding it came in."""
    if content_encoding.lower() == "gzip":
        raw = gzip.decompress(raw)
    if "json" in content_type:
        return json.loads(raw or b"{}")
    from google.protobuf.json_format import MessageToDict
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

    msg = ExportTraceServiceRequest()
    msg.ParseFromString(raw)
    body = MessageToDict(msg)
    # protobuf JSON mapping writes bytes as base64; OTLP/JSON uses hex for trace and span ids
    for rs in body.get("resourceSpans", []):
        for ss in rs.get("scopeSpans", []):
            for span in ss.get("spans", []):
                for key in ("traceId", "spanId", "parentSpanId"):
                    if span.get(key):
                        span[key] = base64.b64decode(span[key]).hex()
    return body


def _value(v: dict[str, Any]) -> Any:
    if "stringValue" in v:
        return v["stringValue"]
    if "intValue" in v:
        return int(v["intValue"])
    if "doubleValue" in v:
        return float(v["doubleValue"])
    if "boolValue" in v:
        return bool(v["boolValue"])
    if "arrayValue" in v:
        return [_value(x) for x in v["arrayValue"].get("values", [])]
    if "kvlistValue" in v:
        return attrs(v["kvlistValue"].get("values", []))
    if "bytesValue" in v:
        return v["bytesValue"]
    return None


def attrs(items: list[dict[str, Any]]) -> dict[str, Any]:
    return {a["key"]: _value(a.get("value", {})) for a in items}


def _json_attr(a: dict[str, Any], key: str) -> Any:
    """GenAI message attributes are JSON strings in most instrumentations; parse when we can."""
    v = a.get(key)
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return v
    return v


def _time(nanos: str | int | None) -> datetime:
    return datetime.fromtimestamp(int(nanos or 0) / 1e9, tz=timezone.utc)


def _int(a: dict[str, Any], *keys: str) -> int:
    for k in keys:
        if a.get(k) is not None:
            return int(a[k])
    return 0


def convert_span(span: dict[str, Any], resource: dict[str, Any]) -> dict[str, Any]:
    """One OTLP span as a row for the spans table."""
    a = attrs(span.get("attributes", []))
    start, end = _time(span.get("startTimeUnixNano")), _time(span.get("endTimeUnixNano"))
    status = span.get("status", {})
    failed = status.get("code") in (2, "STATUS_CODE_ERROR")
    op = a.get("gen_ai.operation.name")
    model = a.get("gen_ai.response.model") or a.get("gen_ai.request.model")
    is_llm = bool(model) or op in GENAI_LLM_OPERATIONS

    if is_llm:
        kind = "llm"
    elif op == "embeddings" or a.get("db.system") or a.get("db.system.name") or "retriev" in span.get("name", "").lower():
        kind = "retrieval"
    elif not span.get("parentSpanId"):
        kind = "chain"
    else:
        kind = "span"

    inp = out = None
    if is_llm:
        system = _json_attr(a, "gen_ai.system_instructions")
        messages = _json_attr(a, "gen_ai.input.messages") or _json_attr(a, "gen_ai.prompt")
        if system is not None or messages is not None:
            inp = {k: v for k, v in (("system", system), ("messages", messages)) if v is not None}
        out = _json_attr(a, "gen_ai.output.messages") or _json_attr(a, "gen_ai.completion")
    else:
        inp, out = a.get("input.value"), a.get("output.value")

    in_tok = _int(a, "gen_ai.usage.input_tokens", "gen_ai.usage.prompt_tokens")
    out_tok = _int(a, "gen_ai.usage.output_tokens", "gen_ai.usage.completion_tokens")
    cache_read = _int(a, "gen_ai.usage.cache_read.input_tokens", "gen_ai.usage.cache_read_input_tokens")
    cache_write = _int(a, "gen_ai.usage.cache_creation.input_tokens", "gen_ai.usage.cache_creation_input_tokens")
    skip = {"gen_ai.system_instructions", "gen_ai.input.messages", "gen_ai.output.messages", "gen_ai.prompt",
            "gen_ai.completion", "input.value", "output.value"}
    return {
        "id": span["spanId"],
        "trace_id": span["traceId"],
        "parent_id": span.get("parentSpanId") or None,
        "name": span.get("name", "span")[:200],
        "kind": kind,
        "start_time": start,
        "end_time": end,
        "duration_ms": round((end - start).total_seconds() * 1000, 3),
        "status": "error" if failed else "ok",
        "error": status.get("message") if failed else None,
        "input": inp,
        "output": out,
        "attributes": {**{k: v for k, v in a.items() if k not in skip}, "otel.scope": span.get("_scope")},
        "model": model,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "cache_read_tokens": cache_read,
        "cache_write_tokens": cache_write,
        "cost_usd": cost_usd(model, in_tok, out_tok, cache_read, cache_write) if model else None,
        "_resource": resource,
    }


def group(body: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Spans of the request, converted and grouped by trace id."""
    traces: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rs in body.get("resourceSpans", []):
        resource = attrs(rs.get("resource", {}).get("attributes", []))
        for ss in rs.get("scopeSpans", []):
            scope = ss.get("scope", {}).get("name")
            for span in ss.get("spans", []):
                if not span.get("traceId") or not span.get("spanId"):
                    continue
                span["_scope"] = scope
                s = convert_span(span, resource)
                traces[s["trace_id"]].append(s)
    return traces
