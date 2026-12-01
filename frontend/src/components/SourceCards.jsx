import { useState } from 'react'
import { ArrowUpRight, Globe2, LoaderCircle } from 'lucide-react'

function domainOf(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return 'source'
  }
}

export function SourceCards({
  sources = [],
  status = 'done',
  max = 3,
  highlighted = null,
}) {
  const [expanded, setExpanded] = useState(false)
  const [hovered, setHovered] = useState(null)

  if (!sources.length && status !== 'searching') return null

  const visible = expanded ? sources : sources.slice(0, max)
  const overflowCount = Math.max(0, sources.length - max)

  return (
    <section className="arc-sources" aria-label="Sources" aria-busy={status === 'searching'}>
      <div className="arc-sources-head">
        {status === 'searching' ? (
          <span className="arc-sources-status">
            <LoaderCircle size={13} className="spin" />
            <span className="is-shimmer">Searching sources…</span>
          </span>
        ) : (
          <span className="arc-sources-status">
            <Globe2 size={13} />
            <span>{sources.length} source{sources.length === 1 ? '' : 's'}</span>
          </span>
        )}
        {overflowCount > 0 && (
          <button type="button" className="arc-sources-toggle" onClick={() => setExpanded(v => !v)}>
            {expanded ? 'Show fewer' : `Show all (${sources.length})`}
          </button>
        )}
      </div>

      <div className="arc-sources-grid">
        {visible.map((source, index) => {
          const n = index + 1
          const host = domainOf(source.url)
          const preview = source.snippet || source.content?.slice(0, 180)
          return (
            <div
              key={source.id || source.url}
              className={`arc-source-card-wrap ${highlighted === n ? 'is-highlighted' : ''}`}
              onMouseEnter={() => setHovered(n)}
              onMouseLeave={() => setHovered(null)}
            >
              <a
                href={source.url}
                target="_blank"
                rel="noopener noreferrer"
                className="arc-source-card"
                aria-label={`Source ${n}: ${source.title || host}, ${host}, opens in new tab`}
              >
                <div className="arc-source-card-top">
                  <span className="arc-source-disc" aria-hidden="true">{host[0]?.toUpperCase() || 'S'}</span>
                  <span className="arc-source-host">{host}</span>
                  <span className="arc-source-num">[{n}]</span>
                </div>
                <strong className="arc-source-title">{source.title || host}</strong>
              </a>
              {hovered === n && preview && (
                <div className="arc-source-preview" role="tooltip">
                  <strong>{source.title || host}</strong>
                  <p>{preview}</p>
                </div>
              )}
            </div>
          )
        })}

        {!expanded && overflowCount > 0 && (
          <button type="button" className="arc-source-overflow" onClick={() => setExpanded(true)}>
            <span>+{overflowCount} more</span>
            <ArrowUpRight size={14} />
          </button>
        )}
      </div>
    </section>
  )
}
