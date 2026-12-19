import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, ApiError } from '../lib/api'
import type { StudyDocument, Subject, SummaryResult } from '../lib/types'

const PENDING_STATUSES = new Set(['queued', 'processing'])

function errorMessage(err: unknown): string {
  return err instanceof ApiError ? `${err.message} (${err.code})` : 'The request failed. Try again.'
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function StatusBadge({ status }: { status: string }) {
  const tone =
    status === 'ready'
      ? 'border-emerald-500/40 text-emerald-200'
      : status === 'failed'
        ? 'border-rose-500/40 text-rose-200'
        : 'border-amber-500/40 text-amber-200'
  return <span className={`badge ${tone}`}>{status}</span>
}

export function DocumentsPage() {
  const [documents, setDocuments] = useState<StudyDocument[]>([])
  const [subjects, setSubjects] = useState<Subject[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [file, setFile] = useState<File | null>(null)
  const [subjectId, setSubjectId] = useState('')
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [uploadMessage, setUploadMessage] = useState<string | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)

  const [busyId, setBusyId] = useState<string | null>(null)
  const [rowError, setRowError] = useState<string | null>(null)
  const [summary, setSummary] = useState<SummaryResult | null>(null)
  const [summaryError, setSummaryError] = useState<string | null>(null)

  const loadDocuments = useCallback(async () => {
    try {
      const list = await api.listDocuments()
      setDocuments(list.items)
    } catch (err) {
      setLoadError(errorMessage(err))
    }
  }, [])

  const load = useCallback(async () => {
    setLoading(true)
    setLoadError(null)
    try {
      const [subjectsResult] = await Promise.allSettled([api.listSubjects(), loadDocuments()])
      if (subjectsResult.status === 'fulfilled') {
        setSubjects(subjectsResult.value.items)
      }
    } finally {
      setLoading(false)
    }
  }, [loadDocuments])

  useEffect(() => {
    void load()
  }, [load])

  // Poll while the backend processes an upload.
  const hasPending = documents.some((document) => PENDING_STATUSES.has(document.status))
  useEffect(() => {
    if (!hasPending) {
      return
    }
    const timer = window.setInterval(() => {
      void loadDocuments()
    }, 3000)
    return () => window.clearInterval(timer)
  }, [hasPending, loadDocuments])

  async function handleUpload(event: FormEvent) {
    event.preventDefault()
    setUploadError(null)
    setUploadMessage(null)
    if (!file) {
      setUploadError('Choose a PDF file first.')
      return
    }
    setUploading(true)
    try {
      const document = await api.uploadDocument(file, subjectId || null)
      setUploadMessage(`Uploaded "${document.filename}". The server is processing it.`)
      setFile(null)
      if (fileInput.current) {
        fileInput.current.value = ''
      }
      await loadDocuments()
    } catch (err) {
      setUploadError(errorMessage(err))
    } finally {
      setUploading(false)
    }
  }

  async function rename(document: StudyDocument) {
    const next = window.prompt('New document name', document.filename)
    if (next === null) {
      return
    }
    const clean = next.trim()
    if (!clean) {
      setRowError('The document name cannot be empty.')
      return
    }
    setBusyId(document.id)
    setRowError(null)
    try {
      await api.renameDocument(document.id, clean)
      await loadDocuments()
    } catch (err) {
      setRowError(errorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  async function remove(document: StudyDocument) {
    if (!window.confirm(`Delete "${document.filename}" and its extracted text?`)) {
      return
    }
    setBusyId(document.id)
    setRowError(null)
    try {
      await api.deleteDocument(document.id)
      if (summary?.document_id === document.id) {
        setSummary(null)
      }
      await loadDocuments()
    } catch (err) {
      setRowError(errorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  async function reprocess(document: StudyDocument) {
    setBusyId(document.id)
    setRowError(null)
    try {
      await api.reprocessDocument(document.id)
      await loadDocuments()
    } catch (err) {
      setRowError(errorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  async function showSummary(document: StudyDocument) {
    setBusyId(document.id)
    setRowError(null)
    setSummaryError(null)
    try {
      const result = await api.documentSummary(document.id)
      setSummary(result)
    } catch (err) {
      setSummaryError(errorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-white">Documents</h1>
          <p className="mt-1 text-sm text-muted">
            Upload PDFs, wait for processing, then ask questions in{' '}
            <Link to="/chat" className="font-medium text-cyan hover:underline">
              Chat
            </Link>
            .
          </p>
        </div>
      </header>

      {loadError && (
        <div className="alert-error" role="alert">
          {loadError}
        </div>
      )}

      <section className="card" aria-label="Upload document">
        <h2 className="text-lg font-semibold text-white">Upload a PDF</h2>
        <form className="mt-4 grid gap-4 sm:grid-cols-2" onSubmit={handleUpload} noValidate>
          {uploadError && (
            <div className="alert-error sm:col-span-2" role="alert">
              {uploadError}
            </div>
          )}
          {uploadMessage && (
            <div className="alert-success sm:col-span-2" role="status">
              {uploadMessage}
            </div>
          )}
          <div>
            <label className="label" htmlFor="document-file">
              PDF file
            </label>
            <input
              id="document-file"
              ref={fileInput}
              className="input"
              type="file"
              accept="application/pdf,.pdf"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
            <p className="mt-1 text-xs text-muted">
              Text PDFs only. Scanned pages fail with a clear message.
            </p>
          </div>
          <div>
            <label className="label" htmlFor="document-subject">
              Subject (optional)
            </label>
            <select
              id="document-subject"
              className="input"
              value={subjectId}
              onChange={(e) => setSubjectId(e.target.value)}
            >
              <option value="">No subject</option>
              {subjects.map((subject) => (
                <option key={subject.id} value={subject.id}>
                  {subject.name}
                </option>
              ))}
            </select>
          </div>
          <div className="sm:col-span-2">
            <button type="submit" className="btn-primary" disabled={uploading}>
              {uploading ? 'Uploading...' : 'Upload PDF'}
            </button>
          </div>
        </form>
      </section>

      {summaryError && (
        <div className="alert-error" role="alert">
          {summaryError}
        </div>
      )}

      {summary && (
        <section className="card" aria-label="Document summary">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h2 className="text-lg font-semibold text-white">Summary: {summary.filename}</h2>
              <p className="mt-1 text-xs text-muted">{summary.note}</p>
            </div>
            <button type="button" className="btn-secondary btn-small" onClick={() => setSummary(null)}>
              Close
            </button>
          </div>
          {summary.sentences.length === 0 ? (
            <p className="mt-3 text-sm text-muted">No summary sentences could be extracted.</p>
          ) : (
            <ol className="mt-3 space-y-2 text-sm text-slate-200">
              {summary.sentences.map((sentence) => (
                <li key={sentence.marker} className="flex gap-2">
                  <span className="badge font-mono text-violet-200">{sentence.marker}</span>
                  <span>
                    {sentence.text} <span className="text-xs text-muted">(page {sentence.page})</span>
                  </span>
                </li>
              ))}
            </ol>
          )}
        </section>
      )}

      <section aria-label="Your documents" className="space-y-4">
        <h2 className="text-lg font-semibold text-white">Your documents</h2>
        {rowError && (
          <div className="alert-error" role="alert">
            {rowError}
          </div>
        )}
        {loading ? (
          <p className="text-sm text-muted">Loading documents...</p>
        ) : documents.length === 0 ? (
          <div className="card">
            <p className="text-sm text-muted">No documents yet.</p>
          </div>
        ) : (
          <ul className="space-y-3">
            {documents.map((document) => (
              <li key={document.id} className="card" aria-label={document.filename}>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="truncate text-base font-semibold text-white">{document.filename}</h3>
                      <StatusBadge status={document.status} />
                    </div>
                    <p className="mt-1 text-xs text-muted">
                      {formatBytes(document.size_bytes)}
                      {document.page_count ? ` - ${document.page_count} pages` : ''}
                      {document.embedding_model ? ` - ${document.embedding_model}` : ''}
                    </p>
                    {document.status === 'failed' && (
                      <p className="alert-error mt-2">
                        {document.failure_message || 'Processing failed.'}
                        {document.failure_code ? ` (${document.failure_code})` : ''}
                      </p>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      className="btn-secondary btn-small"
                      aria-label={`Summary ${document.filename}`}
                      onClick={() => void showSummary(document)}
                      disabled={busyId === document.id || document.status !== 'ready'}
                    >
                      Summary
                    </button>
                    <button
                      type="button"
                      className="btn-secondary btn-small"
                      aria-label={`Rename ${document.filename}`}
                      onClick={() => void rename(document)}
                      disabled={busyId === document.id}
                    >
                      Rename
                    </button>
                    <button
                      type="button"
                      className="btn-secondary btn-small"
                      aria-label={`Reprocess ${document.filename}`}
                      onClick={() => void reprocess(document)}
                      disabled={busyId === document.id}
                    >
                      Reprocess
                    </button>
                    <button
                      type="button"
                      className="btn-danger btn-small"
                      aria-label={`Delete ${document.filename}`}
                      onClick={() => void remove(document)}
                      disabled={busyId === document.id}
                    >
                      Delete
                    </button>
                  </div>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
