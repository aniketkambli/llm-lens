import { Fragment, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { JsonView } from '../components/JsonView'
import { Card, ErrorNote, Loading, Td, Th } from '../components/ui'
import { api } from '../lib/api'
import { ms, preview, usd } from '../lib/format'
import { useFetch } from '../lib/useFetch'
import { scoreClass } from './RunDetail'

export default function Compare() {
  const { project = '' } = useParams()
  const [params] = useSearchParams()
  const a = params.get('a') ?? ''
  const b = params.get('b') ?? ''
  const { data, error, loading } = useFetch(() => api.compare(a, b), [a, b])
  const [filter, setFilter] = useState<'all' | 'changed' | 'regressions'>('changed')
  const [open, setOpen] = useState<string | null>(null)
  if (error) return <ErrorNote message={error} />
  if (loading || !data) return <Loading />
  const changed = new Set([...data.regressions, ...data.improvements])
  const items = data.items.filter((i) =>
    filter === 'all' ? true : filter === 'regressions' ? data.regressions.includes(i.item_id) : changed.has(i.item_id),
  )
  const sa = data.a.summary
  const sb = data.b.summary
  return (
    <div className="space-y-4">
      <div>
        <Link to={`/p/${project}/evals`} className="text-sm text-muted hover:text-ink">← Eval runs</Link>
        <h1 className="mt-1 text-lg font-semibold">
          <span className="font-mono">{data.a.name}</span> <span className="text-muted">→</span> <span className="font-mono">{data.b.name}</span>
        </h1>
        <p className="text-sm text-muted">Baseline on the left, candidate on the right. {data.improvements.length} items improved, {data.regressions.length} regressed.</p>
      </div>

      <div className="overflow-x-auto rounded-xl border border-line bg-panel">
        <table className="w-full whitespace-nowrap">
          <thead><tr><Th>Metric</Th><Th right>Baseline</Th><Th right>Candidate</Th><Th right>Change</Th></tr></thead>
          <tbody>
            {data.metrics.map((m) => {
              const x = sa.metrics?.[m]
              const y = sb.metrics?.[m]
              const d = x != null && y != null ? y - x : null
              return (
                <tr key={m}>
                  <Td mono>{m}</Td>
                  <Td right>{x?.toFixed(3) ?? '–'}</Td>
                  <Td right>{y?.toFixed(3) ?? '–'}</Td>
                  <Td right className={d == null || Math.abs(d) < 1e-9 ? 'text-muted' : d > 0 ? 'text-good' : 'text-bad'}>{d == null ? '–' : `${d > 0 ? '+' : ''}${d.toFixed(3)}`}</Td>
                </tr>
              )
            })}
            <tr><Td>p50 latency</Td><Td right>{ms(sa.latency_p50_ms)}</Td><Td right>{ms(sb.latency_p50_ms)}</Td><Td /></tr>
            <tr><Td>Run cost</Td><Td right>{usd(sa.cost_usd)}</Td><Td right>{usd(sb.cost_usd)}</Td><Td /></tr>
          </tbody>
        </table>
      </div>

      <Card
        title="Items"
        action={
          <div className="flex gap-1 rounded-lg border border-line p-0.5" role="group" aria-label="Filter items">
            {(['changed', 'regressions', 'all'] as const).map((f) => (
              <button key={f} onClick={() => setFilter(f)} className={`rounded-md px-2 py-0.5 text-[12px] ${filter === f ? 'bg-panel-2 text-ink' : 'text-muted'}`}>{f}</button>
            ))}
          </div>
        }
      >
        {items.length === 0 ? (
          <div className="py-6 text-center text-sm text-muted">No items in this view.</div>
        ) : (
          <table className="w-full whitespace-nowrap">
            <thead><tr><Th>Item</Th><Th>Input</Th>{data.metrics.map((m) => <Th key={m} right>{m}</Th>)}</tr></thead>
            <tbody>
              {items.map((i) => (
                <Fragment key={i.item_id}>
                  <tr key={i.item_id} onClick={() => setOpen(open === i.item_id ? null : i.item_id)} className={`cursor-pointer hover:bg-panel-2 ${data.regressions.includes(i.item_id) ? 'bg-bad/6' : ''}`}>
                    <Td mono>{i.item_id}</Td>
                    <Td className="max-w-[380px] truncate text-muted">{preview(i.input)}</Td>
                    {data.metrics.map((m) => (
                      <Td key={m} right>
                        <span className={scoreClass(i.scores_a?.[m])}>{i.scores_a?.[m]?.toFixed(2) ?? '–'}</span>
                        <span className="px-1 text-faint">→</span>
                        <span className={scoreClass(i.scores_b?.[m])}>{i.scores_b?.[m]?.toFixed(2) ?? '–'}</span>
                      </Td>
                    ))}
                  </tr>
                  {open === i.item_id && (
                    <tr key={i.item_id + '-x'}>
                      <td colSpan={data.metrics.length + 2} className="border-b border-line bg-bg/60 p-4">
                        <div className="grid gap-4 lg:grid-cols-3">
                          <JsonView label="Expected" value={i.expected} />
                          <JsonView label={`Baseline output`} value={i.output_a} />
                          <JsonView label={`Candidate output`} value={i.output_b} />
                        </div>
                        <div className="mt-2 flex gap-4 text-[12px]">
                          {i.trace_a && <Link className="text-accent" to={`/p/${project}/traces/${i.trace_a}`}>baseline trace</Link>}
                          {i.trace_b && <Link className="text-accent" to={`/p/${project}/traces/${i.trace_b}`}>candidate trace</Link>}
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  )
}
