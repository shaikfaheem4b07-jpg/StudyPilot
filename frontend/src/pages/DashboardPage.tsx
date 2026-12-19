import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { api, ApiError, fetchReady } from '../lib/api'
import { SkeletonCards, SkeletonText } from '../components/Skeleton'
import type { AiProfile, Mastery, Quiz, ReadyStatus, User } from '../lib/types'

export function DashboardPage() {
  const { user, refresh } = useAuth()
  const [profiles, setProfiles] = useState<AiProfile[]>([])
  const [quizzes, setQuizzes] = useState<Quiz[]>([])
  const [mastery, setMastery] = useState<Mastery | null>(null)
  const [dueCards, setDueCards] = useState(0)
  const [ready, setReady] = useState<ReadyStatus | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [displayName, setDisplayName] = useState(user?.display_name ?? '')
  const [saveMessage, setSaveMessage] = useState<string | null>(null)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  const load = useCallback(async () => {
    setLoadError(null)
    try {
      const [list, status, quizList, masteryResult, deckList] = await Promise.all([
        api.listProfiles(),
        fetchReady(),
        api.listQuizzes(),
        api.mastery(),
        api.listDecks(),
      ])
      setProfiles(list.items)
      setReady(status)
      setQuizzes(quizList.items)
      setMastery(masteryResult)
      setDueCards(deckList.items.reduce((total, deck) => total + deck.due_count, 0))
    } catch (err) {
      setLoadError(err instanceof ApiError ? err.message : 'Could not load your dashboard.')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    setDisplayName(user?.display_name ?? '')
  }, [user])

  async function saveProfile(event: FormEvent) {
    event.preventDefault()
    setSaveError(null)
    setSaveMessage(null)
    setSaving(true)
    try {
      const updated: User = await api.updateDisplayName(displayName)
      await refresh()
      setDisplayName(updated.display_name ?? '')
      setSaveMessage('Display name saved.')
    } catch (err) {
      setSaveError(err instanceof ApiError ? err.message : 'Could not save your profile.')
    } finally {
      setSaving(false)
    }
  }

  const hasChatDefault = profiles.some((p) => p.is_default && p.owner_scope === 'user' && p.chat_model)
  const hasAnyProvider = profiles.some((p) => p.chat_model)
  const attemptTotal = quizzes.reduce((total, quiz) => total + quiz.stats.attempts, 0)
  const scored = quizzes
    .map((quiz) => quiz.stats.best_percent)
    .filter((value): value is number => value !== null)
  const quizAverage = scored.length > 0 ? Math.round(scored.reduce((a, b) => a + b, 0) / scored.length) : null
  const weakTopics =
    mastery?.items.filter(
      (item) => item.mastery_percent !== null && item.mastery_percent < mastery.threshold,
    ) ?? []

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-bold text-ink">Dashboard</h1>
        <p className="mt-1 text-sm text-muted">
          Welcome{user?.display_name ? `, ${user.display_name}` : ''}. This page uses your real account from the
          StudyPilot backend.
        </p>
      </header>

      {loadError && (
        <div className="alert-error" role="alert">
          {loadError}
        </div>
      )}

      {loading ? (
        <div role="status" aria-live="polite" aria-label="Loading dashboard">
          <span className="sr-only">Loading...</span>
          <SkeletonCards count={5} />
        </div>
      ) : (
        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-label="Account summary">
        <div className="card">
          <p className="text-xs uppercase tracking-wide text-muted">Account</p>
          <p className="mt-2 truncate text-sm font-semibold text-ink">{user?.email}</p>
          <p className="mt-1 text-xs text-muted">
            Member since {user ? new Date(user.created_at).toLocaleDateString() : '-'}
          </p>
        </div>
        <div className="card">
          <p className="text-xs uppercase tracking-wide text-muted">AI provider profiles</p>
          <p className="mt-2 text-2xl font-bold text-ink">{profiles.length}</p>
          <Link to="/ai-providers" className="mt-1 inline-block text-xs font-medium text-cyan hover:underline">
            Manage AI providers
          </Link>
        </div>
        <div className="card">
          <p className="text-xs uppercase tracking-wide text-muted">Quiz average</p>
          <p className="mt-2 text-2xl font-bold text-ink">
            {quizAverage !== null ? `${quizAverage}%` : '-'}
          </p>
          <p className="mt-1 text-xs text-muted">
            Best score per quiz; {attemptTotal} attempt{attemptTotal === 1 ? '' : 's'} saved.{' '}
            <Link to="/quizzes" className="font-medium text-cyan hover:underline">
              Open quizzes
            </Link>
          </p>
        </div>
        <div className="card">
          <p className="text-xs uppercase tracking-wide text-muted">Cards due today</p>
          <p className="mt-2 text-2xl font-bold text-ink">{dueCards}</p>
          <p className="mt-1 text-xs text-muted">
            <Link to="/flashcards" className="font-medium text-cyan hover:underline">
              Review flashcards
            </Link>
          </p>
        </div>
        <div className="card">
          <p className="text-xs uppercase tracking-wide text-muted">Chat mode</p>
          <p className="mt-2 text-sm font-semibold text-ink">
            {hasChatDefault ? 'Your default AI provider' : hasAnyProvider ? 'No default chat profile set' : 'Extractive mode'}
          </p>
          <p className="mt-1 text-xs text-muted">
            {hasChatDefault
              ? 'Answers use your default profile when you chat.'
              : 'Without a provider, answers quote sentences from your documents. Keys are never stored in this browser.'}
          </p>
        </div>
      </section>
      )}

      <section className="card" aria-label="Weak topics">
        <h2 className="text-lg font-semibold text-ink">Weak topics</h2>
        <p className="mt-1 text-xs text-muted">
          Mastery compares correct quiz answers with reviews rated Hard, Good or Easy. Below{' '}
          {mastery?.threshold ?? 60}% counts as weak.
        </p>
        {loading ? (
          <SkeletonText className="mt-4" lines={3} />
        ) : mastery === null ? (
          <p className="mt-3 text-sm text-muted">Loading mastery...</p>
        ) : weakTopics.length === 0 ? (
          <p className="mt-3 text-sm text-muted">
            No weak topics yet. Take a quiz or review cards to collect evidence.
          </p>
        ) : (
          <ul className="mt-3 space-y-2">
            {weakTopics.map((item) => (
              <li
                key={item.subject_id ?? 'none'}
                className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-surface px-3 py-2"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-ink">{item.subject_name}</p>
                  <p className="text-xs text-muted">
                    Quiz {item.quiz_correct}/{item.quiz_total} - good reviews{' '}
                    {item.review_successes}/{item.reviews} - {item.cards_due} cards due
                  </p>
                </div>
                <span className="badge border-warn/40 text-warn">
                  {item.mastery_percent}%
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="card" aria-label="Backend status">
        <h2 className="text-lg font-semibold text-ink">Backend status</h2>
        {ready === null ? (
          <p className="mt-2 text-sm text-muted">Checking the backend...</p>
        ) : (
          <dl className="mt-3 grid gap-2 text-sm sm:grid-cols-2">
            <div className="flex justify-between gap-3 rounded-xl bg-surface px-3 py-2">
              <dt className="text-muted">Service</dt>
              <dd className="font-medium text-ink">{ready.status}</dd>
            </div>
            <div className="flex justify-between gap-3 rounded-xl bg-surface px-3 py-2">
              <dt className="text-muted">Database</dt>
              <dd className="font-medium text-ink">{ready.database ?? 'unknown'}</dd>
            </div>
            <div className="flex justify-between gap-3 rounded-xl bg-surface px-3 py-2">
              <dt className="text-muted">Storage</dt>
              <dd className="font-medium text-ink">{ready.storage ?? 'unknown'}</dd>
            </div>
            <div className="flex justify-between gap-3 rounded-xl bg-surface px-3 py-2">
              <dt className="text-muted">pgvector</dt>
              <dd className="font-medium text-ink">{ready.pgvector ? 'active' : 'off'}</dd>
            </div>
          </dl>
        )}
      </section>

      <section className="card" aria-label="Account settings">
        <h2 className="text-lg font-semibold text-ink">Account settings</h2>
        <form className="mt-3 flex flex-col gap-3 sm:flex-row sm:items-end" onSubmit={saveProfile}>
          <div className="flex-1">
            <label className="label" htmlFor="display-name">
              Display name
            </label>
            <input
              id="display-name"
              className="input"
              value={displayName}
              maxLength={80}
              onChange={(e) => setDisplayName(e.target.value)}
              required
            />
          </div>
          <button type="submit" className="btn-primary" disabled={saving}>
            {saving ? 'Saving...' : 'Save name'}
          </button>
        </form>
        {saveMessage && (
          <p className="alert-success mt-3" role="status">
            {saveMessage}
          </p>
        )}
        {saveError && (
          <p className="alert-error mt-3" role="alert">
            {saveError}
          </p>
        )}
      </section>
    </div>
  )
}
