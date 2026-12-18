from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class SpanIn(BaseModel):
    id: str = Field(max_length=64)
    parent_id: str | None = Field(default=None, max_length=64)
    name: str = Field(max_length=200)
    kind: str = Field(default="span", max_length=32)
    start_time: datetime
    end_time: datetime
    duration_ms: float | None = None
    status: str = "ok"
    error: str | None = None
    input: Any = None
    output: Any = None
    attributes: dict[str, Any] = {}
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float | None = None


class TraceIn(BaseModel):
    id: str = Field(max_length=64)
    name: str = Field(max_length=200)
    environment: str = "dev"
    start_time: datetime
    end_time: datetime
    duration_ms: float | None = None
    status: str = "ok"
    input: Any = None
    output: Any = None
    tags: list[str] = []
    metadata: dict[str, Any] = {}
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = None
    spans: list[SpanIn] = Field(default_factory=list, max_length=2000)


class IngestBody(BaseModel):
    project: str
    traces: list[TraceIn] = Field(max_length=500)


class EvalResultIn(BaseModel):
    item_id: str
    input: Any = None
    expected: Any = None
    output: Any = None
    scores: dict[str, float | None] = {}
    error: str | None = None
    latency_ms: float | None = None
    cost_usd: float | None = None
    trace_id: str | None = None


class EvalRunIn(BaseModel):
    id: str = Field(max_length=64)
    name: str
    dataset: str = "default"
    config: dict[str, Any] = {}
    summary: dict[str, Any] = {}
    results: list[EvalResultIn] = Field(default_factory=list, max_length=5000)
    created_at: datetime


class RunUpload(BaseModel):
    project: str
    run: EvalRunIn
