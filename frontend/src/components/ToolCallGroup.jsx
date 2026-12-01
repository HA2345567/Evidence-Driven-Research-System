import { useEffect, useId, useState } from 'react'
import { AlertCircle, Check, Circle, ChevronDown, Copy, Globe2, LoaderCircle } from 'lucide-react'

function formatDuration(ms) {
  if (ms == null || ms < 0) return ''
  if (ms < 1000) return `${Math.round(ms)}ms`
  return `${(ms / 1000).toFixed(1)}s`
}

export function ToolCall({
  id,
  tool = 'web',
  title,
  titles,
  status = 'success',
  input,
  output,
  summary,
  message,
  durationMs,
  defaultOpen = false,
}) {
  const [open, setOpen] = useState(defaultOpen)
  const [copied, setCopied] = useState('')
  const panelId = useId()

  const displayTitle = titles?.[status] || title
  const toolName = typeof tool === 'object' ? tool.name : tool === 'web' ? 'Web' : tool

  function copyText(kind, value) {
    const text = typeof value === 'string' ? value : JSON.stringify(value, null, 2)
    navigator.clipboard?.writeText(text).then(() => {
      setCopied(kind)
      setTimeout(() => setCopied(''), 1400)
    }).catch(() => {})
  }

  return (
    <div className={`arc-tool-row status-${status}`}>
      <button
        type="button"
        className="arc-tool-trigger"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={`${toolName}: ${displayTitle} ${status}`}
        onClick={() => setOpen(v => !v)}
      >
        <span className="arc-tool-mark" aria-hidden="true">
          {typeof tool === 'object' ? tool.mark : <Globe2 size={14} />}
        </span>
        <span className={`arc-tool-title ${status === 'running' ? 'is-shimmer' : ''}`}>{displayTitle}</span>
        {summary && <span className="arc-tool-meta">{summary}</span>}
        {durationMs != null && <span className="arc-tool-meta">{formatDuration(durationMs)}</span>}
        <span className="arc-tool-status-icon" aria-hidden="true">
          {status === 'running' ? <LoaderCircle size={14} className="spin" /> :
           status === 'error' ? <AlertCircle size={14} /> :
           status === 'pending' ? <Circle size={12} /> : <Check size={14} />}
        </span>
      </button>

      {message && <p className="arc-tool-message">{message}</p>}

      {open && (
        <div id={panelId} className="arc-tool-detail">
          {input && (
            <div className="arc-tool-well">
              <div className="arc-tool-well-head">
                <span>Input</span>
                <button type="button" onClick={() => copyText('in', input)} aria-label="Copy input">
                  {copied === 'in' ? <Check size={12} /> : <Copy size={12} />}
                </button>
              </div>
              <pre>{JSON.stringify(input, null, 2)}</pre>
            </div>
          )}
          {output && (
            <div className="arc-tool-well">
              <div className="arc-tool-well-head">
                <span>Output</span>
                <button type="button" onClick={() => copyText('out', output)} aria-label="Copy output">
                  {copied === 'out' ? <Check size={12} /> : <Copy size={12} />}
                </button>
              </div>
              <pre>{typeof output === 'string' ? output : output.text || JSON.stringify(output.value ?? output, null, 2)}</pre>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export function ToolCallGroup({ calls = [], active = false, defaultOpen, autoCollapse = true }) {
  const hasActiveOrError = calls.some(c => c.status === 'running' || c.status === 'error')
  const [userToggled, setUserToggled] = useState(false)
  const [open, setOpen] = useState(defaultOpen ?? (active || hasActiveOrError))
  const listId = useId()

  useEffect(() => {
    if (!autoCollapse || userToggled) return
    if (!active && calls.length > 0 && calls.every(c => c.status === 'success' || c.status === 'error')) {
      const timer = setTimeout(() => setOpen(false), 450)
      return () => clearTimeout(timer)
    }
  }, [active, autoCollapse, calls, userToggled])

  if (!calls.length) return null

  return (
    <div className="arc-tool-group">
      <button
        type="button"
        className="arc-tool-group-head"
        aria-expanded={open}
        aria-controls={listId}
        onClick={() => { setUserToggled(true); setOpen(v => !v) }}
      >
        <Globe2 size={14} />
        <span className={active ? 'is-shimmer' : ''}>
          {`Tool activity · ${calls.length} calls`}
        </span>
        <ChevronDown size={14} className={`arc-chevron ${open ? 'is-open' : ''}`} />
      </button>

      {open && (
        <div id={listId} className="arc-tool-group-list">
          {calls.map(call => <ToolCall key={call.id} {...call} />)}
        </div>
      )}
    </div>
  )
}
