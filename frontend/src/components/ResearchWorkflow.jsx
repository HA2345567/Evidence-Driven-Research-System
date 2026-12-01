import { Check, ChevronDown, Circle, LoaderCircle, TriangleAlert } from 'lucide-react'
import { AgentPlan } from './AgentPlan'
import { ToolCallGroup } from './ToolCallGroup'

export function ResearchWorkflow({ run, steps, plan, calls, running }) {
  const done = steps.filter(step => step.status === 'done').length
  const active = steps.find(step => step.status === 'active')
  return (
    <details className="research-workflow" open={running || undefined}>
      <summary>
        {running ? <LoaderCircle size={16} className="spin" /> : run.status === 'failed' ? <TriangleAlert size={16} /> : <Check size={16} />}
        <span>{running ? active?.label || 'Research queued' : run.status === 'failed' ? 'Research interrupted' : 'Research complete'}</span>
        <small>{done}/{steps.length} stages</small><ChevronDown size={14} />
      </summary>
      <div className="research-workflow-body">
        <ol className="workflow-rail" aria-label="Research stages">
          {steps.map(step => (
            <li key={step.id} data-status={step.status}>
              <span className="workflow-node" aria-hidden="true">
                {step.status === 'done' ? <Check size={13} /> : step.status === 'active' ? <LoaderCircle size={14} className="spin" /> : step.status === 'failed' ? <TriangleAlert size={14} /> : <Circle size={10} />}
              </span>
              <span>{step.label}</span>
              <small>{step.durationMs != null ? `${(step.durationMs / 1000).toFixed(1)}s` : step.status === 'pending' ? 'Waiting' : step.status === 'active' ? 'Running' : step.status === 'failed' ? 'Failed' : 'Done'}</small>
            </li>
          ))}
        </ol>
        <AgentPlan goal={run.topic} steps={plan} status={run.status === 'complete' ? 'done' : 'running'} />
        <ToolCallGroup calls={calls} active={running} />
      </div>
    </details>
  )
}
