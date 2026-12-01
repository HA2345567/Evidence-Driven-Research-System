import { useEffect, useId, useRef, useState } from 'react'
import {
  AlertCircle, Check, ChevronDown, Clock3, Pause, Play,
  RotateCcw, Sparkles, Square, ArrowUpRight, X,
} from 'lucide-react'

function formatElapsed(ms) {
  const totalSeconds = Math.max(0, Math.floor(ms / 1000))
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  return minutes > 0 ? `${minutes}m ${String(seconds).padStart(2, '0')}s` : `${seconds}s`
}

function formatDuration(ms) {
  if (ms == null || ms < 0) return ''
  if (ms < 1000) return `${Math.round(ms)}ms`
  return `${(ms / 1000).toFixed(1)}s`
}

export function AgentStatus({
  status = 'idle',
  activity,
  steps = [],
  startedAt,
  endedAt,
  agent = { name: 'Fieldnote' },
  onPause,
  onResume,
  onStop,
  onApprove,
  onDeny,
  onRetry,
  onOpenRun,
  settleAfter = 4000,
  align = 'center',
  expanded: controlledExpanded,
  defaultExpanded = false,
  onExpandedChange,
  maxSteps = 7,
  notice,
  className = '',
}) {
  const [internalExpanded, setInternalExpanded] = useState(defaultExpanded)
  const expanded = controlledExpanded !== undefined ? controlledExpanded : internalExpanded
  const [settled, setSettled] = useState(false)
  const [nowTick, setNowTick] = useState(() => Date.now())
  const [openedConfirm, setOpenedConfirm] = useState(false)
  const rootRef = useRef(null)
  const pillRef = useRef(null)
  const panelId = useId()

  const setExpanded = next => {
    if (controlledExpanded === undefined) setInternalExpanded(next)
    onExpandedChange?.(next)
  }

  useEffect(() => {
    setSettled(false)
    if ((status === 'done' || status === 'stopped') && settleAfter != null) {
      const timer = setTimeout(() => setSettled(true), settleAfter)
      return () => clearTimeout(timer)
    }
  }, [status, settleAfter])

  useEffect(() => {
    if (status !== 'working') return
    const timer = setInterval(() => setNowTick(Date.now()), 250)
    return () => clearInterval(timer)
  }, [status])

  useEffect(() => {
    if (!expanded) return
    const onKeyDown = event => {
      if (event.key === 'Escape') {
        event.stopPropagation()
        setExpanded(false)
        pillRef.current?.focus()
      }
    }
    const onPointerDown = event => {
      if (rootRef.current && !rootRef.current.contains(event.target)) {
        setExpanded(false)
      }
    }
    document.addEventListener('keydown', onKeyDown)
    document.addEventListener('pointerdown', onPointerDown)
    return () => {
      document.removeEventListener('keydown', onKeyDown)
      document.removeEventListener('pointerdown', onPointerDown)
    }
  }, [expanded])

  const displayStatus = settled ? 'idle' : status
  const startMs = startedAt ? new Date(startedAt).getTime() : null
  const endMs = endedAt ? new Date(endedAt).getTime() : null
  const elapsedMs = startMs ? Math.max(0, (status === 'working' ? nowTick : (endMs || nowTick)) - startMs) : 0

  const completedCount = steps.filter(step => step.status === 'done' || step.status === 'skipped').length
  const totalCount = steps.length
  const progressPct = totalCount > 0 ? Math.round((completedCount / totalCount) * 100) : 0

  const ActivityIcon = activity?.icon || Sparkles
  const visibleSteps = steps.slice(-maxSteps)

  let labelText = 'Ready'
  if (displayStatus === 'working') {
    labelText = activity?.label || 'Working…'
  } else if (displayStatus === 'needs-input') {
    labelText = activity?.label || 'Needs your approval'
  } else if (displayStatus === 'paused') {
    labelText = activity?.label || 'Paused'
  } else if (displayStatus === 'done') {
    const doneTime = startMs ? `Done in ${formatElapsed(elapsedMs)}` : 'Done'
    labelText = activity?.label ? `${doneTime} · ${activity.label}` : doneTime
  } else if (displayStatus === 'failed') {
    labelText = activity?.label || 'Run failed'
  } else if (displayStatus === 'stopped') {
    labelText = startMs ? `Stopped after ${formatElapsed(elapsedMs)}` : 'Stopped'
  }

  const showTimer = Boolean(startMs && (displayStatus === 'working' || displayStatus === 'paused'))
  const announcement = `${agent?.name || 'Agent'}: ${labelText}${notice ? `. ${notice}` : ''}`

  return (
    <div ref={rootRef} className={`agent-status-root align-${align} ${className}`}>
      <span className="sr-only" aria-live="polite">{announcement}</span>

      <div className={`agent-status-pill-wrap status-${displayStatus}`}>
        <button
          ref={pillRef}
          type="button"
          className="agent-status-pill"
          aria-expanded={expanded}
          aria-controls={panelId}
          aria-label={`${agent?.name || 'Agent'}, ${labelText}${showTimer ? `, ${formatElapsed(elapsedMs)}` : ''}`}
          onClick={() => setExpanded(!expanded)}
        >
          <span className={`agent-status-ring ring-${displayStatus}`} aria-hidden="true">
            {displayStatus === 'done' ? <Check size={12} /> :
             displayStatus === 'failed' ? <X size={12} /> :
             displayStatus === 'needs-input' ? <span className="agent-status-dot" /> :
             agent?.mark || <Sparkles size={12} />}
          </span>

          <span className={`agent-status-label ${displayStatus === 'working' ? 'is-shimmer' : ''}`}>
            {displayStatus === 'working' && <ActivityIcon size={13} className="agent-status-activity-icon" />}
            <span>{labelText}</span>
          </span>

          {activity?.progress && displayStatus === 'working' && (
            <span className="agent-status-count">{activity.progress.value} of {activity.progress.total}</span>
          )}

          {showTimer && (
            <span className="agent-status-timer">{formatElapsed(elapsedMs)}</span>
          )}

          <ChevronDown size={13} className={`agent-status-chevron ${expanded ? 'is-open' : ''}`} />
        </button>

        {displayStatus === 'needs-input' && (onDeny || onApprove) && (
          <div className="agent-status-inline-actions">
            {onDeny && <button type="button" className="agent-inline-btn" onClick={onDeny}>Deny</button>}
            {onApprove && <button type="button" className="agent-inline-btn is-accent" onClick={onApprove}>Approve</button>}
          </div>
        )}

        {displayStatus === 'failed' && onRetry && (
          <div className="agent-status-inline-actions">
            <button type="button" className="agent-inline-btn is-accent" onClick={onRetry}>
              <RotateCcw size={12} /><span>Retry</span>
            </button>
          </div>
        )}
      </div>

      {expanded && (
        <div id={panelId} className="agent-status-panel" role="region" aria-label={`${agent?.name || 'Agent'} run steps`}>
          <div className="agent-status-panel-header">
            <div className="agent-status-panel-title">
              <strong>{agent?.name || 'Fieldnote'}</strong>
              <span>{totalCount > 0 ? `${completedCount} of ${totalCount} steps` : 'No steps yet'}</span>
            </div>
            {startMs && (
              <span className="agent-status-timer">
                <Clock3 size={12} /> {formatElapsed(elapsedMs)}
              </span>
            )}
          </div>

          {totalCount > 0 && (
            <div
              className="agent-status-progressbar"
              role="progressbar"
              aria-valuemin={0}
              aria-valuemax={totalCount}
              aria-valuenow={completedCount}
              aria-valuetext={`${completedCount} of ${totalCount} steps finished`}
            >
              <div className="agent-status-progressbar-fill" style={{ width: `${progressPct}%` }} />
            </div>
          )}

          <ul className="agent-status-steps">
            {visibleSteps.length > 0 ? visibleSteps.map(step => {
              const StepIcon = step.icon || Sparkles
              const stepDuration = step.durationMs != null
                ? formatDuration(step.durationMs)
                : step.status === 'active' && step.startedAt
                  ? formatElapsed(Math.max(0, nowTick - new Date(step.startedAt).getTime()))
                  : ''
              return (
                <li key={step.id} className={`agent-status-step step-${step.status}`}>
                  <span className="agent-step-icon" aria-hidden="true">
                    {step.status === 'done' ? <Check size={13} /> :
                     step.status === 'failed' ? <AlertCircle size={13} /> :
                     <StepIcon size={13} />}
                  </span>
                  <span className="agent-step-label">{step.label}</span>
                  {stepDuration && <span className="agent-step-duration">{stepDuration}</span>}
                </li>
              )
            }) : (
              <li className="agent-status-empty">Start a research query to see live steps here.</li>
            )}
          </ul>

          {(onPause || onResume || onStop || onRetry || onOpenRun || onApprove || onDeny) && (
            <div className="agent-status-controls">
              {status === 'working' && onPause && (
                <button type="button" className="agent-ctrl-btn" onClick={onPause}><Pause size={13} /> Pause</button>
              )}
              {status === 'paused' && onResume && (
                <button type="button" className="agent-ctrl-btn" onClick={onResume}><Play size={13} /> Resume</button>
              )}
              {(status === 'working' || status === 'paused') && onStop && (
                <button type="button" className="agent-ctrl-btn" onClick={onStop}><Square size={12} /> Stop</button>
              )}
              {status === 'needs-input' && onDeny && (
                <button type="button" className="agent-ctrl-btn" onClick={onDeny}>Deny</button>
              )}
              {status === 'needs-input' && onApprove && (
                <button type="button" className="agent-ctrl-btn is-accent" onClick={onApprove}>Approve</button>
              )}
              {status === 'failed' && onRetry && (
                <button type="button" className="agent-ctrl-btn is-accent" onClick={onRetry}><RotateCcw size={13} /> Retry</button>
              )}
              {onOpenRun && (
                <button
                  type="button"
                  className="agent-ctrl-btn is-right"
                  onClick={() => {
                    onOpenRun()
                    setOpenedConfirm(true)
                    setTimeout(() => setOpenedConfirm(false), 1500)
                  }}
                >
                  {openedConfirm ? <Check size={13} /> : <ArrowUpRight size={13} />}
                  <span>{openedConfirm ? 'Opened' : 'Open trace'}</span>
                </button>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
