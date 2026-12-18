import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { Empty, ErrorNote, Loading, Td, Th } from '../components/ui'
import { api } from '../lib/api'
import { dateTime, ms, usd } from '../lib/format'
import { useFetch } from '../lib/useFetch'

export default function Evals({ project }: { project: string }) {
  const { data, error, loading } = useFetch(() => api.runs(project), [project])
  const [picked, setPicked] = useState<string[]>([])
  const navigate = useNavigate()
  if (error) return <ErrorNote message={error} />
  if (loading || !data) return <Loading />
  const metrics = [...new Set(data.flatMap((r) => Object.keys(r.summary.metrics ?? {})))].sort()
  const best: Record<string, number> = {}
  for (const m of metrics) best[m] = Math.max(...data.map((r) => r.summary.metrics?.[m] ?? -Infinity))
  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p.slice(-1), id]))
  return (
    <div className="space-y-4">
      <div className="flex items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Eval runs</h1>
          <p className="text-sm text-muted">Each run scores one configuration against a fixed dataset. Pick two to compare item by item.</p>
        </div>
        <button
          disabled={picked.length !== 2}
          onClick={() => {
            const [a, b] = [...picked].sort((x, y) => data.findIndex((r) => r.id === y) - data.findIndex((r) => r.id === x))
            navigate(`/p/${project}/evals/compare?a=${a}&b=${b}`)
          }}
          className="rounded-md bg-accent px-3 py-1.5 text-[13px] font-medium text-white disabled:cursor-not-allowed disabled:opacity-40"
        >
          Compare {picked.length}/2
        </button>
      </div>
      {!data.length ? (
        <Empty>No eval runs yet. Run <code className="font-mono">llmlens.evaluate(...)</code> to add one.</Empty>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-line bg-panel">
          <table className="w-full whitespace-nowrap">
            <thead>
              <tr>
                <Th />
                <Th>Run</Th>
                <Th>Dataset</Th>
                <Th right>Items</Th>
                {metrics.map((m) => <Th key={m} right>{m}</Th>)}
                <Th right>p50</Th>
                <Th right>Cost</Th>
                <Th>Created</Th>
              </tr>
            </thead>
            <tbody>
              {data.map((r) => (
                <tr key={r.id} className={picked.includes(r.id) ? 'bg-accent/8' : 'hover:bg-panel-2'}>
                  <Td><input type="checkbox" aria-label={`Select ${r.name}`} checked={picked.includes(r.id)} onChange={() => toggle(r.id)} /></Td>
                  <Td mono><Link className="hover:text-accent" to={`/p/${project}/evals/${r.id}`}>{r.name}</Link></Td>
                  <Td className="text-muted">{r.dataset}</Td>
                  <Td right>{r.summary.items}</Td>
                  {metrics.map((m) => {
                    const v = r.summary.metrics?.[m]
                    return (
                      <Td key={m} right className={v !== undefined && v === best[m] && data.length > 1 ? 'font-semibold text-good' : ''}>
                        {v === undefined ? '–' : v.toFixed(3)}
                      </Td>
                    )
                  })}
                  <Td right>{ms(r.summary.latency_p50_ms)}</Td>
                  <Td right>{usd(r.summary.cost_usd)}</Td>
                  <Td className="whitespace-nowrap text-muted">{dateTime(r.created_at)}</Td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
