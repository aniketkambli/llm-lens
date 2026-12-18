import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router'
import { JsonView } from '../components/JsonView'
import { Card, ErrorNote, KindBadge, Loading, StatusDot } from '../components/ui'
import { api, type SpanRow } from '../lib/api'
import { dateTime, ms, num, usd } from '../lib/format'
import { useFetch } from '../lib/useFetch'

const BAR: Record<string, string> = {
  llm: 'bg-accent',
  retrieval: 'bg-accent-2',
  tool: 'bg-warn',
  eval: 'bg-good',
}

/** Depth-first order so children sit under their parent in the waterfall. */
function ordered(spans: SpanRow[]) {
  const kids = new Map<string | null, SpanRow[]>()
  for (const s of spans) kids.set(s.parent_id, [...(kids.get(s.parent_id) ?? []), s])
  const ids = new Set(spans.map((s) => s.id))
  const out: { span: SpanRow; depth: number }[] = []
  const visit = (s: SpanRow, depth: number) => {
    out.push({ span: s, depth })
    for (const c of kids.get(s.id) ?? []) visit(c, depth + 1)
  }
  for (const s of spans) if (!s.parent_id || !ids.has(s.parent_id)) visit(s, 0)
  return out
}

export default function TraceDetail() {
  const { id = '', project = '' } = useParams()
  const { data, error, loading } = useFetch(() => api.trace(id), [id])
  const [selected, setSelected] = useState<string | null>(null)
  const rows = useMemo(() => (data ? ordered(data.spans) : []), [data])
  if (error) return <ErrorNote message={error} />
  if (loading || !data) return <Loading />
  const t0 = new Date(data.start_time).getTime()
  const total = Math.max(1, data.duration_ms ?? 1)
  const active = data.spans.find((s) => s.id === (selected ?? rows[0]?.span.id))
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <Link to={`/p/${project}/traces`} className="text-sm text-muted hover:text-ink">← Traces</Link>
        <h1 className="font-mono text-lg font-semibold">{data.name}</h1>
        <StatusDot status={data.status} />
        <span className="text-[13px] text-muted">{dateTime(data.start_time)}</span>
        <span className="tabular text-[13px] text-muted">{ms(data.duration_ms)} · {num(data.input_tokens + data.output_tokens)} tokens · {usd(data.cost_usd)}</span>
        {data.tags.map((t) => <span key={t} className="rounded bg-panel-2 px-1.5 py-0.5 font-mono text-[11px] text-muted">{t}</span>)}
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <Card title={`Waterfall · ${data.spans.length} spans`}>
          <ol className="space-y-0.5">
            {rows.map(({ span, depth }) => {
              const start = new Date(span.start_time).getTime() - t0
              const left = Math.min(100, (start / total) * 100)
              const width = Math.max(0.6, ((span.duration_ms ?? 0) / total) * 100)
              const isActive = active?.id === span.id
              return (
                <li key={span.id}>
                  <button
                    onClick={() => setSelected(span.id)}
                    className={`grid w-full grid-cols-[minmax(0,15rem)_1fr_4.5rem] items-center gap-3 rounded-md px-2 py-1.5 text-left ${isActive ? 'bg-panel-2' : 'hover:bg-panel-2/60'}`}
                  >
                    <span className="flex min-w-0 items-center gap-1.5" style={{ paddingLeft: depth * 14 }}>
                      <KindBadge kind={span.kind} />
                      <span className={`truncate font-mono text-[12px] ${span.status === 'error' ? 'text-bad' : ''}`}>{span.name}</span>
                    </span>
                    <span className="relative h-2.5 rounded bg-bg">
                      <span className={`absolute inset-y-0 rounded ${BAR[span.kind] ?? 'bg-muted/60'}`} style={{ left: `${left}%`, width: `${Math.min(width, 100 - left)}%` }} />
                    </span>
                    <span className="tabular text-right text-[12px] text-muted">{ms(span.duration_ms)}</span>
                  </button>
                </li>
              )
            })}
          </ol>
        </Card>

        {active && (
          <Card title={<span className="font-mono">{active.name}</span>} action={<KindBadge kind={active.kind} />}>
            <div className="space-y-4">
              <dl className="grid grid-cols-3 gap-3 text-[12.5px]">
                <Meta label="Duration" value={ms(active.duration_ms)} />
                <Meta label="Status" value={active.status} />
                {active.model && <Meta label="Model" value={active.model} mono />}
                {active.kind === 'llm' && (
                  <>
                    <Meta label="Input tokens" value={num(active.input_tokens)} />
                    <Meta label="Output tokens" value={num(active.output_tokens)} />
                    <Meta label="Cache read" value={num(active.cache_read_tokens)} />
                    <Meta label="Cost" value={usd(active.cost_usd)} />
                  </>
                )}
              </dl>
              {active.error && <div className="rounded-lg border border-bad/40 bg-bad/10 p-3 font-mono text-[12px] text-bad">{active.error}</div>}
              {Object.keys(active.attributes ?? {}).length > 0 && <JsonView label="Attributes" value={active.attributes} />}
              <JsonView label="Input" value={active.input} />
              <JsonView label="Output" value={active.output} />
            </div>
          </Card>
        )}
      </div>
    </div>
  )
}

function Meta({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div>
      <dt className="text-faint">{label}</dt>
      <dd className={`tabular mt-0.5 ${mono ? 'font-mono text-[11.5px]' : ''}`}>{value}</dd>
    </div>
  )
}
