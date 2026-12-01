import { useId, useState } from 'react'
import { Check, ChevronDown, LoaderCircle } from 'lucide-react'
import { BrandMark } from './BrandMark'

export function ReasoningBlock({ plan, verification, status = 'done', seconds }) {
  const [open, setOpen] = useState(false)
  const panelId = useId()

  const subquestions = plan?.subquestions || []
  const queries = plan?.search_queries || []
  const claims = verification?.claims || []
  if (!subquestions.length && !claims.length && status !== 'thinking') return null

  const label = status === 'thinking'
    ? 'Planning & verifying'
    : seconds != null
      ? `Researched in ${Math.round(seconds)}s`
      : 'Research reasoning'

  return (
    <div className="arc-reasoning">
      <button
        type="button"
        className="arc-reasoning-head"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen(v => !v)}
      >
        <BrandMark size={15} />
        <span className={status === 'thinking' ? 'is-shimmer' : ''}>{label}</span>
        {status === 'thinking' ? <LoaderCircle size={13} className="spin" /> : <Check size={13} className="arc-reasoning-check" />}
        <ChevronDown size={13} className={`arc-chevron ${open ? 'is-open' : ''}`} />
      </button>

      {open && (
        <div id={panelId} className="arc-reasoning-body">
          {subquestions.length > 0 && (
            <div className="arc-reasoning-step">
              <strong>Subquestions ({subquestions.length})</strong>
              <ul>{subquestions.map((q, i) => <li key={i}>{q}</li>)}</ul>
            </div>
          )}
          {queries.length > 0 && (
            <div className="arc-reasoning-step">
              <strong>Search queries</strong>
              <p>{queries.join(' · ')}</p>
            </div>
          )}
          {verification?.summary && (
            <div className="arc-reasoning-step">
              <strong>Verification</strong>
              <p>{verification.summary}</p>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
