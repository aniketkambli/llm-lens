import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { Empty, ErrorNote, Loading, StatusDot, Td, Th } from '../components/ui'
import { api } from '../lib/api'
import { ago, ms, num, preview, usd } from '../lib/format'
import { useFetch } from '../lib/useFetch'

const PAGE = 50

export default function Traces({ project }: { project: string }) {
  const [params, setParams] = useSearchParams()
  const name = params.get('name') ?? ''
  const status = params.get('status') ?? ''
  const q = params.get('q') ?? ''
  const evals = params.get('evals') === '1'
  const offset = Number(params.get('offset') ?? 0)
  const [search, setSearch] = useState(q)
  const { data, error, loading } = useFetch(
    () => api.traces({ project, name, status, q, offset, include_evals: evals }),
    [project, name, status, q, offset, evals],
  )
  const set = (k: string, v: string) => {
    const next = new URLSearchParams(params)
    if (v) next.set(k, v)
    else next.delete(k)
    if (k !== 'offset') next.delete('offset')
    setParams(next)
  }
  const control = 'rounded-md border border-line bg-panel px-2.5 py-1.5 text-[13px] text-ink'
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Traces</h1>
        <p className="text-sm text-muted">Every request, with each retrieval step and model call inside it.</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Operation" className={control} value={name} onChange={(e) => set('name', e.target.value)}>
          <option value="">All operations</option>
          {data?.names.map((n) => <option key={n}>{n}</option>)}
        </select>
        <select aria-label="Status" className={control} value={status} onChange={(e) => set('status', e.target.value)}>
          <option value="">Any status</option>
          <option value="ok">ok</option>
          <option value="error">error</option>
        </select>
        <form onSubmit={(e) => (e.preventDefault(), set('q', search))} className="flex-1">
          <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search inputs and outputs…" className={`${control} w-full max-w-md`} />
        </form>
        <label className="flex items-center gap-1.5 text-[13px] text-muted">
          <input type="checkbox" checked={evals} onChange={(e) => set('evals', e.target.checked ? '1' : '')} /> include eval runs
        </label>
      </div>
      {error && <ErrorNote message={error} />}
      {loading && !data ? (
        <Loading />
      ) : !data?.items.length ? (
        <Empty>No traces match these filters.</Empty>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-line bg-panel">
          <table className="w-full whitespace-nowrap">
            <thead>
              <tr><Th>Time</Th><Th>Operation</Th><Th>Input</Th><Th>Status</Th><Th right>Spans</Th><Th right>Tokens</Th><Th right>Cost</Th><Th right>Latency</Th></tr>
            </thead>
            <tbody>
              {data.items.map((t) => (
                <tr key={t.id} className="hover:bg-panel-2">
                  <Td className="whitespace-nowrap text-muted">{ago(t.start_time)}</Td>
                  <Td mono><Link to={`/p/${project}/traces/${t.id}`} className="hover:text-accent">{t.name}</Link></Td>
                  <Td className="max-w-[380px] truncate text-muted"><Link to={`/p/${project}/traces/${t.id}`}>{preview(t.input)}</Link></Td>
                  <Td><StatusDot status={t.status} /></Td>
                  <Td right>{t.span_count}</Td>
                  <Td right>{num(t.input_tokens + t.output_tokens)}</Td>
                  <Td right>{usd(t.cost_usd)}</Td>
                  <Td right>{ms(t.duration_ms)}</Td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="flex items-center justify-between px-4 py-2.5 text-[12.5px] text-muted">
            <span>{offset + 1}–{Math.min(offset + PAGE, data.total)} of {data.total}</span>
            <span className="flex gap-2">
              <button disabled={offset === 0} onClick={() => set('offset', String(Math.max(0, offset - PAGE)))} className="disabled:opacity-40 hover:text-ink">Previous</button>
              <button disabled={offset + PAGE >= data.total} onClick={() => set('offset', String(offset + PAGE))} className="disabled:opacity-40 hover:text-ink">Next</button>
            </span>
          </div>
        </div>
      )}
    </div>
  )
}
