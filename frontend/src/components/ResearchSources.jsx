import { ArrowUpRight, Check, Globe2, LoaderCircle, TriangleAlert } from 'lucide-react'
import { useId, useState } from 'react'

function domain(url) {
  try { return new URL(url).hostname.replace(/^www\./, '') } catch { return 'Source' }
}

export function ResearchSources({ sources, reading, highlighted, onClearHighlight }) {
  const [expanded, setExpanded] = useState(false)
  const listId = useId()
  return (
    <aside className={`research-sources ${expanded || highlighted ? 'sources-expanded' : ''}`} aria-label="Research sources">
      <div className="research-sources-heading"><Globe2 size={16} /><h2>Sources</h2><span>{sources.length}</span><button type="button" aria-expanded={Boolean(expanded || highlighted)} aria-controls={listId} onClick={() => { setExpanded(!(expanded || highlighted)); onClearHighlight() }}>{expanded || highlighted ? 'Hide' : 'Show'}</button></div>
      <div id={listId} className="research-source-list">
      {!sources.length && <p className="source-empty">Sources will appear here after the search.</p>}
      {sources.map((source, index) => (
        <details key={source.id || source.url} id={`source-${source.id || index + 1}`} className={highlighted === source.id ? 'is-highlighted' : ''}>
          <summary>
            <span className="source-letter" aria-hidden="true">{domain(source.url)[0].toUpperCase()}</span>
            <span><small>{domain(source.url)}</small><strong>{source.title || domain(source.url)}</strong></span>
            <span className="source-number">{index + 1}</span>
          </summary>
          <div className="source-expanded">
            <p>{source.snippet || source.content?.slice(0, 350) || 'No preview available.'}</p>
            <span className="source-read-status">
              {source.status === 'read' ? <Check size={12} /> : source.status === 'failed' ? <TriangleAlert size={12} /> : reading ? <LoaderCircle size={12} className="spin" /> : <Globe2 size={12} />}
              {source.status === 'read' ? 'Page read' : source.status === 'failed' ? 'Read failed' : reading ? 'Awaiting reader' : 'Found'}
            </span>
            {source.error && <p>{source.error}</p>}
            <a href={source.url} target="_blank" rel="noopener noreferrer">Open source <ArrowUpRight size={12} /></a>
          </div>
        </details>
      ))}
      </div>
    </aside>
  )
}
