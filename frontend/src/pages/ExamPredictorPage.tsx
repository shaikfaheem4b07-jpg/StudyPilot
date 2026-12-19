import { useEffect, useState, type FormEvent } from 'react'
import { api, ApiError } from '../lib/api'
import type { ExamPrediction, ExamTopic, StudyDocument } from '../lib/types'

const CONFIDENCE_TEXT: Record<string, string> = {
  high: 'Strong hint',
  medium: 'Medium hint',
  low: 'Weak hint',
}

const CONFIDENCE_CLASS: Record<string, string> = {
  high: 'border-ok/50 bg-ok/10 text-ok',
  medium: 'border-warn/50 bg-warn/10 text-warn',
  low: 'border-line bg-surface text-muted',
}

function errorMessage(err: unknown): string {
  return err instanceof ApiError ? `${err.message} (${err.code})` : 'The request failed. Try again.'
}

function TopicCard({ item }: { item: ExamTopic }) {
  return (
    <article className="card" aria-label={`Topic ${item.topic}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 className="text-base font-semibold text-ink">{item.topic}</h3>
        <span className={`badge ${CONFIDENCE_CLASS[item.confidence]}`}>
          {CONFIDENCE_TEXT[item.confidence] ?? item.confidence}
        </span>
      </div>
      <p className="mt-1 text-xs text-muted">{item.basis}</p>
      <ul className="mt-3 space-y-2">
        {item.evidence.map((evidence) => (
          <li
            key={`${evidence.document_id}-${evidence.page}-${evidence.snippet}`}
            className="rounded-xl bg-surface p-3 text-xs text-muted"
          >
            <p className="text-ink">&ldquo;{evidence.snippet}&rdquo;</p>
            <p className="mt-1">
              {evidence.filename} - page {evidence.page}
            </p>
          </li>
        ))}
      </ul>
    </article>
  )
}

export function ExamPredictorPage() {
  const [documents, setDocuments] = useState<StudyDocument[]>([])
  const [selected, setSelected] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<ExamPrediction | null>(null)

  useEffect(() => {
    let active = true
    api
      .listDocuments({ status: 'ready' })
      .then((data) => {
        if (active) {
          setDocuments(data.items)
        }
      })
      .catch((err) => {
        if (active) {
          setLoadError(errorMessage(err))
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false)
        }
      })
    return () => {
      active = false
    }
  }, [])

  function toggle(id: string) {
    setSelected((prev) => (prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]))
  }

  async function predict(event: FormEvent) {
    event.preventDefault()
    setError(null)
    if (selected.length === 0) {
      setError('Choose at least one past paper.')
      return
    }
    setBusy(true)
    try {
      setResult(await api.predictExam({ document_ids: selected }))
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-8">
      <header>
        <h1 className="text-2xl font-bold text-ink">Exam predictor</h1>
        <p className="mt-1 text-sm text-muted">
          Mark your past papers, and see which topics come back most often. Each topic shows its pages.
        </p>
      </header>

      {loadError && (
        <p className="alert-error" role="alert">
          {loadError}
        </p>
      )}

      <form className="card space-y-4" onSubmit={predict} aria-label="Choose past papers">
        <div>
          <h2 className="text-sm font-semibold text-ink">Past papers</h2>
          <p className="mt-1 text-xs text-muted">
            Pick the PDFs that are past papers or model papers for this subject.
          </p>
        </div>
        {loading ? (
          <p className="text-sm text-muted">Loading documents...</p>
        ) : documents.length === 0 ? (
          <p className="text-sm text-muted">No ready documents yet. Upload a past paper first.</p>
        ) : (
          <fieldset className="space-y-2">
            <legend className="sr-only">Choose past papers</legend>
            {documents.map((document) => (
              <label
                key={document.id}
                className="flex cursor-pointer items-center gap-2 rounded-xl border border-line px-3 py-2 text-sm text-ink"
              >
                <input
                  type="checkbox"
                  checked={selected.includes(document.id)}
                  onChange={() => toggle(document.id)}
                />
                <span className="truncate">{document.filename}</span>
                <span className="ml-auto text-xs text-muted">
                  {document.page_count} page{document.page_count === 1 ? '' : 's'}
                </span>
              </label>
            ))}
          </fieldset>
        )}
        {error && (
          <p className="alert-error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" className="btn-primary" disabled={busy || documents.length === 0}>
          {busy ? 'Checking past papers...' : 'Show topic hints'}
        </button>
      </form>

      {result && (
        <section className="space-y-4" aria-label="Topic hints">
          <p className="rounded-xl border border-warn/40 bg-warn/10 px-3 py-2 text-sm text-warn" role="note">
            {result.disclaimer}
          </p>
          {result.flags.includes('few_papers') && (
            <p className="text-xs text-muted">
              You chose one paper. Add more past papers to get stronger hints.
            </p>
          )}
          <p className="text-xs text-muted">
            Compared {result.paper_count} past paper{result.paper_count === 1 ? '' : 's'}:{' '}
            {result.papers.map((paper) => paper.filename).join(', ')}.
          </p>
          {result.items.length === 0 ? (
            <p className="text-sm text-muted">The chosen papers did not share enough repeated words.</p>
          ) : (
            <div className="grid gap-4 md:grid-cols-2">
              {result.items.map((item) => (
                <TopicCard key={item.topic} item={item} />
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  )
}
