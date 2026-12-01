import { useState } from 'react'

export function AgentTimeline({ title = 'Pipeline execution timeline', spans = [], trace }) {
  const [selectedId, setSelectedId] = useState(null)
  if (!spans.length) return null

  const totalSec = Math.max(0.1, ...spans.map(s => s.end))
  const totalTokens = trace
    ? (trace.prompt_tokens || 0) + (trace.completion_tokens || 0)
    : 0
  const selected = spans.find(s => s.id === selectedId) || null

  return (
    <section className="arc-timeline" aria-label={title}>
      <div className="arc-timeline-head">
        <strong>{title}</strong>
        <span>
          {spans.length} stages · {totalSec.toFixed(1)}s
          {totalTokens > 0 ? ` · ${totalTokens.toLocaleString()} tokens` : ''}
        </span>
      </div>

      <div className="arc-timeline-rows">
        {spans.map(span => {
          const leftPct = Math.max(0, (span.start / totalSec) * 100)
          const widthPct = Math.max(4, ((span.end - span.start) / totalSec) * 100)
          const isSelected = selectedId === span.id
          return (
            <div key={span.id} className="arc-timeline-row">
              <span className="arc-timeline-label">{span.agent}</span>
              <div className="arc-timeline-track">
                <button
                  type="button"
                  className={`arc-timeline-bar kind-${span.kind} status-${span.status} ${isSelected ? 'is-selected' : ''}`}
                  style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                  aria-pressed={isSelected}
                  aria-label={`${span.agent}: ${span.label}, ${(span.end - span.start).toFixed(1)}s`}
                  onClick={() => setSelectedId(isSelected ? null : span.id)}
                />
              </div>
              <span className="arc-timeline-dur">{(span.end - span.start).toFixed(1)}s</span>
            </div>
          )
        })}
      </div>

      {selected && (
        <div className="arc-timeline-detail">
          <strong>{selected.agent}</strong> · <span>{selected.label}</span> · <span>{(selected.end - selected.start).toFixed(2)}s</span>
        </div>
      )}
    </section>
  )
}
