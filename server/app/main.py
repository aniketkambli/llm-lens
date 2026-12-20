"""llm-lens server: ingests traces and eval runs, serves the query API and the dashboard."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from psycopg.types.json import Jsonb

from . import db
from .config import settings
from .models import EvalRunIn, IngestBody, RunUpload


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.migrate()
    yield
    db.close()


app = FastAPI(title="llm-lens", version="0.1.0", lifespan=lifespan)


# --- auth -------------------------------------------------------------------
def project_for_key(authorization: str = Header(default="")) -> str:
    key = authorization.removeprefix("Bearer ").strip()
    project = settings().keys().get(key)
    if not key or project is None:
        raise HTTPException(401, "invalid ingest key")
    return project


@app.middleware("http")
async def limit_body(request: Request, call_next):
    length = int(request.headers.get("content-length") or 0)
    if length > settings().max_body_mb * 1024 * 1024:
        from fastapi.responses import JSONResponse

        return JSONResponse({"detail": "body too large"}, status_code=413)
    return await call_next(request)


# --- ingest -----------------------------------------------------------------
@app.post("/api/ingest", status_code=202)
def ingest(body: IngestBody, project: str = Depends(project_for_key)) -> dict[str, int]:
    if body.project != project:
        raise HTTPException(403, f"this key writes to project '{project}', not '{body.project}'")
    with db.pool().connection() as conn, conn.cursor() as cur:
        for t in body.traces:
            cur.execute(
                """
                INSERT INTO traces (id, project, name, environment, start_time, end_time, duration_ms, status,
                                    input, output, metadata, tags, input_tokens, output_tokens, cost_usd, span_count)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (id) DO NOTHING
                """,
                (
                    t.id, project, t.name, t.environment, t.start_time, t.end_time, t.duration_ms, t.status,
                    Jsonb(t.input), Jsonb(t.output), Jsonb(t.metadata), t.tags,
                    t.input_tokens, t.output_tokens, t.cost_usd, len(t.spans),
                ),
            )
            cur.executemany(
                """
                INSERT INTO spans (id, trace_id, parent_id, name, kind, start_time, end_time, duration_ms, status,
                                   error, input, output, attributes, model, input_tokens, output_tokens,
                                   cache_read_tokens, cache_write_tokens, cost_usd)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (id) DO NOTHING
                """,
                [
                    (
                        s.id, t.id, s.parent_id, s.name, s.kind, s.start_time, s.end_time, s.duration_ms,
                        s.status, s.error, Jsonb(s.input), Jsonb(s.output), Jsonb(s.attributes), s.model,
                        s.input_tokens, s.output_tokens, s.cache_read_tokens, s.cache_write_tokens, s.cost_usd,
                    )
                    for s in t.spans
                ],
            )
    return {"accepted": len(body.traces)}


@app.post("/v1/traces")
async def otlp_traces(request: Request, project: str = Depends(project_for_key)) -> Response:
    """OpenTelemetry OTLP/HTTP traces (protobuf or JSON). See otlp.py for the mapping."""
    from . import otlp

    ctype = request.headers.get("content-type", "application/x-protobuf")
    try:
        body = otlp.decode_body(await request.body(), ctype, request.headers.get("content-encoding", ""))
        traces = otlp.group(body)
    except Exception as exc:  # malformed payloads are the client's problem, not a 500
        raise HTTPException(400, f"could not read OTLP payload: {type(exc).__name__}") from exc

    with db.pool().connection() as conn, conn.cursor() as cur:
        for trace_id, spans in traces.items():
            res = spans[0]["_resource"]
            root = next((s for s in spans if not s["parent_id"]), None)
            first = min(spans, key=lambda s: s["start_time"])
            cur.execute(
                """INSERT INTO traces (id, project, name, environment, start_time, end_time, status, metadata, tags)
                   VALUES (%s,%s,%s,%s,%s,%s,'ok',%s,%s) ON CONFLICT (id) DO NOTHING""",
                (
                    trace_id, project, (root or first)["name"],
                    str(res.get("deployment.environment.name") or res.get("deployment.environment") or "dev"),
                    first["start_time"], first["end_time"],
                    Jsonb({"source": "otlp", "service": res.get("service.name")}), ["otel"],
                ),
            )
            cur.execute("SELECT project FROM traces WHERE id = %s", (trace_id,))
            if cur.fetchone()["project"] != project:
                raise HTTPException(403, "trace id belongs to another project")
            cur.executemany(
                """INSERT INTO spans (id, trace_id, parent_id, name, kind, start_time, end_time, duration_ms, status,
                                      error, input, output, attributes, model, input_tokens, output_tokens,
                                      cache_read_tokens, cache_write_tokens, cost_usd)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (id) DO NOTHING""",
                [
                    (s["id"], trace_id, s["parent_id"], s["name"], s["kind"], s["start_time"], s["end_time"],
                     s["duration_ms"], s["status"], s["error"], Jsonb(s["input"]), Jsonb(s["output"]),
                     Jsonb(s["attributes"]), s["model"], s["input_tokens"], s["output_tokens"],
                     s["cache_read_tokens"], s["cache_write_tokens"], s["cost_usd"])
                    for s in spans
                ],
            )
            # totals from every span stored so far; the root span, once it arrives, names the trace
            cur.execute(
                """UPDATE traces t SET
                       start_time = a.start_time, end_time = a.end_time,
                       duration_ms = EXTRACT(EPOCH FROM (a.end_time - a.start_time)) * 1000,
                       span_count = a.n, input_tokens = a.inp, output_tokens = a.outp, cost_usd = a.cost,
                       status = CASE WHEN a.errors > 0 THEN 'error' ELSE 'ok' END,
                       name = COALESCE(r.name, t.name), input = COALESCE(r.input, t.input), output = COALESCE(r.output, t.output)
                   FROM (SELECT min(start_time) start_time, max(end_time) end_time, count(*) n,
                                sum(input_tokens) inp, sum(output_tokens) outp, sum(cost_usd) cost,
                                count(*) FILTER (WHERE status = 'error') errors
                         FROM spans WHERE trace_id = %s) a
                   LEFT JOIN LATERAL (SELECT name, input, output FROM spans
                                      WHERE trace_id = %s AND parent_id IS NULL LIMIT 1) r ON TRUE
                   WHERE t.id = %s""",
                (trace_id, trace_id, trace_id),
            )
    if "json" in ctype:
        return Response("{}", media_type="application/json")
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceResponse

    return Response(ExportTraceServiceResponse().SerializeToString(), media_type="application/x-protobuf")


@app.post("/api/eval-runs", status_code=201)
def upload_eval_run(body: RunUpload, project: str = Depends(project_for_key)) -> dict[str, str]:
    if body.project != project:
        raise HTTPException(403, f"this key writes to project '{project}', not '{body.project}'")
    run: EvalRunIn = body.run
    with db.pool().connection() as conn, conn.cursor() as cur:
        cur.execute(
            """INSERT INTO eval_runs (id, project, name, dataset, config, summary, created_at)
               VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING""",
            (run.id, project, run.name, run.dataset, Jsonb(run.config), Jsonb(run.summary), run.created_at),
        )
        cur.executemany(
            """INSERT INTO eval_results (run_id, item_id, input, expected, output, scores, error, latency_ms,
                                         cost_usd, trace_id)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            [
                (run.id, r.item_id, Jsonb(r.input), Jsonb(r.expected), Jsonb(r.output), Jsonb(r.scores),
                 r.error, r.latency_ms, r.cost_usd, r.trace_id)
                for r in run.results
            ],
        )
    return {"id": run.id}


# --- query ------------------------------------------------------------------
def rows(sql: str, params: Any = ()) -> list[dict[str, Any]]:
    with db.pool().connection() as conn:
        return conn.execute(sql, params).fetchall()


@app.get("/api/health")
def health() -> dict[str, str]:
    rows("SELECT 1")
    return {"status": "ok"}


@app.get("/api/projects")
def projects() -> list[dict[str, Any]]:
    return rows(
        """SELECT project, count(*) AS traces, max(start_time) AS last_seen,
                  coalesce(sum(cost_usd), 0) AS cost_usd
           FROM traces GROUP BY project ORDER BY max(start_time) DESC"""
    )


@app.get("/api/traces")
def list_traces(
    project: str,
    name: str | None = None,
    status: str | None = None,
    q: str | None = None,
    include_evals: bool = False,
    limit: int = Query(50, le=200),
    offset: int = 0,
) -> dict[str, Any]:
    where = ["project = %s"]
    params: list[Any] = [project]
    if name:
        where.append("name = %s")
        params.append(name)
    if status:
        where.append("status = %s")
        params.append(status)
    if q:
        where.append("(input::text ILIKE %s OR output::text ILIKE %s)")
        params += [f"%{q}%", f"%{q}%"]
    if not include_evals:
        where.append("NOT ('eval' = ANY(tags))")
    clause = " AND ".join(where)
    items = rows(
        f"""SELECT id, name, environment, start_time, duration_ms, status, input, output, tags,
                   input_tokens, output_tokens, cost_usd, span_count
            FROM traces WHERE {clause} ORDER BY start_time DESC LIMIT %s OFFSET %s""",
        [*params, limit, offset],
    )
    total = rows(f"SELECT count(*) AS n FROM traces WHERE {clause}", params)[0]["n"]
    names = rows("SELECT DISTINCT name FROM traces WHERE project = %s ORDER BY name", [project])
    return {"items": items, "total": total, "names": [r["name"] for r in names]}


@app.get("/api/traces/{trace_id}")
def get_trace(trace_id: str) -> dict[str, Any]:
    found = rows("SELECT * FROM traces WHERE id = %s", [trace_id])
    if not found:
        raise HTTPException(404, "trace not found")
    trace = found[0]
    trace["spans"] = rows("SELECT * FROM spans WHERE trace_id = %s ORDER BY start_time", [trace_id])
    return trace


@app.get("/api/stats")
def stats(project: str, days: int = Query(14, ge=1, le=90)) -> dict[str, Any]:
    window = [project, days]
    base = "project = %s AND start_time > now() - make_interval(days => %s) AND NOT ('eval' = ANY(tags))"
    totals = rows(
        f"""SELECT count(*) AS traces,
                   count(*) FILTER (WHERE status = 'error') AS errors,
                   coalesce(sum(cost_usd), 0) AS cost_usd,
                   coalesce(sum(input_tokens + output_tokens), 0) AS tokens,
                   percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms) AS p50_ms,
                   percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms) AS p95_ms
            FROM traces WHERE {base}""",
        window,
    )[0]
    daily = rows(
        f"""SELECT date_trunc('day', start_time) AS day, count(*) AS traces,
                   count(*) FILTER (WHERE status = 'error') AS errors,
                   coalesce(sum(cost_usd), 0) AS cost_usd,
                   percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms) AS p50_ms,
                   percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms) AS p95_ms
            FROM traces WHERE {base} GROUP BY 1 ORDER BY 1""",
        window,
    )
    by_name = rows(
        f"""SELECT name, count(*) AS traces,
                   percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms) AS p50_ms,
                   percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms) AS p95_ms,
                   coalesce(avg(cost_usd), 0) AS avg_cost_usd,
                   count(*) FILTER (WHERE status = 'error')::float / count(*) AS error_rate
            FROM traces WHERE {base} GROUP BY name ORDER BY traces DESC""",
        window,
    )
    by_span = rows(
        """SELECT s.name, s.kind, count(*) AS calls,
                  percentile_cont(0.5) WITHIN GROUP (ORDER BY s.duration_ms) AS p50_ms,
                  percentile_cont(0.95) WITHIN GROUP (ORDER BY s.duration_ms) AS p95_ms
           FROM spans s JOIN traces t ON t.id = s.trace_id
           WHERE t.project = %s AND t.start_time > now() - make_interval(days => %s)
             AND NOT ('eval' = ANY(t.tags)) AND s.parent_id IS NOT NULL
           GROUP BY s.name, s.kind ORDER BY p50_ms DESC NULLS LAST LIMIT 12""",
        window,
    )
    by_model = rows(
        """SELECT s.model, count(*) AS calls, sum(s.input_tokens) AS input_tokens,
                  sum(s.output_tokens) AS output_tokens, sum(s.cache_read_tokens) AS cache_read_tokens,
                  coalesce(sum(s.cost_usd), 0) AS cost_usd
           FROM spans s JOIN traces t ON t.id = s.trace_id
           WHERE t.project = %s AND t.start_time > now() - make_interval(days => %s)
             AND s.kind = 'llm' AND s.model IS NOT NULL
           GROUP BY s.model ORDER BY calls DESC""",
        window,
    )
    return {"totals": totals, "daily": daily, "by_name": by_name, "by_span": by_span, "by_model": by_model}


# --- prompt versions ----------------------------------------------------------
# A prompt is the step that makes the call: an explicit `prompt.name` attribute on the LLM span, else
# the parent span's name (with any ":variant" suffix dropped, so redflags:litigation and
# redflags:offer share one prompt), else the LLM span's own name.
PROMPT_FAMILY = "COALESCE(s.attributes->>'prompt.name', split_part(p.name, ':', 1), s.name)"


@app.get("/api/prompts")
def prompts(project: str) -> list[dict[str, Any]]:
    """Every prompt in a project with its versions in the order they first appeared, each with call
    volume, latency, cost, tokens, errors and the eval runs that exercised it."""
    versions = rows(
        f"""SELECT {PROMPT_FAMILY} AS prompt, s.prompt_hash AS hash,
                   count(*) AS calls, min(s.start_time) AS first_seen, max(s.start_time) AS last_seen,
                   percentile_cont(0.5) WITHIN GROUP (ORDER BY s.duration_ms) AS p50_ms,
                   avg(s.cost_usd) AS avg_cost_usd, avg(s.input_tokens) AS avg_input_tokens,
                   avg(s.output_tokens) AS avg_output_tokens,
                   avg(CASE WHEN s.status = 'error' THEN 1.0 ELSE 0.0 END) AS error_rate,
                   array_agg(DISTINCT s.model) FILTER (WHERE s.model IS NOT NULL) AS models
            FROM spans s JOIN traces t ON t.id = s.trace_id LEFT JOIN spans p ON p.id = s.parent_id
            WHERE t.project = %s AND s.prompt_hash IS NOT NULL
            GROUP BY 1, 2 ORDER BY 1, min(s.start_time)""",
        (project,),
    )
    evals = rows(
        f"""SELECT x.hash, r.run_id, er.name, er.dataset, er.created_at, count(*) AS items, sc.key AS metric,
                   avg(sc.value::text::double precision) AS mean
            FROM (SELECT DISTINCT s.trace_id, s.prompt_hash AS hash FROM spans s JOIN traces t ON t.id = s.trace_id
                  WHERE t.project = %s AND s.prompt_hash IS NOT NULL) x
            JOIN eval_results r ON r.trace_id = x.trace_id
            JOIN eval_runs er ON er.id = r.run_id
            CROSS JOIN LATERAL jsonb_each(r.scores) sc
            WHERE jsonb_typeof(sc.value) = 'number'
            GROUP BY 1, 2, 3, 4, 5, 7""",
        (project,),
    )
    runs: dict[str, dict[str, dict[str, Any]]] = {}
    for e in evals:
        run = runs.setdefault(e["hash"], {}).setdefault(
            e["run_id"], {"id": e["run_id"], "name": e["name"], "dataset": e["dataset"], "created_at": e["created_at"], "items": 0, "scores": {}}
        )
        run["scores"][e["metric"]] = round(e["mean"], 4)
        run["items"] = max(run["items"], e["items"])
    out: dict[str, dict[str, Any]] = {}
    for v in versions:
        fam = out.setdefault(v["prompt"], {"prompt": v["prompt"], "versions": []})
        fam["versions"].append({
            **v,
            "version": len(fam["versions"]) + 1,
            "evals": sorted(runs.get(v["hash"], {}).values(), key=lambda r: r["created_at"]),
        })
    return sorted(out.values(), key=lambda f: (-len(f["versions"]), f["prompt"]))


@app.get("/api/prompts/{prompt_hash}")
def prompt_text(prompt_hash: str) -> dict[str, Any]:
    """The system prompt behind a version, as plain text, for reading and diffing."""
    found = rows("SELECT input->'system' AS system FROM spans WHERE prompt_hash = %s LIMIT 1", (prompt_hash,))
    if not found:
        raise HTTPException(404, "prompt version not found")
    system = found[0]["system"]
    if isinstance(system, list):
        text = "\n\n".join(str(b.get("text") or b.get("content") or "") if isinstance(b, dict) else str(b) for b in system)
    else:
        text = system if isinstance(system, str) else json.dumps(system, indent=2)
    return {"hash": prompt_hash, "text": text}


@app.get("/api/eval-runs")
def list_runs(project: str, dataset: str | None = None) -> list[dict[str, Any]]:
    if dataset:
        return rows(
            "SELECT * FROM eval_runs WHERE project = %s AND dataset = %s ORDER BY created_at DESC", [project, dataset]
        )
    return rows("SELECT * FROM eval_runs WHERE project = %s ORDER BY created_at DESC", [project])


@app.get("/api/eval-runs/compare")
def compare_runs(a: str, b: str) -> dict[str, Any]:
    """Item-by-item comparison. `a` is the baseline, `b` the candidate."""
    runs = {r["id"]: r for r in rows("SELECT * FROM eval_runs WHERE id = ANY(%s)", [[a, b]])}
    if a not in runs or b not in runs:
        raise HTTPException(404, "run not found")
    items = rows(
        """SELECT coalesce(x.item_id, y.item_id) AS item_id,
                  coalesce(y.input, x.input) AS input, coalesce(y.expected, x.expected) AS expected,
                  x.output AS output_a, y.output AS output_b, x.scores AS scores_a, y.scores AS scores_b,
                  x.trace_id AS trace_a, y.trace_id AS trace_b
           FROM (SELECT * FROM eval_results WHERE run_id = %s) x
           FULL JOIN (SELECT * FROM eval_results WHERE run_id = %s) y ON x.item_id = y.item_id
           ORDER BY 1""",
        [a, b],
    )
    metrics = sorted(set(runs[a]["summary"].get("metrics", {})) | set(runs[b]["summary"].get("metrics", {})))
    regressions, improvements = [], []
    for it in items:
        sa, sb = it["scores_a"] or {}, it["scores_b"] or {}
        delta = {
            m: round(sb[m] - sa[m], 4)
            for m in metrics
            if isinstance(sa.get(m), (int, float)) and isinstance(sb.get(m), (int, float))
        }
        it["delta"] = delta
        if any(v < 0 for v in delta.values()):
            regressions.append(it["item_id"])
        elif any(v > 0 for v in delta.values()):
            improvements.append(it["item_id"])
    return {
        "a": runs[a],
        "b": runs[b],
        "metrics": metrics,
        "items": items,
        "regressions": regressions,
        "improvements": improvements,
    }


@app.get("/api/eval-runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    found = rows("SELECT * FROM eval_runs WHERE id = %s", [run_id])
    if not found:
        raise HTTPException(404, "run not found")
    run = found[0]
    run["results"] = rows("SELECT * FROM eval_results WHERE run_id = %s ORDER BY item_id", [run_id])
    return run


# --- dashboard ----------------------------------------------------------------
web = settings().web_dir
if (web / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=web / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        candidate = (web / path).resolve()
        if path and candidate.is_file() and web.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(web / "index.html")
