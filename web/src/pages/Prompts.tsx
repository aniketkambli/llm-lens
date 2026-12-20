import { useState } from 'react'
import { Link } from 'react-router'
import { Empty, ErrorNote, Loading, Td, Th } from '../components/ui'
import { api, type PromptFamily, type PromptVersion } from '../lib/api'
import { ms, num, pct, shortDate, usd } from '../lib/format'
import { useFetch } from '../lib/useFetch'

export default function Prompts({ project }: { project: string }) {
  const { data, error, loading } = useFetch(() => api.prompts(project), [project])
  if (error) return <ErrorNote message={error} />
  if (loading || !data) return <Loading />
  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-semibold tracking-tight">Prompts</h1>
        <p className="max-w-[80ch] text-sm text-muted">
          Versions are found automatically: every model call's system prompt is fingerprinted, and when the prompt a step sends changes, a new
          version starts. No code changes needed. Each version shows its traffic, speed and cost, and the eval runs that tested it, so a prompt
          edit can be judged on numbers.
        </p>
      </div>
      {!data.length ? <Empty>No model calls with a system prompt in this project yet.</Empty> : data.map((f) => <Family key={f.prompt} project={project} family={f} />)}
    </div>
  )
}

function Family({ project, family }: { project: string; family: PromptFamily }) {
  const vs = family.versions
  const [pair, setPair] = useState<[number, number]>([Math.max(0, vs.length - 2), vs.length - 1])
  return (
    <section className="rounded-xl border border-line bg-panel" aria-labelledby={`p-${family.prompt}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line px-4 py-3">
        <h2 id={`p-${family.prompt}`} className="font-mono text-[14px] font-semibold">{family.prompt}</h2>
        <span className="text-[12.5px] text-muted">{vs.length === 1 ? '1 version' : `${vs.length} versions`}</span>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full whitespace-nowrap">
          <thead>
            <tr>
              <Th>Version</Th>
              <Th>Fingerprint</Th>
              <Th right>Calls</Th>
              <Th>In use</Th>
              <Th right>p50</Th>
              <Th right>Avg cost</Th>
              <Th right>Tokens in / out</Th>
              <Th right>Errors</Th>
              <Th>Model</Th>
            </tr>
          </thead>
          <tbody>
            {vs.map((v) => (
              <tr key={v.hash}>
                <Td mono>v{v.version}</Td>
                <Td mono className="text-muted">{v.hash.slice(0, 8)}</Td>
                <Td right>{num(v.calls)}</Td>
                <Td className="text-muted">{shortDate(v.first_seen)}{shortDate(v.first_seen) !== shortDate(v.last_seen) ? ` – ${shortDate(v.last_seen)}` : ''}</Td>
                <Td right>{ms(v.p50_ms)}</Td>
                <Td right>{usd(v.avg_cost_usd)}</Td>
                <Td right>{num(Math.round(v.avg_input_tokens))} / {num(Math.round(v.avg_output_tokens))}</Td>
                <Td right className={v.error_rate > 0 ? 'text-bad' : 'text-muted'}>{pct(v.error_rate)}</Td>
                <Td className="text-muted">{v.models?.join(', ')}</Td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {vs.length > 1 && (
        <div className="space-y-4 border-t border-line px-4 py-4">
          <div className="flex flex-wrap items-center gap-2 text-[13px]">
            <span className="text-muted">Compare</span>
            <VersionPick versions={vs} value={pair[0]} onChange={(i) => setPair([i, pair[1]])} label="Older version" />
            <span className="text-muted">with</span>
            <VersionPick versions={vs} value={pair[1]} onChange={(i) => setPair([pair[0], i])} label="Newer version" />
          </div>
          {pair[0] !== pair[1] && <VersionCompare project={project} a={vs[pair[0]]} b={vs[pair[1]]} />}
        </div>
      )}
    </section>
  )
}

function VersionPick({ versions, value, onChange, label }: { versions: PromptVersion[]; value: number; onChange: (i: number) => void; label: string }) {
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(Number(e.target.value))} className="rounded-md border border-line bg-panel-2 px-2 py-1 font-mono text-[12.5px]">
      {versions.map((v, i) => <option key={v.hash} value={i}>v{v.version}</option>)}
    </select>
  )
}

/** Eval runs of the same name and dataset on both versions, latest of each, metric by metric. */
function evalPairs(a: PromptVersion, b: PromptVersion) {
  const latest = (v: PromptVersion) => {
    const m = new Map<string, PromptVersion['evals'][number]>()
    for (const r of v.evals) m.set(`${r.name}|${r.dataset}`, r)
    return m
  }
  const la = latest(a)
  const lb = latest(b)
  return [...la.keys()].filter((k) => lb.has(k)).map((k) => ({ a: la.get(k)!, b: lb.get(k)! }))
}

function VersionCompare({ project, a, b }: { project: string; a: PromptVersion; b: PromptVersion }) {
  const pairs = evalPairs(a, b)
  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
      <div className="min-w-0 space-y-3">
        <h3 className="text-[13px] font-semibold">Eval scores on the same dataset</h3>
        {!pairs.length && <p className="text-[13px] text-muted">No eval run tested both versions on the same dataset.</p>}
        {pairs.map(({ a: ra, b: rb }) => {
          const metrics = [...new Set([...Object.keys(ra.scores), ...Object.keys(rb.scores)])].sort()
          return (
            <div key={ra.id} className="overflow-x-auto rounded-lg border border-line">
              <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-line px-3 py-2 text-[12.5px]">
                <span className="font-mono">{ra.name}</span>
                <span className="text-muted">
                  {ra.dataset}, {ra.items} items ·{' '}
                  <Link to={`/p/${project}/evals/compare?a=${ra.id}&b=${rb.id}`} className="text-accent hover:underline">item by item</Link>
                </span>
              </div>
              <table className="w-full text-[12.5px] sm:text-[13px]">
                <thead>
                  <tr className="text-left text-[12px] text-faint">
                    <th className="px-2 py-1.5 sm:px-3 font-normal">Metric</th>
                    <th className="px-2 py-1.5 sm:px-3 text-right font-normal">v{a.version}</th>
                    <th className="px-2 py-1.5 sm:px-3 text-right font-normal">v{b.version}</th>
                    <th className="px-2 py-1.5 sm:px-3 text-right font-normal">Change, pts</th>
                  </tr>
                </thead>
                <tbody className="tabular">
                  {metrics.map((m) => {
                    const x = ra.scores[m]
                    const y = rb.scores[m]
                    const d = x != null && y != null ? y - x : null
                    return (
                      <tr key={m} className="border-t border-line/60">
                        <td className="px-2 py-1.5 font-mono text-[11.5px] sm:px-3 sm:text-[12.5px]">{m}</td>
                        <td className="px-2 py-1.5 sm:px-3 text-right text-muted">{pct(x)}</td>
                        <td className="px-2 py-1.5 sm:px-3 text-right">{pct(y)}</td>
                        <td className={`whitespace-nowrap px-2 py-1.5 sm:px-3 text-right font-medium ${d == null || Math.abs(d) < 0.005 ? 'text-muted' : d > 0 ? 'text-good' : 'text-bad'}`}>
                          {d == null ? '–' : Math.abs(d) < 0.005 ? 'same' : `${d > 0 ? '+' : ''}${(d * 100).toFixed(1)}`}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )
        })}
        <p className="text-[12.5px] text-muted">
          Traffic: p50 {ms(a.p50_ms)} → {ms(b.p50_ms)}, cost per call {usd(a.avg_cost_usd)} → {usd(b.avg_cost_usd)}, output {num(Math.round(a.avg_output_tokens))} →{' '}
          {num(Math.round(b.avg_output_tokens))} tokens.
        </p>
      </div>
      <PromptDiff a={a} b={b} />
    </div>
  )
}

type Line = { type: 'same' | 'add' | 'del'; text: string }

/** Line diff by longest common subsequence: small prompts, so the simple O(n·m) table is fine. */
export function diffLines(x: string, y: string): Line[] {
  const a = x.split('\n')
  const b = y.split('\n')
  const n = a.length
  const m = b.length
  const L: number[][] = Array.from({ length: n + 1 }, () => new Array<number>(m + 1).fill(0))
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = a[i] === b[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1])
  const out: Line[] = []
  let i = 0
  let j = 0
  while (i < n && j < m) {
    if (a[i] === b[j]) {
      out.push({ type: 'same', text: a[i] })
      i++
      j++
    } else if (L[i + 1][j] >= L[i][j + 1]) out.push({ type: 'del', text: a[i++] })
    else out.push({ type: 'add', text: b[j++] })
  }
  while (i < n) out.push({ type: 'del', text: a[i++] })
  while (j < m) out.push({ type: 'add', text: b[j++] })
  return out
}

function PromptDiff({ a, b }: { a: PromptVersion; b: PromptVersion }) {
  const { data: ta } = useFetch(() => api.promptText(a.hash), [a.hash])
  const { data: tb } = useFetch(() => api.promptText(b.hash), [b.hash])
  if (!ta || !tb) return <Loading />
  const lines = diffLines(ta.text, tb.text)
  const changed = lines.filter((l) => l.type !== 'same').length
  return (
    <div className="min-w-0">
      <h3 className="mb-2 text-[13px] font-semibold">
        What changed in the system prompt <span className="font-normal text-muted">({changed} line{changed === 1 ? '' : 's'})</span>
      </h3>
      <pre className="max-h-[28rem] overflow-auto rounded-lg border border-line bg-bg p-3 font-mono text-[12px] leading-relaxed whitespace-pre-wrap">
        {lines.map((l, i) => (
          <div
            key={i}
            className={l.type === 'add' ? 'bg-good/12 text-ink' : l.type === 'del' ? 'bg-bad/12 text-muted line-through decoration-bad/50' : 'text-faint'}
          >
            <span aria-hidden="true" className="mr-2 select-none">{l.type === 'add' ? '+' : l.type === 'del' ? '−' : ' '}</span>
            <span className="sr-only">{l.type === 'add' ? 'Added: ' : l.type === 'del' ? 'Removed: ' : ''}</span>
            {l.text || ' '}
          </div>
        ))}
      </pre>
    </div>
  )
}
