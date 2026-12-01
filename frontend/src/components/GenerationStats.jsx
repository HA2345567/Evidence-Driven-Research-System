import { Clock3, Cpu, FileCheck2, Sparkles } from 'lucide-react'

export function GenerationStats({ run }) {
  if (!run || run.status !== 'complete') return null
  const start = run.created_at ? new Date(run.created_at).getTime() : null
  const end = run.finished_at ? new Date(run.finished_at).getTime() : null
  const elapsedSec = start && end ? Math.max(0.1, (end - start) / 1000) : null
  const trace = run.trace || {}
  const totalTokens = (trace.prompt_tokens || 0) + (trace.completion_tokens || 0)
  const supported = run.verification?.counts?.supported

  return (
    <div className="arc-gen-stats" aria-label="Generation statistics">
      {elapsedSec != null && (
        <span><Clock3 size={12} /> {elapsedSec.toFixed(1)}s</span>
      )}
      {totalTokens > 0 && (
        <span><Cpu size={12} /> {totalTokens.toLocaleString()} tokens</span>
      )}
      {supported != null && (
        <span><FileCheck2 size={12} /> {supported} verified claims</span>
      )}
      {run.score != null && (
        <span><Sparkles size={12} /> {run.score}/10 critic</span>
      )}
    </div>
  )
}
