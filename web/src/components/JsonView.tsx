import { useState } from 'react'

/** Readable JSON: long strings (prompts, documents) are shown as wrapped text. */
export function JsonView({ value, label }: { value: unknown; label?: string }) {
  const [raw, setRaw] = useState(false)
  if (value == null) return <div className="text-[12px] text-faint">{label ? `No ${label.toLowerCase()}` : 'Empty'}</div>
  const text = typeof value === 'string' && !raw ? value : JSON.stringify(value, null, 2)
  return (
    <div>
      {label && (
        <div className="mb-1.5 flex items-center justify-between">
          <span className="text-[11.5px] font-medium uppercase tracking-wide text-faint">{label}</span>
          {typeof value !== 'string' || raw ? null : (
            <button className="text-[11px] text-faint hover:text-ink" onClick={() => setRaw(true)}>raw</button>
          )}
        </div>
      )}
      <pre className="max-h-[420px] overflow-auto whitespace-pre-wrap break-words rounded-lg border border-line bg-bg p-3 font-mono text-[12px] leading-relaxed text-ink/90">
        {text}
      </pre>
    </div>
  )
}
