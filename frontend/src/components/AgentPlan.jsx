import { Check, Layers3, LoaderCircle } from 'lucide-react'

export function AgentPlan({ goal, steps = [], status = 'running', model }) {
  if (!steps.length) return null
  const doneCount = steps.filter(s => s.state === 'done').length
  const pct = Math.round((doneCount / steps.length) * 100)

  return (
    <section className="arc-plan" aria-label={`Research plan: ${goal || 'Subquestions'}`}>
      <div className="arc-plan-head">
        <div className="arc-plan-title">
          <Layers3 size={15} />
          <span>Plan · {steps.length} subquestion{steps.length === 1 ? '' : 's'}</span>
          {model?.name && <small>{model.name}</small>}
        </div>
        <span className="arc-plan-count">{doneCount} of {steps.length}</span>
      </div>

      {status !== 'draft' && (
        <div
          className="arc-plan-bar"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={steps.length}
          aria-valuenow={doneCount}
          aria-valuetext={`${doneCount} of ${steps.length} steps finished`}
        >
          <div className="arc-plan-bar-fill" style={{ width: `${pct}%` }} />
        </div>
      )}

      <ol className="arc-plan-list">
        {steps.map(step => (
          <li key={step.id} className={`arc-plan-step state-${step.state || 'pending'}`}>
            <span className="arc-plan-ring" aria-hidden="true">
              {step.state === 'done' ? <Check size={11} /> :
               step.state === 'active' ? <LoaderCircle size={12} className="spin" /> : null}
            </span>
            <span className="arc-plan-step-title">{step.title}</span>
          </li>
        ))}
      </ol>
    </section>
  )
}
