"""Automatic tracing for the Anthropic Python SDK.

    client = llmlens.wrap_anthropic(anthropic.Anthropic())

Every `messages.create`, `messages.parse` and `messages.stream` call (and the same under
`client.beta.messages`) becomes an `llm` span with the model, prompt, response, token usage,
cost and stop reason. The wrapped client is otherwise the original one.
"""

from __future__ import annotations

from typing import Any

from .core import span

_TRACED = {"create", "parse"}


def _request_input(kwargs: dict[str, Any]) -> dict[str, Any]:
    keep = ("system", "messages", "tools", "output_config", "max_tokens", "thinking")
    return {k: kwargs[k] for k in keep if k in kwargs}


def _response_output(message: Any) -> Any:
    blocks = []
    for block in getattr(message, "content", []) or []:
        btype = getattr(block, "type", None)
        if btype == "text":
            blocks.append({"type": "text", "text": block.text})
        elif btype == "tool_use":
            blocks.append({"type": "tool_use", "name": block.name, "input": block.input})
        elif btype:
            blocks.append({"type": btype})
    return blocks


class _StreamManager:
    """Wraps the SDK's stream context manager so the span closes with the stream."""

    def __init__(self, inner: Any, name: str, kwargs: dict[str, Any]) -> None:
        self._inner = inner
        self._ctx = span(name, "llm", _request_input(kwargs), streaming=True)
        self._stream = None

    def __enter__(self):
        self._span = self._ctx.__enter__()
        self._span.model = self._model_hint
        self._stream = self._inner.__enter__()
        return self._stream

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc is None and self._stream is not None:
                final = self._stream.get_final_message()
                self._span.record_anthropic_usage(final)
                self._span.output = _response_output(final)
        except Exception:
            pass
        result = self._inner.__exit__(exc_type, exc, tb)
        self._ctx.__exit__(exc_type, exc, tb)
        return result


class _Messages:
    def __init__(self, inner: Any, prefix: str) -> None:
        self._inner = inner
        self._prefix = prefix

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._inner, name)
        if name in _TRACED and callable(attr):

            def traced(*args: Any, **kwargs: Any) -> Any:
                with span(f"{self._prefix}.{name}", "llm", _request_input(kwargs)) as s:
                    s.model = kwargs.get("model")
                    result = attr(*args, **kwargs)
                    s.record_anthropic_usage(result)
                    s.output = _response_output(result)
                    if getattr(result, "stop_reason", None) == "refusal":
                        s.status = "error"
                        s.error = "refusal"
                    return result

            return traced
        if name == "stream" and callable(attr):

            def traced_stream(*args: Any, **kwargs: Any) -> Any:
                manager = _StreamManager(attr(*args, **kwargs), f"{self._prefix}.stream", kwargs)
                manager._model_hint = kwargs.get("model")
                return manager

            return traced_stream
        return attr


class _Beta:
    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.messages = _Messages(inner.messages, "anthropic.beta.messages")

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class TracedAnthropic:
    def __init__(self, client: Any) -> None:
        self._client = client
        self.messages = _Messages(client.messages, "anthropic.messages")
        self.beta = _Beta(client.beta)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)


def wrap_anthropic(client: Any) -> TracedAnthropic:
    return TracedAnthropic(client)
