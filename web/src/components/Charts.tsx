import { useState } from 'react'

/**
 * Small SVG charts for the overview. One y-axis per chart, thin marks, recessive grid,
 * and a hover tooltip on every mark. Colours: series 1 = accent blue, series 2 = orange.
 */

type Point = { label: string; value: number }

const W = 560
const H = 180
const PAD = { l: 44, r: 12, t: 12, b: 24 }

function niceMax(v: number) {
  if (v <= 0) return 1
  const p = Math.pow(10, Math.floor(Math.log10(v)))
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p
  return 10 * p
}

function Grid({ max, fmt }: { max: number; fmt: (v: number) => string }) {
  const ticks = [0, max / 2, max]
  const y = (v: number) => PAD.t + (H - PAD.t - PAD.b) * (1 - v / max)
  return (
    <g>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} stroke="var(--color-line)" strokeWidth={1} />
          <text x={PAD.l - 6} y={y(t) + 3.5} textAnchor="end" fontSize={10.5} fill="var(--color-faint)">
            {fmt(t)}
          </text>
        </g>
      ))}
    </g>
  )
}

function Tip({ x, y, lines }: { x: number; y: number; lines: string[] }) {
  const w = Math.max(...lines.map((l) => l.length)) * 6.4 + 16
  const left = Math.min(Math.max(x - w / 2, 2), W - w - 2)
  return (
    <g pointerEvents="none">
      <rect x={left} y={Math.max(2, y - 18 - lines.length * 14)} width={w} height={lines.length * 14 + 10} rx={6} fill="#24282e" stroke="var(--color-line)" />
      {lines.map((l, i) => (
        <text key={i} x={left + 8} y={Math.max(2, y - 18 - lines.length * 14) + 17 + i * 14} fontSize={11} fill={i ? 'var(--color-muted)' : 'var(--color-ink)'}>
          {l}
        </text>
      ))}
    </g>
  )
}

export function BarChart({ data, fmt, label }: { data: Point[]; fmt: (v: number) => string; label: string }) {
  const [hover, setHover] = useState<number | null>(null)
  if (!data.length) return <NoData />
  const max = niceMax(Math.max(...data.map((d) => d.value)))
  const plotW = W - PAD.l - PAD.r
  const slot = plotW / data.length
  const bw = Math.max(3, Math.min(28, slot - 2))
  const y = (v: number) => PAD.t + (H - PAD.t - PAD.b) * (1 - v / max)
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={label} onMouseLeave={() => setHover(null)}>
      <Grid max={max} fmt={fmt} />
      {data.map((d, i) => {
        const x = PAD.l + slot * i + (slot - bw) / 2
        const top = y(d.value)
        const h = H - PAD.b - top
        return (
          <g key={d.label} onMouseEnter={() => setHover(i)}>
            <rect x={PAD.l + slot * i} y={PAD.t} width={slot} height={H - PAD.t - PAD.b} fill="transparent" />
            {h > 0 && (
              <path
                d={`M${x},${H - PAD.b} V${top + Math.min(4, h)} q0,-${Math.min(4, h)} ${Math.min(4, h)},-${Math.min(4, h)} H${x + bw - Math.min(4, h)} q${Math.min(4, h)},0 ${Math.min(4, h)},${Math.min(4, h)} V${H - PAD.b} Z`}
                fill="var(--color-accent)"
                opacity={hover === null || hover === i ? 1 : 0.45}
              />
            )}
          </g>
        )
      })}
      {data.length > 0 && <XLabels labels={data.map((d) => d.label)} slot={slot} />}
      {hover !== null && <Tip x={PAD.l + slot * hover + slot / 2} y={y(data[hover].value)} lines={[fmt(data[hover].value), data[hover].label]} />}
    </svg>
  )
}

function XLabels({ labels, slot }: { labels: string[]; slot: number }) {
  const every = Math.ceil(labels.length / 7)
  return (
    <g>
      {labels.map((l, i) =>
        i % every === 0 || i === labels.length - 1 ? (
          <text key={i} x={PAD.l + slot * i + slot / 2} y={H - 6} textAnchor="middle" fontSize={10.5} fill="var(--color-faint)">
            {l}
          </text>
        ) : null,
      )}
    </g>
  )
}

export function LineChart({
  labels,
  series,
  fmt,
  label,
}: {
  labels: string[]
  series: { name: string; values: number[]; color: string }[]
  fmt: (v: number) => string
  label: string
}) {
  const [hover, setHover] = useState<number | null>(null)
  if (!labels.length) return <NoData />
  const max = niceMax(Math.max(...series.flatMap((s) => s.values)))
  const plotW = W - PAD.l - PAD.r
  const slot = plotW / labels.length
  const x = (i: number) => PAD.l + slot * i + slot / 2
  const y = (v: number) => PAD.t + (H - PAD.t - PAD.b) * (1 - v / max)
  return (
    <div>
      <div className="mb-2 flex gap-4 text-[12px] text-muted">
        {series.map((s) => (
          <span key={s.name} className="inline-flex items-center gap-1.5">
            <span className="h-0.5 w-3 rounded" style={{ background: s.color }} />
            {s.name}
          </span>
        ))}
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={label} onMouseLeave={() => setHover(null)}>
        <Grid max={max} fmt={fmt} />
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={PAD.t} y2={H - PAD.b} stroke="var(--color-faint)" strokeDasharray="3 3" />}
        {series.map((s) => (
          <g key={s.name}>
            <path d={s.values.map((v, i) => `${i ? 'L' : 'M'}${x(i)},${y(v)}`).join(' ')} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" />
            {s.values.map((v, i) => (
              <circle key={i} cx={x(i)} cy={y(v)} r={hover === i ? 4 : labels.length < 20 ? 2.5 : 0} fill={s.color} stroke="var(--color-panel)" strokeWidth={2} />
            ))}
          </g>
        ))}
        {labels.map((_, i) => (
          <rect key={i} x={PAD.l + slot * i} y={PAD.t} width={slot} height={H - PAD.t - PAD.b} fill="transparent" onMouseEnter={() => setHover(i)} />
        ))}
        <XLabels labels={labels} slot={slot} />
        {hover !== null && (
          <Tip x={x(hover)} y={y(Math.max(...series.map((s) => s.values[hover])))} lines={[labels[hover], ...series.map((s) => `${s.name}: ${fmt(s.values[hover])}`)]} />
        )}
      </svg>
    </div>
  )
}

function NoData() {
  return <div className="py-12 text-center text-sm text-faint">No data in this period</div>
}
