import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../auth/AuthContext'
import { api, ApiError, fetchReady } from '../lib/api'
import type { AiProfile, Quiz, ReadyStatus, User } from '../lib/types'

export function DashboardPage() {
  const { user, refresh } = useAuth()
  const [profiles, setProfiles] = useState<AiProfile[]>([])
  const [quizzes, setQuizzes] = useState<Quiz[]>([])
  const [ready, setReady] = useState<ReadyStatus | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [displayName, setDisplayName] = useState(user?.display_name ?? '')
  const [saveMessage, setSaveMessage] = useState<string | null>(null)
  const [saveError, setSaveError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  const load = useCallback(async () => {
    setLoadError(null)
    try {
      const [list, status, quizList] = await Promise.all([
        api.listProfiles(),
        fetchReady(),
        api.listQuizzes(),
      ])
      setProfiles(list.items)
      setReady(status)
      setQuizzes(quizList.items)
    } catch (err) {
      setLoadError(err instanceof ApiError ? err.message : 'Could not load your dashboard.')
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

  return (
    <div className="space-y-6">
      <header>
        <h1 className="text-2xl font-bold text-white">Dashboard</h1>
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

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-label="Account summary">
        <div className="card">
          <p className="text-xs uppercase tracking-wide text-muted">Account</p>
          <p className="mt-2 truncate text-sm font-semibold text-white">{user?.email}</p>
          <p className="mt-1 text-xs text-muted">
            Member since {user ? new Date(user.created_at).toLocaleDateString() : '-'}
          </p>
        </div>
        <div className="card">
          <p className="text-xs uppercase tracking-wide text-muted">AI provider profiles</p>
          <p className="mt-2 text-2xl font-bold text-white">{profiles.length}</p>
          <Link to="/ai-providers" className="mt-1 inline-block text-xs font-medium text-cyan hover:underline">
            Manage AI providers
          </Link>
        </div>
        <div className="card">
          <p className="text-xs uppercase tracking-wide text-muted">Quiz average</p>
          <p className="mt-2 text-2xl font-bold text-white">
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
          <p className="text-xs uppercase tracking-wide text-muted">Chat mode</p>
          <p className="mt-2 text-sm font-semibold text-white">
            {hasChatDefault ? 'Your default AI provider' : hasAnyProvider ? 'No default chat profile set' : 'Extractive mode'}
          </p>
          <p className="mt-1 text-xs text-muted">
            {hasChatDefault
              ? 'Answers use your default profile when you chat.'
              : 'Without a provider, answers quote sentences from your documents. Keys are never stored in this browser.'}
          </p>
        </div>
      </section>

      <section className="card" aria-label="Backend status">
        <h2 className="text-lg font-semibold text-white">Backend status</h2>
        {ready === null ? (
          <p className="mt-2 text-sm text-muted">Checking the backend...</p>
        ) : (
          <dl className="mt-3 grid gap-2 text-sm sm:grid-cols-2">
            <div className="flex justify-between gap-3 rounded-xl bg-surface px-3 py-2">
              <dt className="text-muted">Service</dt>
              <dd className="font-medium text-white">{ready.status}</dd>
            </div>
            <div className="flex justify-between gap-3 rounded-xl bg-surface px-3 py-2">
              <dt className="text-muted">Database</dt>
              <dd className="font-medium text-white">{ready.database ?? 'unknown'}</dd>
            </div>
            <div className="flex justify-between gap-3 rounded-xl bg-surface px-3 py-2">
              <dt className="text-muted">Storage</dt>
              <dd className="font-medium text-white">{ready.storage ?? 'unknown'}</dd>
            </div>
            <div className="flex justify-between gap-3 rounded-xl bg-surface px-3 py-2">
              <dt className="text-muted">pgvector</dt>
              <dd className="font-medium text-white">{ready.pgvector ? 'active' : 'off'}</dd>
            </div>
          </dl>
        )}
      </section>

      <section className="card" aria-label="Account settings">
        <h2 className="text-lg font-semibold text-white">Account settings</h2>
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
