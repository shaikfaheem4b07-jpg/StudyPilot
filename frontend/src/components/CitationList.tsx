import type { Citation } from '../lib/types'

export function CitationList({ citations }: { citations: Citation[] }) {
  if (citations.length === 0) {
    return null
  }
  return (
    <div className="mt-3 rounded-xl border border-white/10 bg-surface p-3" aria-label="Sources">
      <p className="text-xs font-semibold uppercase tracking-wide text-muted">Sources</p>
      <ol className="mt-2 space-y-2">
        {citations.map((citation) => (
          <li key={`${citation.marker}-${citation.chunk_id}`} className="text-sm">
            <p className="flex flex-wrap items-baseline gap-2">
              <span className="badge border-primary/40 font-mono text-violet-200">{citation.marker}</span>
              <span className="font-medium text-slate-200">{citation.filename}</span>
              <span className="text-xs text-muted">page {citation.page}</span>
            </p>
            <p className="mt-1 text-xs leading-relaxed text-slate-300">{citation.snippet}</p>
          </li>
        ))}
      </ol>
    </div>
  )
}
