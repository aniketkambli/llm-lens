import { useState } from 'react'
import { Link } from 'react-router'
import { BarChart, LineChart } from '../components/Charts'
import { Card, ErrorNote, KindBadge, Loading, Stat, Td, Th } from '../components/ui'
import { api } from '../lib/api'
import { ms, num, pct, shortDate, usd } from '../lib/format'
import { useFetch } from '../lib/useFetch'

export default function Overview({ project }: { project: string }) {
  const [days, setDays] = useState(14)
  const { data, error, loading } = useFetch(() => api.stats(project, days), [project, days])
  if (error) return <ErrorNote message={error} />
  if (loading || !data) return <Loading />
  const t = data.totals
  const labels = data.daily.map((d) => shortDate(d.day))
  const errorRate = t.traces ? t.errors / t.traces : 0
  return (
    <div className="space-y-5">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Overview</h1>
          <p className="text-sm text-muted">Production traffic for <span className="font-mono text-ink">{project}</span>. Eval runs are excluded.</p>
        </div>
        <div className="flex gap-1 rounded-lg border border-line bg-panel p-0.5" role="group" aria-label="Time range">
          {[1, 7, 14, 30].map((d) => (
            <button key={d} onClick={() => setDays(d)} className={`rounded-md px-2.5 py-1 text-[12.5px] ${d === days ? 'bg-panel-2 text-ink' : 'text-muted hover:text-ink'}`}>
              {d === 1 ? '24h' : `${d}d`}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-6">
        <Stat label="Traces" value={num(t.traces)} />
        <Stat label="Error rate" value={pct(errorRate)} tone={errorRate > 0.05 ? 'bad' : undefined} hint={`${t.errors} failed`} />
        <Stat label="p50 latency" value={ms(t.p50_ms)} />
        <Stat label="p95 latency" value={ms(t.p95_ms)} />
        <Stat label="LLM cost" value={usd(t.cost_usd)} hint={t.traces ? `${usd(t.cost_usd / t.traces)} per trace` : undefined} />
        <Stat label="Tokens" value={num(t.tokens)} />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Latency per day">
          <LineChart
            label="p50 and p95 latency per day"
            labels={labels}
            fmt={ms}
            series={[
              { name: 'p50', values: data.daily.map((d) => d.p50_ms ?? 0), color: 'var(--color-accent)' },
              { name: 'p95', values: data.daily.map((d) => d.p95_ms ?? 0), color: 'var(--color-accent-2)' },
            ]}
          />
        </Card>
        <Card title="Traces per day">
          <BarChart label="Traces per day" data={data.daily.map((d, i) => ({ label: labels[i], value: d.traces }))} fmt={(v) => num(Math.round(v))} />
        </Card>
        <Card title="LLM cost per day">
          <BarChart label="Cost per day" data={data.daily.map((d, i) => ({ label: labels[i], value: d.cost_usd }))} fmt={usd} />
        </Card>
        <Card title="Models">
          <table className="w-full whitespace-nowrap">
            <thead>
              <tr><Th>Model</Th><Th right>Calls</Th><Th right>Input</Th><Th right>Output</Th><Th right>Cache hits</Th><Th right>Cost</Th></tr>
            </thead>
            <tbody>
              {data.by_model.map((m) => (
                <tr key={m.model}>
                  <Td mono>{m.model}</Td>
                  <Td right>{num(m.calls)}</Td>
                  <Td right>{num(m.input_tokens)}</Td>
                  <Td right>{num(m.output_tokens)}</Td>
                  <Td right>{pct(m.cache_read_tokens / Math.max(1, m.cache_read_tokens + m.input_tokens), 0)}</Td>
                  <Td right>{usd(m.cost_usd)}</Td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Operations">
          <table className="w-full whitespace-nowrap">
            <thead>
              <tr><Th>Trace</Th><Th right>Count</Th><Th right>p50</Th><Th right>p95</Th><Th right>Avg cost</Th><Th right>Errors</Th></tr>
            </thead>
            <tbody>
              {data.by_name.map((r) => (
                <tr key={r.name} className="hover:bg-panel-2">
                  <Td mono><Link className="hover:text-accent" to={`/p/${project}/traces?name=${encodeURIComponent(r.name)}`}>{r.name}</Link></Td>
                  <Td right>{num(r.traces)}</Td>
                  <Td right>{ms(r.p50_ms)}</Td>
                  <Td right>{ms(r.p95_ms)}</Td>
                  <Td right>{usd(r.avg_cost_usd)}</Td>
                  <Td right className={r.error_rate > 0.05 ? 'text-bad' : ''}>{pct(r.error_rate)}</Td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
        <Card title="Slowest steps (p50)">
          <table className="w-full whitespace-nowrap">
            <thead>
              <tr><Th>Span</Th><Th>Kind</Th><Th right>Calls</Th><Th right>p50</Th><Th right>p95</Th></tr>
            </thead>
            <tbody>
              {data.by_span.map((r) => (
                <tr key={r.name + r.kind}>
                  <Td mono>{r.name}</Td>
                  <Td><KindBadge kind={r.kind} /></Td>
                  <Td right>{num(r.calls)}</Td>
                  <Td right>{ms(r.p50_ms)}</Td>
                  <Td right>{ms(r.p95_ms)}</Td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </div>
    </div>
  )
}
