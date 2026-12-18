"""llmlens: tracing and evaluation for LLM applications.

    import llmlens
    llmlens.init(endpoint="http://localhost:8100", api_key="...", project="my-app")
    client = llmlens.wrap_anthropic(anthropic.Anthropic())

    @llmlens.trace("answer", kind="chain")
    def answer(question): ...
"""

from . import scorers
from .anthropic import wrap_anthropic
from .core import Span, current_span, flush, init, span, trace
from .evals import EvalRun, evaluate, summarize, upload_run

__all__ = [
    "EvalRun",
    "Span",
    "current_span",
    "evaluate",
    "flush",
    "init",
    "scorers",
    "span",
    "summarize",
    "trace",
    "upload_run",
    "wrap_anthropic",
]
