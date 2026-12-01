import { useEffect, useRef, useState } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  ArrowDownToLine, ArrowUp, ArrowUpRight, BookOpen, Check, ChevronDown,
  Copy, FileText, Globe2, KeyRound, Layers3, LoaderCircle, LockKeyhole,
  MessageSquareText, PanelLeft, Plus, ShieldCheck, Sparkles, Trash2, X,
} from 'lucide-react'
import { useResearch } from './useResearch'
import { AgentStatus } from './components/AgentStatus'
import { ResearchWorkflow } from './components/ResearchWorkflow'
import { ResearchSources } from './components/ResearchSources'
import { ResearchAnswer } from './components/ResearchAnswer'
import { AgentTimeline } from './components/AgentTimeline'
import { BrandMark } from './components/BrandMark'
import { GenerationStats } from './components/GenerationStats'

const llmProviders = [
  { id: 'nvidia', label: 'NVIDIA NIM', defaultModel: 'nvidia/nemotron-3.5-lightning-30b-a3b' },
  { id: 'openai', label: 'OpenAI', defaultModel: 'gpt-4o-mini' },
  { id: 'anthropic', label: 'Anthropic (Claude)', defaultModel: 'claude-3-5-sonnet-latest' },
  { id: 'gemini', label: 'Google Gemini', defaultModel: 'gemini-2.5-flash' },
  { id: 'openrouter', label: 'OpenRouter', defaultModel: 'anthropic/claude-3.5-sonnet' },
  { id: 'groq', label: 'Groq', defaultModel: 'llama-3.3-70b-versatile' },
  { id: 'custom', label: 'Custom OpenAI-compatible', defaultModel: '' },
]

const stages = [
  { id: 'plan', activeLabel: 'Planning subquestions', doneLabel: 'Planned subquestions', icon: Layers3, field: 'plan' },
  { id: 'search', activeLabel: 'Searching approved sources', doneLabel: 'Searched approved sources', icon: Globe2, field: 'search_results' },
  { id: 'reader', activeLabel: 'Reading source pages', doneLabel: 'Read source pages', icon: BookOpen, field: 'scraped_content' },
  { id: 'writer', activeLabel: 'Drafting report', doneLabel: 'Drafted report', icon: FileText, field: 'report' },
  { id: 'verifier', activeLabel: 'Verifying claims', doneLabel: 'Verified claims', icon: ShieldCheck, field: 'verification' },
  { id: 'synthesis', activeLabel: 'Revising report', doneLabel: 'Revised report', icon: Sparkles, field: 'report' },
  { id: 'critic', activeLabel: 'Reviewing quality', doneLabel: 'Reviewed quality', icon: MessageSquareText, field: 'feedback' },
]

const starterPrompts = [
  { title: 'Compare frameworks', description: 'LangGraph, AutoGen, and CrewAI', prompt: 'Compare LangGraph, AutoGen, and CrewAI for a bounded technical research workflow.' },
  { title: 'Evaluate evidence', description: 'Conflicting sources and outdated docs', prompt: 'How should a research agent handle conflicting credible sources and outdated docs?' },
  { title: 'Explore agent security', description: 'Defenses against prompt injection', prompt: 'What defenses help a research agent ignore prompt injections in retrieved web pages?' },
]

const inProgress = status => status === 'running' || status === 'queued'
const dateLabel = value => new Date(value).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
const markdownComponents = {
  a: ({ children, ...props }) => <a {...props} target="_blank" rel="noopener noreferrer">{children}</a>,
}

function buildAgentStatusProps(run, running) {
  if (!run) return { status: 'idle', steps: [], activity: { label: 'Ready' } }
  const mappedSteps = stages.map(stage => {
    const raw = run.steps?.[stage.id] || {}
    const st = raw.status || 'waiting'
    const status = st === 'complete' ? 'done' : st === 'running' ? 'active' : st === 'failed' ? 'failed' : 'pending'
    const durationMs = raw.started_at && raw.finished_at
      ? Math.max(0, new Date(raw.finished_at).getTime() - new Date(raw.started_at).getTime())
      : undefined
    return {
      id: stage.id,
      label: status === 'done' ? stage.doneLabel : stage.activeLabel,
      icon: stage.icon,
      status,
      startedAt: raw.started_at,
      durationMs,
    }
  })
  const activeIndex = mappedSteps.findIndex(s => s.status === 'active')
  const activeStage = stages[activeIndex] || stages[0]
  const doneCount = mappedSteps.filter(s => s.status === 'done').length

  let status = 'idle'
  let activity = { label: 'Ready' }
  if (running) {
    status = 'working'
    activity = {
      label: activeStage.activeLabel,
      icon: activeStage.icon,
      progress: { value: Math.min(doneCount + 1, stages.length), total: stages.length },
    }
  } else if (run.status === 'failed') {
    status = 'failed'
    activity = { label: run.error ? run.error.slice(0, 60) : 'Run interrupted' }
  } else if (run.status === 'complete') {
    status = 'done'
    const parts = []
    if (run.sources?.length) parts.push(`${run.sources.length} sources`)
    if (run.score != null) parts.push(`${run.score}/10`)
    activity = { label: parts.join(' · ') || 'Report ready' }
  }

  return {
    status,
    startedAt: run.created_at,
    endedAt: run.finished_at,
    activity,
    steps: mappedSteps,
  }
}

function buildPlanSteps(run) {
  const subquestions = run?.plan?.subquestions || []
  if (!subquestions.length) return []
  const allDone = run.status === 'complete'
  return subquestions.map((q, idx) => ({
    id: `sq-${idx}`,
    title: q,
    state: allDone ? 'done' : 'pending',
  }))
}

function buildToolCalls(run) {
  if (!run) return []
  const calls = []
  const queries = run.plan?.search_queries || []
  const searchDone = run.steps?.search?.status === 'complete'
  const searchRunning = run.steps?.search?.status === 'running'
  queries.forEach((q, idx) => {
    calls.push({
      id: `search-${idx}`,
      tool: 'web',
      title: `Searched "${q}"`,
      titles: { running: `Searching "${q}"` },
      status: searchRunning ? 'running' : searchDone ? 'success' : run.steps?.search?.status === 'failed' ? 'error' : 'pending',
      input: { query: q },
      output: run.sources?.length ? { type: 'text', text: `${run.sources.length} candidate URLs found` } : undefined,
    })
  })
  ;(run.sources || []).forEach((src, idx) => {
    const st = src.status === 'read' ? 'success' : src.status === 'failed' ? 'error' : 'pending'
    calls.push({
      id: `read-${src.id || idx}`,
      tool: 'web',
      title: `Read ${src.title || src.url}`,
      titles: { running: `Reading ${src.title || src.url}` },
      status: st,
      summary: src.id || undefined,
      message: src.error || undefined,
      input: { url: src.url },
      output: src.content ? { type: 'text', text: src.content.slice(0, 600) } : undefined,
    })
  })
  return calls
}

function buildTimelineSpans(run) {
  if (!run?.created_at) return []
  const baseMs = new Date(run.created_at).getTime()
  const nowMs = Date.now()
  return stages.flatMap(stage => {
    const raw = run.steps?.[stage.id]
    if (!raw?.started_at) return []
    const start = Math.max(0, (new Date(raw.started_at).getTime() - baseMs) / 1000)
    const endMs = raw.finished_at ? new Date(raw.finished_at).getTime() : (raw.status === 'running' ? nowMs : new Date(raw.started_at).getTime() + 200)
    const end = Math.max(start + 0.1, (endMs - baseMs) / 1000)
    return [{
      id: stage.id,
      agent: stage.id.charAt(0).toUpperCase() + stage.id.slice(1),
      kind: stage.id === 'search' || stage.id === 'reader' ? 'tool' : 'thinking',
      status: raw.status === 'failed' ? 'failed' : 'ok',
      label: raw.status === 'complete' ? stage.doneLabel : stage.activeLabel,
      start,
      end,
    }]
  })
}

export default function App() {
  const {
    runs, run, selectedId, health, connectionError, runError, submitting,
    byok, hasByok, saveByok, clearByok, refresh, select, clear, remove, start, unlock,
  } = useResearch()
  const [topic, setTopic] = useState('')
  const [tab, setTab] = useState('report')
  const [accessCode, setAccessCode] = useState('')
  const [unlocking, setUnlocking] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(() => window.innerWidth > 760)
  const [keysOpen, setKeysOpen] = useState(false)
  const [byokDraft, setByokDraft] = useState(byok)
  const [byokSaved, setByokSaved] = useState(false)
  const [highlightedSource, setHighlightedSource] = useState(null)
  const [copyStatus, setCopyStatus] = useState('')
  const input = useRef(null)
  const traceRef = useRef(null)
  const keysRef = useRef(null)

  useEffect(() => {
    if (!input.current) return
    input.current.style.height = 'auto'
    input.current.style.height = `${Math.min(150, input.current.scrollHeight)}px`
  }, [topic, selectedId])

  useEffect(() => {
    if (!keysOpen) return
    const previous = document.activeElement
    const dialog = keysRef.current
    dialog?.querySelector('button, input, select')?.focus()
    function trapFocus(event) {
      if (event.key !== 'Tab') return
      const controls = [...dialog.querySelectorAll('button, input, select')].filter(control => !control.disabled)
      const first = controls[0]
      const last = controls[controls.length - 1]
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus() }
      if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus() }
    }
    dialog?.addEventListener('keydown', trapFocus)
    return () => { dialog?.removeEventListener('keydown', trapFocus); previous?.focus() }
  }, [keysOpen])

  const activeRun = runs.find(item => inProgress(item.status))
  const running = inProgress(run?.status)
  const ready = Boolean(health && !health.authentication_required && (health.status === 'ready' || hasByok))
  const sources = run?.sources ?? []
  const verification = run?.verification
  const verificationCounts = verification?.counts ?? {}
  const needsReview = run?.status === 'complete' && (
    sources.length === 0 || (run.score != null && run.score < 5) ||
    verification?.status !== 'complete' || verificationCounts.conflicting > 0 || verificationCounts.unsupported > 0
  )
  const error = connectionError || runError || run?.error || (
    !hasByok && health?.missing?.length
      ? `Add ${health.missing.join(' and ')} to .env or configure API Keys (BYOK).`
      : ''
  )
  const activeProviderLabel = hasByok
    ? (llmProviders.find(p => p.id === byok.provider)?.label || 'BYOK')
    : (run?.trace?.model || health?.model || 'Default model')

  useEffect(() => { setCopyStatus(''); setHighlightedSource(null) }, [selectedId])

  const statusRun = run || activeRun
  const agentProps = buildAgentStatusProps(statusRun, inProgress(statusRun?.status))
  const planSteps = buildPlanSteps(run)
  const toolCalls = buildToolCalls(run)
  const timelineSpans = buildTimelineSpans(run)

  useEffect(() => {
    const onKey = event => {
      if ((event.ctrlKey || event.metaKey) && event.key === 'k') {
        event.preventDefault()
        input.current?.focus()
      }
      if (event.key === 'Escape' && keysOpen) {
        setKeysOpen(false)
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [keysOpen])

  function newResearch() {
    if (window.innerWidth <= 760) setSidebarOpen(false)
    clear()
    setTopic('')
    setTab('report')
    input.current?.focus()
  }

  function openRun(item) {
    if (window.innerWidth <= 760) setSidebarOpen(false)
    select(item.id)
    setTopic('')
    setTab('report')
  }

  function submitTopic(nextTopic) {
    const value = (nextTopic ?? topic).trim()
    if (value.length < 3 || activeRun || running || submitting || !ready) return
    setTab('report')
    setTopic('')
    start(value)
  }

  function handleSubmit(event) {
    event.preventDefault()
    submitTopic()
  }

  function handleComposerKeyDown(event) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      submitTopic()
    }
  }

  function navigateTabs(event) {
    const tabs = ['report', 'evidence', 'review', 'sources']
    const index = tabs.indexOf(tab)
    const next = event.key === 'ArrowRight' ? (index + 1) % tabs.length
      : event.key === 'ArrowLeft' ? (index + tabs.length - 1) % tabs.length
      : event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : null
    if (next == null) return
    event.preventDefault()
    setTab(tabs[next])
    document.getElementById(`tab-${tabs[next]}`)?.focus()
  }

  function download() {
    if (!run?.report) return
    const evidence = verification?.claims?.map(item =>
      `- **${item.status}** ${item.claim}${item.citations?.length ? ` (${item.citations.join(', ')})` : ''}`
    ).join('\n') || 'No checked claims were returned.'
    const content = `# ${run.topic}\n\n${run.report}\n\n---\n\n## Evidence check\n\n${verification?.summary || 'Evidence check unavailable.'}\n\n${evidence}\n\n---\n\n## Critic review\n\n${run.feedback || 'Review pending.'}`
    const url = URL.createObjectURL(new Blob([content], { type: 'text/markdown;charset=utf-8' }))
    const link = document.createElement('a')
    link.href = url
    link.download = `${run.topic.replace(/[^a-z0-9]+/gi, '-').slice(0, 70)}.md`
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  const composer = (
        <div className="gpt-composer-wrap">
          <form className="gpt-composer" onSubmit={handleSubmit}>
            <label htmlFor="topic" className="sr-only">Research topic</label>
            <textarea
              ref={input}
              id="topic"
              rows={1}
              maxLength={1000}
              value={topic}
              onChange={e => setTopic(e.target.value)}
              onKeyDown={handleComposerKeyDown}
              placeholder="Ask a technical research question…"
            />
            <div className="gpt-composer-bar">
              <button type="button" className="gpt-chip-btn" onClick={() => { setByokDraft(byok); setKeysOpen(true) }}>
                <Layers3 size={13} />
                <span>{hasByok ? `BYOK · ${llmProviders.find(p => p.id === byok.provider)?.label}` : 'Choose model'}</span>
              </button>
              <button
                type="submit"
                className="gpt-send-btn"
                aria-label="Start research"
                disabled={topic.trim().length < 3 || Boolean(activeRun) || running || submitting || !ready}
              >
                {submitting || activeRun || running ? <LoaderCircle size={16} className="spin" /> : <ArrowUp size={16} />}
              </button>
            </div>
          </form>
          <p className="gpt-disclaimer">ResearchGPT checks cited claims against retrieved pages, but always verify critical facts in the Sources tab.</p>
        </div>
  )

  return (
    <div className={`gpt-shell ${sidebarOpen ? 'sidebar-open' : 'sidebar-closed'}`}>
      <aside className="gpt-sidebar" aria-label="Research history">
        <div className="workspace-brand"><BrandMark size={22} /><strong>ResearchGPT</strong></div>
        <div className="gpt-sidebar-top">
          <button type="button" className="gpt-new-chat" onClick={newResearch}>
            <Plus size={16} />
            <span>New research</span>
          </button>
          <button type="button" className="gpt-icon-btn mobile-only" aria-label="Close sidebar" onClick={() => setSidebarOpen(false)}>
            <X size={16} />
          </button>
        </div>

        <div className="gpt-history-list">
          <p className="gpt-sidebar-label">Recent</p>
          {runs.length ? runs.map(item => (
            <div key={item.id} className={`gpt-history-row ${item.id === selectedId ? 'is-active' : ''}`}>
              <button
                type="button"
                className="gpt-history-item"
                onClick={() => openRun(item)}
              >
                <FileText size={14} />
                <span className="gpt-history-title">{item.topic}</span>
                <small>{inProgress(item.status) ? 'Live' : dateLabel(item.created_at)}</small>
              </button>
              {!inProgress(item.status) && (
                <button
                  type="button"
                  className="gpt-history-delete"
                  aria-label={`Delete ${item.topic}`}
                  title="Delete run"
                  onClick={e => { e.stopPropagation(); remove(item.id) }}
                >
                  <Trash2 size={13} />
                </button>
              )}
            </div>
          )) : (
            <p className="gpt-history-empty">Your research runs will appear here.</p>
          )}
        </div>

        <div className="gpt-sidebar-footer">
          <button type="button" className="gpt-footer-btn" onClick={() => { setByokDraft(byok); setKeysOpen(true) }}>
            <KeyRound size={15} />
            <span>API Keys (BYOK)</span>
            {hasByok && <span className="gpt-badge">Active</span>}
          </button>
          <div className="gpt-conn-row">
            <span className={`connection-dot ${ready ? 'is-connected' : ''}`} />
            <span>
              {ready
                ? (health?.mode === 'cloud' ? 'Cloud' : health?.database === 'postgresql' ? 'NeonDB' : 'SQLite')
                : connectionError ? 'Offline' : 'Setup needed'}
            </span>
          </div>
        </div>
      </aside>

      <div className="gpt-main">
        <header className="gpt-topbar">
          <div className="gpt-topbar-left">
            <button type="button" className="gpt-icon-btn" aria-label="Toggle sidebar" onClick={() => setSidebarOpen(v => !v)}>
              <PanelLeft size={17} />
            </button>
            <span className="gpt-brand" style={{ display: 'inline-flex', alignItems: 'center', gap: '7px' }}><BrandMark size={17} />ResearchGPT<span className="brand-dot">.</span></span>
            <button type="button" className="gpt-model-chip" title={activeProviderLabel} onClick={() => { setByokDraft(byok); setKeysOpen(true) }}>{activeProviderLabel}<ChevronDown size={12} /></button>
          </div>

          <div className="gpt-topbar-right">
            <AgentStatus
              {...agentProps}
              align="end"
              agent={{ name: 'ResearchGPT', mark: <BrandMark size={13} /> }}
              onRetry={run?.status === 'failed' && ready ? () => start(run.topic) : undefined}
              onOpenRun={statusRun ? () => {
                if (!run) { openRun(statusRun); return }
                if (traceRef.current) {
                  traceRef.current.open = true
                  traceRef.current.scrollIntoView({ behavior: 'smooth', block: 'start' })
                }
              } : undefined}
            />
          </div>
        </header>

        <main className="gpt-scroll">
          <div className="gpt-thread">
            {health?.authentication_required && (
              <form
                className="deployment-access"
                onSubmit={async event => {
                  event.preventDefault()
                  setUnlocking(true)
                  if (await unlock(accessCode)) setAccessCode('')
                  setUnlocking(false)
                }}
              >
                <div><LockKeyhole size={16} /><label htmlFor="access-code">Private research workspace</label></div>
                <p>Enter your deployment access code to use the research agents.</p>
                <div>
                  <input id="access-code" type="password" value={accessCode} onChange={e => setAccessCode(e.target.value)} autoComplete="current-password" placeholder="Deployment access code" />
                  <button className="button button-outline" disabled={!accessCode.trim() || unlocking}>{unlocking ? 'Checking…' : 'Unlock'}</button>
                </div>
              </form>
            )}

            {error && (
              <div className="notice notice-error" role="alert">
                <span>{error}</span>
                {run?.status === 'failed' && ready && !connectionError
                  ? <button type="button" disabled={Boolean(activeRun) || submitting} onClick={() => start(run.topic)}>Retry</button>
                  : <button type="button" onClick={refresh}>Reconnect</button>}
              </div>
            )}

            {activeRun && activeRun.id !== selectedId && (
              <button type="button" className="notice active-notice" onClick={() => openRun(activeRun)}>
                <LoaderCircle size={15} className="spin" />
                <span>A research run is in progress. Open it to follow along.</span>
              </button>
            )}

            {!selectedId && !run && (
              <section className="gpt-welcome">
                <div className="gpt-welcome-mark"><BrandMark size={26} /></div>
                <h1>What would you like to research?</h1>
                <p>Explore a question. Follow the sources. Get a report you can verify.</p>
                {composer}
                <div className="gpt-starters">
                  {starterPrompts.map(item => (
                    <button key={item.title} type="button" className="gpt-starter-card" onClick={() => { setTopic(item.prompt); input.current?.focus() }}>
                      <Globe2 size={16} /><span><strong>{item.title}</strong><small>{item.description}</small></span><ArrowUpRight size={14} />
                    </button>
                  ))}
                </div>
              </section>
            )}

            {selectedId && !run && (
              <div className="loading-state" role="status"><LoaderCircle size={18} className="spin" /> Loading research run…</div>
            )}

            {run && (
              <div className="gpt-turn-pair">
                <div className="gpt-user-row">
                  <h1 className="research-question">{run.topic}</h1>
                </div>

                <div className="gpt-assistant-row">
                  <div className="gpt-avatar" aria-hidden="true"><BrandMark size={16} /></div>
                  <div className="gpt-assistant-body">
                    <div className="gpt-assistant-meta">
                      <span className={`run-state ${running ? 'is-running' : ''} ${needsReview ? 'needs-review' : ''}`}>
                        {running ? 'Researching…' : run.status === 'failed' ? 'Interrupted' : needsReview ? 'Needs review' : 'Verified report'}
                      </span>
                      {run.word_count > 0 && <span>{run.word_count.toLocaleString()} words</span>}
                      {run.score != null && <span className={`quality-score ${needsReview ? 'needs-review' : ''}`}>Critic <strong>{run.score}/10</strong></span>}
                      <button type="button" className="answer-action" disabled={!run.report} onClick={async () => {
                        try {
                          await navigator.clipboard.writeText(run.report)
                          setCopyStatus('Copied')
                        } catch { setCopyStatus('Copy unavailable') }
                      }}><Copy size={14} />{copyStatus || 'Copy'}</button>
                      <button type="button" className="answer-action" disabled={Boolean(activeRun) || submitting || !ready} onClick={() => start(run.topic)}>Research again</button>
                      <button type="button" className="gpt-export-btn" onClick={download} disabled={!run.report}>
                        <ArrowDownToLine size={14} /><span>Export .md</span>
                      </button>
                    </div>

                    <ResearchWorkflow key={run.id} run={run} steps={agentProps.steps} plan={planSteps} calls={toolCalls} running={running} />
                    <div className="gpt-tabs" role="tablist" aria-label="Research output" onKeyDown={navigateTabs}>
                      {[
                        ['report', 'Report'],
                        ['evidence', 'Evidence'],
                        ['review', 'Review'],
                        ['sources', 'Sources'],
                      ].map(([id, label]) => (
                        <button
                          key={id}
                          type="button"
                          role="tab"
                          id={`tab-${id}`}
                          aria-controls="result-content"
                          aria-selected={tab === id}
                          tabIndex={tab === id ? 0 : -1}
                          className={tab === id ? 'is-active' : ''}
                          onClick={() => setTab(id)}
                        >
                          {label}
                          {id === 'sources' && <span className="tab-count">{sources.length}</span>}
                          {id === 'evidence' && verification?.claims?.length > 0 && <span className="tab-count">{verification.claims.length}</span>}
                        </button>
                      ))}
                    </div>

                    <div className="result-content" id="result-content" role="tabpanel" aria-labelledby={`tab-${tab}`} tabIndex={0}>
                      {tab === 'sources' ? (
                        <div className="sources">
                          {sources.length ? sources.map(source => (
                            <a key={source.url} href={source.url} target="_blank" rel="noopener noreferrer">
                              <Globe2 size={16} />
                              <span>
                                <strong>{source.title}</strong>
                                <small>{source.url}</small>
                                <span className="source-meta">
                                  <span className={`source-status source-status-${source.status || 'found'}`}>
                                    {source.status === 'read' ? 'Page read' : source.status === 'failed' ? 'Read failed' : 'Found'}
                                  </span>
                                  {source.id && <span>{source.id}</span>}
                                </span>
                                {source.error && <p>{source.error}</p>}
                                {source.snippet && <p>{source.snippet}</p>}
                              </span>
                              <ArrowUpRight size={14} />
                            </a>
                          )) : (
                            <p className="output-placeholder">{running ? 'Source links will appear when search completes.' : 'No source links were returned.'}</p>
                          )}
                        </div>
                      ) : tab === 'evidence' ? (
                        <section className="evidence-panel">
                          <div className={`evidence-summary evidence-${verification?.status || 'pending'}`}>
                            <ShieldCheck size={17} />
                            <div>
                              <strong>{verification?.status === 'complete' ? 'Claim check complete' : running ? 'Claim check pending' : 'Claims remain unverified'}</strong>
                              <p>{verification?.summary || 'Checks report claims against exact quotes from retrieved pages.'}</p>
                            </div>
                          </div>
                          {verification?.claims?.length ? (
                            <div className="evidence-claims">
                              {verification.claims.map((item, idx) => (
                                <article className="evidence-claim" key={`${item.claim}-${idx}`}>
                                  <div className="evidence-claim-heading">
                                    <span className={`source-status source-status-${item.status === 'supported' ? 'read' : 'failed'}`}>{item.status}</span>
                                    <p>{item.claim}</p>
                                  </div>
                                  {item.citations?.length > 0 && <small>Citations: {item.citations.join(', ')}</small>}
                                  {item.evidence?.map((q, qIdx) => (
                                    <blockquote key={`${q.source_id}-${qIdx}`}>
                                      <p>“{q.quote}”</p>
                                      <cite>{q.source_id} · {q.stance}</cite>
                                    </blockquote>
                                  ))}
                                </article>
                              ))}
                            </div>
                          ) : (
                            <p className="output-placeholder">{running ? 'The verifier runs after the report is drafted.' : 'No material claims were checked.'}</p>
                          )}
                        </section>
                      ) : (
                        <div className="markdown">
                          <ResearchAnswer
                            text={(tab === 'report' ? run.report : run.feedback) || (running ? 'Research is in progress. The report will appear here.' : 'No output was returned for this stage.')}
                            sources={sources}
                            onCitation={id => {
                              setHighlightedSource(id)
                              requestAnimationFrame(() => {
                                const target = document.getElementById(`source-${id}`)
                                if (target) {
                                  target.open = true
                                  target.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'nearest' })
                                }
                              })
                            }}
                          />
                          {tab === 'report' && (
                            <>
                              <GenerationStats run={run} />

                            </>
                          )}
                        </div>
                      )}
                    </div>

                    <details ref={traceRef} className="agent-output">
                      <summary><span>Agent output & execution trace</span><ChevronDown size={14} /></summary>
                      <div>
                        <AgentTimeline spans={timelineSpans} trace={run.trace} />
                        {stages.slice(0, 3).map(stage => (
                          <section key={stage.id}>
                            <h3>{stage.id === 'plan' ? 'Bounded plan' : stage.id === 'reader' ? 'Source reader' : 'Web search'}</h3>
                            <div className="markdown">
                              <Markdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
                                {stage.id === 'plan'
                                  ? (run.plan ? `Subquestions: ${run.plan.subquestions?.join('; ')}\n\nApproved domains: ${run.plan.allowed_domains?.join(', ')}` : 'No plan yet.')
                                  : (run[stage.field] || 'No output yet.')}
                              </Markdown>
                            </div>
                          </section>
                        ))}
                        {run.trace && (
                          <section>
                            <h3>Execution trace</h3>
                            <pre>{JSON.stringify(run.trace, null, 2)}</pre>
                          </section>
                        )}
                      </div>
                    </details>
                  </div>
                  <ResearchSources key={run.id} sources={sources} reading={run.steps?.reader?.status === 'running'} highlighted={highlightedSource} onClearHighlight={() => setHighlightedSource(null)} />
                </div>
              </div>
            )}
          </div>
        </main>

        {(selectedId || run) && composer}
      </div>

      {keysOpen && (
        <div className="gpt-modal-backdrop" role="dialog" aria-modal="true" aria-label="API Keys (BYOK)" onClick={e => { if (e.target === e.currentTarget) setKeysOpen(false) }}>
          <div className="gpt-modal" ref={keysRef}>
            <div className="gpt-modal-head">
              <h2>API Keys (BYOK)</h2>
              <button type="button" className="gpt-icon-btn" aria-label="Close" onClick={() => setKeysOpen(false)}><X size={16} /></button>
            </div>
            <p className="byok-hint">Use any OpenAI, Claude, Gemini, Groq, OpenRouter, NVIDIA, or custom endpoint. Keys stay in this tab&apos;s sessionStorage and are never saved to the database.</p>
            <form
              className="byok-form"
              onSubmit={e => {
                e.preventDefault()
                saveByok(byokDraft)
                setByokSaved(true)
                setTimeout(() => { setByokSaved(false); setKeysOpen(false) }, 600)
              }}
            >
              <div className="byok-grid">
                <label>
                  <span>LLM Provider</span>
                  <select value={byokDraft.provider} onChange={e => setByokDraft({ ...byokDraft, provider: e.target.value })}>
                    {llmProviders.map(p => <option key={p.id} value={p.id}>{p.label}</option>)}
                  </select>
                </label>
                <label>
                  <span>Model (Optional)</span>
                  <input type="text" autoComplete="off" value={byokDraft.model} onChange={e => setByokDraft({ ...byokDraft, model: e.target.value })} placeholder={llmProviders.find(p => p.id === byokDraft.provider)?.defaultModel || 'model-name'} />
                </label>
                <label>
                  <span>LLM API Key</span>
                  <input type="password" autoComplete="off" value={byokDraft.llmKey} onChange={e => setByokDraft({ ...byokDraft, llmKey: e.target.value })} placeholder="sk-... / nvapi-... / AIza..." />
                </label>
                {byokDraft.provider === 'custom' && (
                  <label>
                    <span>Custom Base URL</span>
                    <input type="url" autoComplete="off" value={byokDraft.baseUrl} onChange={e => setByokDraft({ ...byokDraft, baseUrl: e.target.value })} placeholder="https://api.example.com/v1" />
                  </label>
                )}
                <label>
                  <span>Tavily API Key (Search)</span>
                  <input type="password" autoComplete="off" value={byokDraft.tavily} onChange={e => setByokDraft({ ...byokDraft, tavily: e.target.value })} placeholder="tvly-..." />
                </label>
                <label>
                  <span>Firecrawl API Key (Optional)</span>
                  <input type="password" autoComplete="off" value={byokDraft.firecrawl} onChange={e => setByokDraft({ ...byokDraft, firecrawl: e.target.value })} placeholder="fc-... (JS scraping & search)" />
                </label>
              </div>
              <div className="byok-actions">
                <button type="submit" className="button button-primary">{byokSaved ? 'Saved' : 'Save keys'}</button>
                {(byok.llmKey || byok.tavily || byok.firecrawl || byok.model || byok.baseUrl) && (
                  <button type="button" className="button button-quiet" onClick={() => {
                    const empty = { provider: 'nvidia', model: '', baseUrl: '', llmKey: '', tavily: '', firecrawl: '' }
                    setByokDraft(empty)
                    clearByok()
                  }}>Clear</button>
                )}
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  )
}
