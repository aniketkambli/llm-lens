"""Round trip through the HTTP API. Needs the dev database (docker compose up -d db)."""

import os
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("LENS_INGEST_KEYS", "test-proj:test-key")

from app.config import settings  # noqa: E402

settings.cache_clear()
from app.main import app  # noqa: E402

AUTH = {"Authorization": "Bearer test-key"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c
    # leave nothing behind in the shared dev database
    from app import db

    with db.pool().connection() as conn:
        for table in ("eval_runs", "traces"):
            conn.execute(f"DELETE FROM {table} WHERE project = 'test-proj'")
    db.close()


def now():
    return datetime.now(timezone.utc).isoformat()


def trace_body(project="test-proj"):
    tid, root = uuid.uuid4().hex, uuid.uuid4().hex
    return tid, {
        "project": project,
        "traces": [
            {
                "id": tid, "name": "answer", "start_time": now(), "end_time": now(), "duration_ms": 12.5,
                "input": {"q": "hello"}, "output": {"answer": "hi"}, "cost_usd": 0.001,
                "spans": [
                    {"id": root, "name": "answer", "kind": "chain", "start_time": now(), "end_time": now()},
                    {"id": uuid.uuid4().hex, "parent_id": root, "name": "llm", "kind": "llm", "model": "claude-opus-5-5",
                     "start_time": now(), "end_time": now(), "input_tokens": 10, "output_tokens": 5, "cost_usd": 0.001},
                ],
            }
        ],
    }


def test_ingest_requires_key(client):
    _, body = trace_body()
    assert client.post("/api/ingest", json=body).status_code == 401


def test_key_is_scoped_to_project(client):
    _, body = trace_body(project="someone-else")
    assert client.post("/api/ingest", json=body, headers=AUTH).status_code == 403


def test_ingest_and_read_back(client):
    tid, body = trace_body()
    assert client.post("/api/ingest", json=body, headers=AUTH).status_code == 202
    trace = client.get(f"/api/traces/{tid}").json()
    assert len(trace["spans"]) == 2
    listed = client.get("/api/traces", params={"project": "test-proj"}).json()
    assert any(t["id"] == tid for t in listed["items"])
    stats = client.get("/api/stats", params={"project": "test-proj"}).json()
    assert stats["totals"]["traces"] >= 1
    assert any(m["model"] == "claude-opus-5-5" for m in stats["by_model"])


def test_eval_compare_finds_regressions(client):
    def run(scores):
        rid = uuid.uuid4().hex
        return rid, {
            "project": "test-proj",
            "run": {
                "id": rid, "name": "r", "created_at": now(),
                "summary": {"metrics": {"acc": sum(scores.values()) / len(scores)}},
                "results": [{"item_id": k, "scores": {"acc": v}} for k, v in scores.items()],
            },
        }

    a, body_a = run({"q1": 1.0, "q2": 0.0, "q3": 1.0})
    b, body_b = run({"q1": 0.0, "q2": 1.0, "q3": 1.0})
    assert client.post("/api/eval-runs", json=body_a, headers=AUTH).status_code == 201
    assert client.post("/api/eval-runs", json=body_b, headers=AUTH).status_code == 201
    cmp = client.get("/api/eval-runs/compare", params={"a": a, "b": b}).json()
    assert cmp["regressions"] == ["q1"]
    assert cmp["improvements"] == ["q2"]
