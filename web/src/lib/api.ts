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

export interface PromptVersion {
  prompt: string
  hash: string
  version: number
  calls: number
  first_seen: string
  last_seen: string
  p50_ms: number | null
  avg_cost_usd: number | null
  avg_input_tokens: number
  avg_output_tokens: number
  error_rate: number
  models: string[] | null
  evals: { id: string; name: string; dataset: string; created_at: string; items: number; scores: Record<string, number> }[]
}
export interface PromptFamily {
  prompt: string
  versions: PromptVersion[]
}

/**
 * The online demo is a static snapshot: the same pages, reading JSON files exported
 * from the server (scripts/export_static.py). Trace filtering then runs in the browser.
 */
export const STATIC = import.meta.env.VITE_STATIC === '1'

type Params = Record<string, string | number | boolean | undefined>

async function file<T>(path: string): Promise<T> {
  const res = await fetch(`/data/${path}.json`)
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
  return res.json() as Promise<T>
}

async function staticGet<T>(path: string, p: Params = {}): Promise<T> {
  if (path === '/stats') return file(`stats/${p.project}-${p.days}`)
  if (path === '/eval-runs') return file(`runs-by-project/${p.project}`)
  if (path === '/eval-runs/compare') return file(`compare/${p.a}-${p.b}`)
  if (path === '/prompts') return file(`prompts/${p.project}`)
  if (path.startsWith('/prompts/')) return file(`prompt-text/${path.slice(9)}`)
  if (path === '/traces') {
    const all = await file<TraceRow[]>(`trace-lists/${p.project}`)
    const q = String(p.q ?? '').toLowerCase()
    const items = all.filter(
      (t) =>
        (!p.name || t.name === p.name) &&
        (!p.status || t.status === p.status) &&
        (p.include_evals || !(t.tags ?? []).includes('eval')) &&
        (!q || `${JSON.stringify(t.input)} ${JSON.stringify(t.output)}`.toLowerCase().includes(q)),
    )
    const offset = Number(p.offset ?? 0)
    const names = [...new Set(all.map((t) => t.name))].sort()
    return { items: items.slice(offset, offset + 50), total: items.length, names } as T
  }
  return file(path.slice(1))
}

async function get<T>(path: string, params?: Params): Promise<T> {
  if (STATIC) return staticGet<T>(path, params)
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
  prompts: (project: string) => get<PromptFamily[]>('/prompts', { project }),
  promptText: (hash: string) => get<{ hash: string; text: string }>(`/prompts/${hash}`),
}
