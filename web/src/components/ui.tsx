import type { ReactNode } from 'react'

export function Card({ title, action, children, className = '' }: { title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`rounded-xl border border-line bg-panel ${className}`}>
      {title && (
        <header className="flex items-center justify-between gap-3 border-b border-line px-4 py-2.5">
          <h2 className="text-[13px] font-medium text-muted">{title}</h2>
          {action}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  )
}

export function Stat({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: 'bad' | 'good' }) {
  return (
    <div className="rounded-xl border border-line bg-panel px-4 py-3">
      <div className="text-[12px] text-muted">{label}</div>
      <div className={`tabular mt-1 text-2xl font-semibold tracking-tight ${tone === 'bad' ? 'text-bad' : tone === 'good' ? 'text-good' : ''}`}>{value}</div>
      {hint && <div className="mt-0.5 text-[12px] text-faint">{hint}</div>}
    </div>
  )
}

export function StatusDot({ status }: { status: string }) {
  const ok = status === 'ok'
  return (
    <span className={`inline-flex items-center gap-1.5 text-[12px] ${ok ? 'text-muted' : 'text-bad'}`}>
      <span aria-hidden className={`size-1.5 rounded-full ${ok ? 'bg-good' : 'bg-bad'}`} />
      {ok ? 'ok' : 'error'}
    </span>
  )
}

const KIND_STYLE: Record<string, string> = {
  llm: 'bg-accent/15 text-accent',
  retrieval: 'bg-accent-2/15 text-accent-2',
  tool: 'bg-warn/15 text-warn',
  chain: 'bg-white/8 text-muted',
  eval: 'bg-good/15 text-good',
}

export function KindBadge({ kind }: { kind: string }) {
  return <span className={`rounded px-1.5 py-0.5 font-mono text-[10.5px] uppercase tracking-wide ${KIND_STYLE[kind] ?? 'bg-white/8 text-muted'}`}>{kind}</span>
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-xl border border-dashed border-line px-6 py-12 text-center text-sm text-muted">{children}</div>
}

export function ErrorNote({ message }: { message: string }) {
  return <div className="rounded-lg border border-bad/40 bg-bad/10 px-4 py-3 text-sm text-bad">Could not load: {message}</div>
}

export function Loading() {
  return <div className="animate-pulse py-10 text-center text-sm text-faint">Loading…</div>
}

export function Th({ children, right }: { children?: ReactNode; right?: boolean }) {
  return <th className={`border-b border-line px-3 py-2 text-[11.5px] font-medium text-faint ${right ? 'text-right' : 'text-left'}`}>{children}</th>
}

export function Td({ children, right, mono, className = '' }: { children?: ReactNode; right?: boolean; mono?: boolean; className?: string }) {
  return <td className={`border-b border-line/60 px-3 py-2 text-[13px] ${right ? 'tabular text-right' : ''} ${mono ? 'font-mono text-[12px]' : ''} ${className}`}>{children}</td>
}
