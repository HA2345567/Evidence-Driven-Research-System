import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'

// Convert only citations that match a source returned by this research run.
function sourceCitations({ sources }) {
  const ids = new Set(sources.map(source => source.id).filter(Boolean))
  return function transform(tree) {
    function walk(node) {
      if (!node.children || ['link', 'code', 'inlineCode'].includes(node.type)) return
      if (node.type === 'table') {
        const headers = node.children[0]?.children.map(cell =>
          cell.children.map(part => part.value || '').join('').trim().toLowerCase()
        ) || []
        if (headers.length === 3 && headers[0] === 'id' && headers[1] === 'title' && headers[2] === 'url') {
          node.data = { ...node.data, hProperties: { className: 'reference-table' } }
          for (const row of node.children.slice(1)) {
            for (const link of row.children[2]?.children || []) {
              if (link.type !== 'link') continue
              try {
                const url = new URL(link.url)
                if (!['https:', 'http:'].includes(url.protocol)) continue
                link.children = [{ type: 'text', value: url.hostname.replace(/^www\./, '') }]
                link.title = link.url
              } catch { /* Preserve links whose URL cannot be parsed. */ }
            }
          }
        }
      }
      node.children = node.children.flatMap(child => {
        if (child.type !== 'text') { walk(child); return [child] }
        const parts = []
        let cursor = 0
        for (const match of child.value.matchAll(/\[(source-\d+)\]/g)) {
          if (!ids.has(match[1])) continue
          parts.push({ type: 'text', value: child.value.slice(cursor, match.index) })
          parts.push({ type: 'link', url: `#source-${match[1]}`, children: [{ type: 'text', value: match[1] }] })
          cursor = match.index + match[0].length
        }
        parts.push({ type: 'text', value: child.value.slice(cursor) })
        return parts
      })
    }
    walk(tree)
  }
}

export function ResearchAnswer({ text, sources, onCitation }) {
  return (
    <Markdown remarkPlugins={[remarkGfm, [sourceCitations, { sources }]]} components={{
      table: ({ children, className }) => <div className="report-table-scroll" role="region" aria-label="Report table" tabIndex={0}><table className={className}>{children}</table></div>,
      a: ({ href, children, title }) => {
        const source = sources.find(item => href === `#source-${item.id}`)
        if (source) return <button type="button" className="source-citation" title={source.title || source.url} aria-label={`View source ${source.id}: ${source.title || source.url}`} onClick={() => onCitation(source.id)}>{sources.indexOf(source) + 1}</button>
        return <a href={href} title={title} target="_blank" rel="noopener noreferrer">{children}</a>
      },
    }}>{text}</Markdown>
  )
}
