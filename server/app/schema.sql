CREATE TABLE IF NOT EXISTS traces (
    id            TEXT PRIMARY KEY,
    project       TEXT NOT NULL,
    name          TEXT NOT NULL,
    environment   TEXT NOT NULL DEFAULT 'dev',
    start_time    TIMESTAMPTZ NOT NULL,
    end_time      TIMESTAMPTZ NOT NULL,
    duration_ms   DOUBLE PRECISION,
    status        TEXT NOT NULL,
    input         JSONB,
    output        JSONB,
    metadata      JSONB NOT NULL DEFAULT '{}',
    tags          TEXT[] NOT NULL DEFAULT '{}',
    input_tokens  INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd      DOUBLE PRECISION,
    span_count    INTEGER NOT NULL DEFAULT 0,
    received_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS traces_project_time ON traces (project, start_time DESC);
CREATE INDEX IF NOT EXISTS traces_tags ON traces USING GIN (tags);

CREATE TABLE IF NOT EXISTS spans (
    id                 TEXT PRIMARY KEY,
    trace_id           TEXT NOT NULL REFERENCES traces(id) ON DELETE CASCADE,
    parent_id          TEXT,
    name               TEXT NOT NULL,
    kind               TEXT NOT NULL,
    start_time         TIMESTAMPTZ NOT NULL,
    end_time           TIMESTAMPTZ NOT NULL,
    duration_ms        DOUBLE PRECISION,
    status             TEXT NOT NULL,
    error              TEXT,
    input              JSONB,
    output             JSONB,
    attributes         JSONB NOT NULL DEFAULT '{}',
    model              TEXT,
    input_tokens       INTEGER NOT NULL DEFAULT 0,
    output_tokens      INTEGER NOT NULL DEFAULT 0,
    cache_read_tokens  INTEGER NOT NULL DEFAULT 0,
    cache_write_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd           DOUBLE PRECISION
);
CREATE INDEX IF NOT EXISTS spans_trace ON spans (trace_id, start_time);
CREATE INDEX IF NOT EXISTS spans_kind_model ON spans (kind, model);

CREATE TABLE IF NOT EXISTS eval_runs (
    id         TEXT PRIMARY KEY,
    project    TEXT NOT NULL,
    name       TEXT NOT NULL,
    dataset    TEXT NOT NULL,
    config     JSONB NOT NULL DEFAULT '{}',
    summary    JSONB NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS eval_runs_project ON eval_runs (project, created_at DESC);

CREATE TABLE IF NOT EXISTS eval_results (
    run_id     TEXT NOT NULL REFERENCES eval_runs(id) ON DELETE CASCADE,
    item_id    TEXT NOT NULL,
    input      JSONB,
    expected   JSONB,
    output     JSONB,
    scores     JSONB NOT NULL DEFAULT '{}',
    error      TEXT,
    latency_ms DOUBLE PRECISION,
    cost_usd   DOUBLE PRECISION,
    trace_id   TEXT,
    PRIMARY KEY (run_id, item_id)
);

-- Prompt versions: a fingerprint of each LLM call's system prompt. Calls from the same step with a
-- different fingerprint are different versions of that step's prompt (see /api/prompts).
ALTER TABLE spans ADD COLUMN IF NOT EXISTS prompt_hash TEXT GENERATED ALWAYS AS (
    CASE WHEN kind = 'llm' AND jsonb_typeof(input) = 'object' AND input ? 'system'
         THEN left(md5((input -> 'system')::text), 12) END
) STORED;
CREATE INDEX IF NOT EXISTS spans_prompt ON spans (prompt_hash) WHERE prompt_hash IS NOT NULL;
