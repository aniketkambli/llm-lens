export type Json = unknown

export interface TraceRow {
  id: string
  name: string
  environment: string
  start_time: string
  duration_ms: number | null
  status: 'ok' | 'error'
  input: Json
  output: Json
  tags: string[]
  input_tokens: number
  output_tokens: number
  cost_usd: number | null
  span_count: number
}

export interface SpanRow {
  id: string
  trace_id: string
  parent_id: string | null
  name: string
  kind: string
  start_time: string
  end_time: string
  duration_ms: number | null
  status: string
  error: string | null
  input: Json
  output: Json
  attributes: Record<string, Json>
  model: string | null
  input_tokens: number
  output_tokens: number
  cache_read_tokens: number
  cache_write_tokens: number
  cost_usd: number | null
}

export interface TraceDetail extends TraceRow {
  project: string
  metadata: Record<string, Json>
  spans: SpanRow[]
}

export interface Stats {
  totals: { traces: number; errors: number; cost_usd: number; tokens: number; p50_ms: number | null; p95_ms: number | null }
  daily: { day: string; traces: number; errors: number; cost_usd: number; p50_ms: number; p95_ms: number }[]
  by_name: { name: string; traces: number; p50_ms: number; p95_ms: number; avg_cost_usd: number; error_rate: number }[]
  by_span: { name: string; kind: string; calls: number; p50_ms: number; p95_ms: number }[]
  by_model: { model: string; calls: number; input_tokens: number; output_tokens: number; cache_read_tokens: number; cost_usd: number }[]
}

export interface EvalRun {
  id: string
  project: string
  name: string
  dataset: string
  config: Record<string, Json>
  summary: {
    items?: number
    errors?: number
    metrics?: Record<string, number>
    latency_p50_ms?: number
    latency_p95_ms?: number
    cost_usd?: number
  }
  created_at: string
}

export interface EvalResult {
  item_id: string
  input: Json
  expected: Json
  output: Json
  scores: Record<string, number | null>
  error: string | null
  latency_ms: number | null
  cost_usd: number | null
  trace_id: string | null
}

export interface Comparison {
  a: EvalRun
  b: EvalRun
  metrics: string[]
  items: {
    item_id: string
    input: Json
    expected: Json
    output_a: Json
    output_b: Json
    scores_a: Record<string, number | null> | null
    scores_b: Record<string, number | null> | null
    trace_a: string | null
    trace_b: string | null
    delta: Record<string, number>
  }[]
  regressions: string[]
  improvements: string[]
}

async function get<T>(path: string, params?: Record<string, string | number | boolean | undefined>): Promise<T> {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(params ?? {})) if (v !== undefined && v !== '') qs.set(k, String(v))
  const res = await fetch(`/api${path}${qs.size ? `?${qs}` : ''}`)
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
  return res.json() as Promise<T>
}

export const api = {
  projects: () => get<{ project: string; traces: number; last_seen: string; cost_usd: number }[]>('/projects'),
  stats: (project: string, days: number) => get<Stats>('/stats', { project, days }),
  traces: (p: { project: string; name?: string; status?: string; q?: string; offset?: number; include_evals?: boolean }) =>
    get<{ items: TraceRow[]; total: number; names: string[] }>('/traces', p),
  trace: (id: string) => get<TraceDetail>(`/traces/${id}`),
  runs: (project: string) => get<EvalRun[]>('/eval-runs', { project }),
  run: (id: string) => get<EvalRun & { results: EvalResult[] }>(`/eval-runs/${id}`),
  compare: (a: string, b: string) => get<Comparison>('/eval-runs/compare', { a, b }),
}
