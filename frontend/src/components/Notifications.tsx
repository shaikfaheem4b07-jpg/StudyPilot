import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError } from '../lib/api'
import { Skeleton } from './Skeleton'

interface Notice {
  id: string
  title: string
  detail: string
  href: string
}

/**
 * The notification centre lists only facts the API returns: due flashcards and
 * weak topics. It does not invent events or keep a read/unread history.
 */
export function Notifications() {
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notices, setNotices] = useState<Notice[]>([])
  const wrapperRef = useRef<HTMLDivElement>(null)

  const load = useCallback(async () => {
    setError(null)
    try {
      const [decks, mastery] = await Promise.all([api.listDecks(), api.mastery()])
      const due = decks.items.reduce((total, deck) => total + deck.due_count, 0)
      const weak = mastery.items.filter(
        (item) => item.mastery_percent !== null && item.mastery_percent < mastery.threshold,
      )
      const next: Notice[] = []
      if (due > 0) {
        next.push({
          id: 'due',
          title: `${due} flashcard${due === 1 ? '' : 's'} due for review`,
          detail: 'The review queue is ready.',
          href: '/flashcards',
        })
      }
      for (const item of weak) {
        next.push({
          id: `weak-${item.subject_id ?? 'none'}`,
          title: `${item.subject_name} mastery is ${item.mastery_percent}%`,
          detail: `Below ${mastery.threshold}%. Take a quiz or review cards.`,
          href: '/',
        })
      }
      setNotices(next)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not load notifications.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    if (!open) {
      return
    }
    function onPointerDown(event: MouseEvent) {
      if (wrapperRef.current && !wrapperRef.current.contains(event.target as Node)) {
        setOpen(false)
      }
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onPointerDown)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [open])

  const count = notices.length

  return (
    <div className="relative" ref={wrapperRef}>
      <button
        type="button"
        className="btn-ghost btn-small relative"
        aria-label={count > 0 ? `Notifications (${count})` : 'Notifications'}
        aria-expanded={open}
        aria-haspopup="dialog"
        onClick={() => {
          setOpen((value) => !value)
          if (!open) {
            void load()
          }
        }}
      >
        <svg viewBox="0 0 24 24" className="h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <path d="M18 8a6 6 0 1 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9" strokeLinecap="round" strokeLinejoin="round" />
          <path d="M10 21a2 2 0 0 0 4 0" strokeLinecap="round" />
        </svg>
        <span className="sr-only">Notifications</span>
        {count > 0 && (
          <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-primary px-1 text-[10px] font-bold text-white">
            {count}
          </span>
        )}
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="Notification centre"
          className="absolute right-0 z-40 mt-2 w-80 max-w-[calc(100vw-2rem)] rounded-2xl border border-line bg-card p-3 shadow-2xl"
        >
          <p className="px-1 pb-2 text-xs font-semibold uppercase tracking-wide text-muted">Notifications</p>
          {loading ? (
            <div className="space-y-2 px-1 py-2" role="status" aria-label="Loading notifications">
              <span className="sr-only">Loading notifications...</span>
              <Skeleton className="h-4 w-3/4" />
              <Skeleton className="h-4 w-1/2" />
            </div>
          ) : error ? (
            <p className="px-1 py-2 text-sm text-err" role="alert">
              {error}
            </p>
          ) : notices.length === 0 ? (
            <p className="px-1 py-2 text-sm text-muted">You have no notifications.</p>
          ) : (
            <ul className="space-y-1">
              {notices.map((notice) => (
                <li key={notice.id}>
                  <button
                    type="button"
                    className="w-full rounded-xl px-2 py-2 text-left hover:bg-hover"
                    onClick={() => {
                      setOpen(false)
                      navigate(notice.href)
                    }}
                  >
                    <span className="block text-sm font-medium text-ink">{notice.title}</span>
                    <span className="block text-xs text-muted">{notice.detail}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <p className="mt-2 border-t border-line px-1 pt-2 text-[11px] text-muted">
            Built from your cards and mastery data.
          </p>
        </div>
      )}
    </div>
  )
}
