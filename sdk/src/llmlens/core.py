"""Spans, traces and the background exporter.

A trace is a tree of spans. The span that has no parent is the root; when it ends,
the whole tree is queued and a background thread sends it to the llm-lens server.
Nothing here ever raises into the application: tracing failures are logged and dropped.
"""

from __future__ import annotations

import atexit
import contextvars
import functools
import inspect
import json
import logging
import queue
import threading
import time
import traceback
import urllib.request
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, TypeVar

log = logging.getLogger("llmlens")

_current: contextvars.ContextVar["Span | None"] = contextvars.ContextVar("llmlens_span", default=None)

MAX_FIELD_CHARS = 20_000  # long prompts and documents are truncated before export

F = TypeVar("F", bound=Callable[..., Any])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _jsonable(value: Any, limit: int = MAX_FIELD_CHARS) -> Any:
    """Best-effort conversion to JSON, truncating large strings."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value if len(value) <= limit else value[:limit] + f"... [{len(value) - limit} chars truncated]"
    if isinstance(value, dict):
        return {str(k): _jsonable(v, limit) for k, v in list(value.items())[:200]}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v, limit) for v in list(value)[:200]]
    for attr in ("model_dump", "to_dict", "dict"):
        fn = getattr(value, attr, None)
        if callable(fn):
            try:
                return _jsonable(fn(), limit)
            except Exception:
                pass
    return _jsonable(repr(value), limit)


@dataclass
class Span:
    name: str
    kind: str = "span"  # chain | llm | retrieval | tool | eval | span
    trace_id: str = ""
    parent_id: str | None = None
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    start_time: datetime = field(default_factory=_now)
    end_time: datetime | None = None
    status: str = "ok"
    error: str | None = None
    input: Any = None
    output: Any = None
    attributes: dict[str, Any] = field(default_factory=dict)
    # LLM usage, filled by record_llm()
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float | None = None
    _children: list["Span"] = field(default_factory=list, repr=False)
    _t0: float = field(default_factory=time.perf_counter, repr=False)
    _token: Any = field(default=None, repr=False)
    tags: list[str] = field(default_factory=list)

    # --- public helpers -------------------------------------------------
    def set_input(self, value: Any) -> None:
        self.input = value

    def set_output(self, value: Any) -> None:
        self.output = value

    def set(self, **attributes: Any) -> None:
        self.attributes.update(attributes)

    def tag(self, *tags: str) -> None:
        self.tags.extend(tags)

    def record_llm(
        self,
        model: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cache_read_tokens: int = 0,
        cache_write_tokens: int = 0,
    ) -> None:
        from .pricing import cost_usd

        self.kind = "llm"
        self.model = model
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.cache_read_tokens += cache_read_tokens
        self.cache_write_tokens += cache_write_tokens
        self.cost_usd = cost_usd(
            model, self.input_tokens, self.output_tokens, self.cache_read_tokens, self.cache_write_tokens
        )

    def record_anthropic_usage(self, message: Any) -> None:
        """Read model and token usage from an Anthropic Message object."""
        usage = getattr(message, "usage", None)
        if usage is None:
            return
        self.record_llm(
            model=getattr(message, "model", None) or self.model or "unknown",
            input_tokens=getattr(usage, "input_tokens", 0) or 0,
            output_tokens=getattr(usage, "output_tokens", 0) or 0,
            cache_read_tokens=getattr(usage, "cache_read_input_tokens", 0) or 0,
            cache_write_tokens=getattr(usage, "cache_creation_input_tokens", 0) or 0,
        )
        stop = getattr(message, "stop_reason", None)
        if stop:
            self.attributes["stop_reason"] = stop

    @property
    def duration_ms(self) -> float | None:
        if self.end_time is None:
            return None
        return round((self.end_time - self.start_time).total_seconds() * 1000, 2)

    # --- serialisation --------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "trace_id": self.trace_id,
            "parent_id": self.parent_id,
            "name": self.name,
            "kind": self.kind,
            "start_time": self.start_time.isoformat(),
            "end_time": (self.end_time or _now()).isoformat(),
            "duration_ms": self.duration_ms,
            "status": self.status,
            "error": self.error,
            "input": _jsonable(self.input),
            "output": _jsonable(self.output),
            "attributes": _jsonable(self.attributes),
            "model": self.model,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "cache_write_tokens": self.cache_write_tokens,
            "cost_usd": self.cost_usd,
        }

    def walk(self):
        yield self
        for child in self._children:
            yield from child.walk()


class _Exporter:
    """Sends finished traces to the server from a daemon thread, in batches."""

    def __init__(self) -> None:
        self.endpoint: str | None = None
        self.api_key: str | None = None
        self.project: str = "default"
        self.environment: str = "dev"
        self.enabled = False
        self.queue: "queue.Queue[dict[str, Any]]" = queue.Queue(maxsize=10_000)
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self.on_export: Callable[[dict[str, Any]], None] | None = None  # test hook

    def start(self) -> None:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="llmlens-exporter", daemon=True)
                self._thread.start()

    def submit(self, trace: dict[str, Any]) -> None:
        if self.on_export:
            self.on_export(trace)
        if not self.enabled:
            return
        try:
            self.queue.put_nowait(trace)
        except queue.Full:
            log.warning("llmlens: export queue full, dropping trace")

    def _run(self) -> None:
        while True:
            batch = [self.queue.get()]
            deadline = time.monotonic() + 1.0
            while len(batch) < 50 and time.monotonic() < deadline:
                try:
                    batch.append(self.queue.get(timeout=max(0.0, deadline - time.monotonic())))
                except queue.Empty:
                    break
            self._send(batch)
            for _ in batch:
                self.queue.task_done()

    def _send(self, batch: list[dict[str, Any]]) -> None:
        body = json.dumps({"project": self.project, "traces": batch}).encode()
        req = urllib.request.Request(
            f"{self.endpoint}/api/ingest",
            data=body,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key or ''}"},
            method="POST",
        )
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    resp.read()
                return
            except Exception as exc:  # network errors must never reach the app
                if attempt == 2:
                    log.warning("llmlens: failed to export %d trace(s): %s", len(batch), exc)
                time.sleep(0.5 * (attempt + 1))

    def flush(self, timeout: float = 10.0) -> None:
        if not self.enabled:
            return
        end = time.monotonic() + timeout
        while self.queue.unfinished_tasks and time.monotonic() < end:
            time.sleep(0.05)


exporter = _Exporter()
atexit.register(exporter.flush)


def init(
    endpoint: str | None,
    api_key: str | None = None,
    project: str = "default",
    environment: str = "dev",
) -> None:
    """Configure export. With no endpoint, spans are still built but never sent."""
    exporter.endpoint = endpoint.rstrip("/") if endpoint else None
    exporter.api_key = api_key
    exporter.project = project
    exporter.environment = environment
    exporter.enabled = bool(endpoint)
    if exporter.enabled:
        exporter.start()


def flush(timeout: float = 10.0) -> None:
    exporter.flush(timeout)


def current_span() -> Span | None:
    return _current.get()


def _start(name: str, kind: str, input: Any = None, **attributes: Any) -> Span:
    parent = _current.get()
    span = Span(name=name, kind=kind, input=input, attributes=dict(attributes))
    if parent is None:
        span.trace_id = uuid.uuid4().hex
    else:
        span.trace_id = parent.trace_id
        span.parent_id = parent.id
        parent._children.append(span)
    span._token = _current.set(span)
    return span


def _finish(span: Span, exc: BaseException | None = None) -> None:
    span.end_time = _now()
    if exc is not None:
        span.status = "error"
        span.error = "".join(traceback.format_exception_only(type(exc), exc)).strip()
    try:
        _current.reset(span._token)
    except ValueError:
        _current.set(None)
    if span.parent_id is None:
        _export(span)


def _export(root: Span) -> None:
    spans = list(root.walk())
    llm = [s for s in spans if s.kind == "llm"]
    costs = [s.cost_usd for s in llm if s.cost_usd is not None]
    trace = {
        "id": root.trace_id,
        "name": root.name,
        "environment": exporter.environment,
        "start_time": root.start_time.isoformat(),
        "end_time": (root.end_time or _now()).isoformat(),
        "duration_ms": root.duration_ms,
        "status": "error" if any(s.status == "error" for s in spans) else "ok",
        "input": _jsonable(root.input),
        "output": _jsonable(root.output),
        "tags": root.tags,
        "metadata": _jsonable(root.attributes),
        "input_tokens": sum(s.input_tokens for s in llm),
        "output_tokens": sum(s.output_tokens for s in llm),
        "cost_usd": round(sum(costs), 6) if costs else None,
        "spans": [s.to_dict() for s in spans],
    }
    exporter.submit(trace)


class span:  # noqa: N801 - used like a function: `with llmlens.span(...) as s:`
    """Context manager that opens a span under the current one (or starts a trace)."""

    def __init__(self, name: str, kind: str = "span", input: Any = None, **attributes: Any) -> None:
        self._args = (name, kind, input, attributes)
        self.span: Span | None = None

    def __enter__(self) -> Span:
        name, kind, input, attributes = self._args
        self.span = _start(name, kind, input, **attributes)
        return self.span

    def __exit__(self, exc_type, exc, tb) -> bool:
        assert self.span is not None
        _finish(self.span, exc)
        return False

    async def __aenter__(self) -> Span:
        return self.__enter__()

    async def __aexit__(self, exc_type, exc, tb) -> bool:
        return self.__exit__(exc_type, exc, tb)


def _call_input(fn: Callable[..., Any], args: tuple, kwargs: dict) -> Any:
    try:
        bound = inspect.signature(fn).bind_partial(*args, **kwargs)
        return {k: v for k, v in bound.arguments.items() if k not in ("self", "cls")}
    except Exception:
        return {"args": args, "kwargs": kwargs}


def trace(name: str | None = None, kind: str = "chain", capture_io: bool = True) -> Callable[[F], F]:
    """Decorator: run the function inside a span, recording arguments and return value."""

    def decorator(fn: F) -> F:
        span_name = name or fn.__qualname__

        if inspect.iscoroutinefunction(fn):

            @functools.wraps(fn)
            async def async_wrapper(*args, **kwargs):
                with span(span_name, kind, _call_input(fn, args, kwargs) if capture_io else None) as s:
                    result = await fn(*args, **kwargs)
                    if capture_io:
                        s.output = result
                    return result

            return async_wrapper  # type: ignore[return-value]

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            with span(span_name, kind, _call_input(fn, args, kwargs) if capture_io else None) as s:
                result = fn(*args, **kwargs)
                if capture_io:
                    s.output = result
                return result

        return wrapper  # type: ignore[return-value]

    return decorator
