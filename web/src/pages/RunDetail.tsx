import { Fragment, useState } from 'react'
import { Link, useParams } from 'react-router'
import { JsonView } from '../components/JsonView'
import { Card, ErrorNote, Loading, Stat, Td, Th } from '../components/ui'
import { api } from '../lib/api'
import { ms, preview, usd } from '../lib/format'
import { useFetch } from '../lib/useFetch'

export function scoreClass(v: number | null | undefined) {
  if (v == null) return 'text-faint'
  return v >= 0.999 ? 'text-good' : v <= 0.001 ? 'text-bad' : 'text-warn'
}

export default function RunDetail() {
  const { id = '', project = '' } = useParams()
  const { data, error, loading } = useFetch(() => api.run(id), [id])
  const [open, setOpen] = useState<string | null>(null)
  const [failingOnly, setFailingOnly] = useState(false)
  if (error) return <ErrorNote message={error} />
  if (loading || !data) return <Loading />
  const metrics = Object.keys(data.summary.metrics ?? {})
  const results = failingOnly ? data.results.filter((r) => r.error || Object.values(r.scores).some((v) => v != null && v < 1)) : data.results
  return (
    <div className="space-y-4">
      <div>
        <Link to={`/p/${project}/evals`} className="text-sm text-muted hover:text-ink">← Eval runs</Link>
        <h1 className="mt-1 font-mono text-lg font-semibold">{data.name}</h1>
        <p className="text-sm text-muted">Dataset <span className="font-mono">{data.dataset}</span> · config <span className="font-mono text-[12px]">{JSON.stringify(data.config)}</span></p>
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 lg:grid-cols-6">
        {metrics.map((m) => <Stat key={m} label={m} value={data.summary.metrics![m].toFixed(3)} hint={`${data.results.length} items`} />)}
        <Stat label="p50 latency" value={ms(data.summary.latency_p50_ms)} />
        <Stat label="Run cost" value={usd(data.summary.cost_usd)} />
      </div>
      <Card title="Items" action={<label className="flex items-center gap-1.5 text-[12.5px] text-muted"><input type="checkbox" checked={failingOnly} onChange={(e) => setFailingOnly(e.target.checked)} /> not perfect only</label>}>
        <table className="w-full whitespace-nowrap">
          <thead>
            <tr><Th>Item</Th><Th>Input</Th>{metrics.map((m) => <Th key={m} right>{m}</Th>)}<Th right>Latency</Th><Th /></tr>
          </thead>
          <tbody>
            {results.map((r) => (
              <Fragment key={r.item_id}>
                <tr key={r.item_id} className="cursor-pointer hover:bg-panel-2" onClick={() => setOpen(open === r.item_id ? null : r.item_id)}>
                  <Td mono>{r.item_id}</Td>
                  <Td className="max-w-[420px] truncate text-muted">{r.error ? <span className="text-bad">{r.error}</span> : preview(r.input)}</Td>
                  {metrics.map((m) => <Td key={m} right className={scoreClass(r.scores[m])}>{r.scores[m] == null ? '–' : r.scores[m]!.toFixed(2)}</Td>)}
                  <Td right>{ms(r.latency_ms)}</Td>
                  <Td right>{r.trace_id && <Link onClick={(e) => e.stopPropagation()} className="text-[12px] text-accent" to={`/p/${project}/traces/${r.trace_id}`}>trace</Link>}</Td>
                </tr>
                {open === r.item_id && (
                  <tr key={r.item_id + '-x'}>
                    <td colSpan={metrics.length + 4} className="border-b border-line bg-bg/60 p-4">
                      <div className="grid gap-4 lg:grid-cols-3">
                        <JsonView label="Input" value={r.input} />
                        <JsonView label="Expected" value={r.expected} />
                        <JsonView label="Output" value={r.output} />
                      </div>
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  )
}
