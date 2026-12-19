import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, ApiError } from '../lib/api'
import type { Subject } from '../lib/types'

function errorMessage(err: unknown): string {
  return err instanceof ApiError ? `${err.message} (${err.code})` : 'The request failed. Try again.'
}

export function SubjectsPage() {
  const [subjects, setSubjects] = useState<Subject[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [formError, setFormError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  const [editingId, setEditingId] = useState<string | null>(null)
  const [editName, setEditName] = useState('')
  const [editError, setEditError] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)

  const load = useCallback(async () => {
    setLoading(true)
    setLoadError(null)
    try {
      const list = await api.listSubjects()
      setSubjects(list.items)
    } catch (err) {
      setLoadError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  async function handleCreate(event: FormEvent) {
    event.preventDefault()
    setFormError(null)
    const cleanName = name.trim()
    if (!cleanName) {
      setFormError('Enter a subject name.')
      return
    }
    setSaving(true)
    try {
      await api.createSubject(cleanName, description.trim() || null)
      setName('')
      setDescription('')
      await load()
    } catch (err) {
      setFormError(errorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  function startEdit(subject: Subject) {
    setEditingId(subject.id)
    setEditName(subject.name)
    setEditError(null)
  }

  async function saveEdit(subject: Subject) {
    const cleanName = editName.trim()
    if (!cleanName) {
      setEditError('The subject name cannot be empty.')
      return
    }
    setBusyId(subject.id)
    setEditError(null)
    try {
      await api.updateSubject(subject.id, { name: cleanName })
      setEditingId(null)
      await load()
    } catch (err) {
      setEditError(errorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  async function removeSubject(subject: Subject) {
    if (!window.confirm(`Delete the subject "${subject.name}"? Documents stay, but lose the subject link.`)) {
      return
    }
    setBusyId(subject.id)
    setLoadError(null)
    try {
      await api.deleteSubject(subject.id)
      await load()
    } catch (err) {
      setLoadError(errorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="space-y-8">
      <header>
        <h1 className="text-2xl font-bold text-white">Subjects</h1>
        <p className="mt-1 text-sm text-muted">
          Group your documents by course or topic. Every subject is private to your account.
        </p>
      </header>

      {loadError && (
        <div className="alert-error" role="alert">
          {loadError}
        </div>
      )}

      <section className="card" aria-label="Add subject">
        <h2 className="text-lg font-semibold text-white">Add a subject</h2>
        <form className="mt-4 grid gap-4 sm:grid-cols-2" onSubmit={handleCreate} noValidate>
          {formError && (
            <div className="alert-error sm:col-span-2" role="alert">
              {formError}
            </div>
          )}
          <div>
            <label className="label" htmlFor="subject-name">
              Name
            </label>
            <input
              id="subject-name"
              className="input"
              placeholder="Linear algebra"
              maxLength={120}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div>
            <label className="label" htmlFor="subject-description">
              Description (optional)
            </label>
            <input
              id="subject-description"
              className="input"
              placeholder="Lectures 1 to 6"
              maxLength={2000}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </div>
          <div className="sm:col-span-2">
            <button type="submit" className="btn-primary" disabled={saving}>
              {saving ? 'Saving...' : 'Add subject'}
            </button>
          </div>
        </form>
      </section>

      <section aria-label="Saved subjects" className="space-y-4">
        <h2 className="text-lg font-semibold text-white">Your subjects</h2>
        {loading ? (
          <p className="text-sm text-muted">Loading subjects...</p>
        ) : subjects.length === 0 ? (
          <div className="card">
            <p className="text-sm text-muted">No subjects yet. Add one above.</p>
          </div>
        ) : (
          <ul className="space-y-3">
            {subjects.map((subject) => (
              <li key={subject.id} className="card" aria-label={subject.name}>
                {editingId === subject.id ? (
                  <div className="space-y-3">
                    {editError && (
                      <div className="alert-error" role="alert">
                        {editError}
                      </div>
                    )}
                    <div>
                      <label className="label" htmlFor={`subject-edit-${subject.id}`}>
                        Subject name
                      </label>
                      <input
                        id={`subject-edit-${subject.id}`}
                        className="input"
                        value={editName}
                        maxLength={120}
                        onChange={(e) => setEditName(e.target.value)}
                      />
                    </div>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        className="btn-primary btn-small"
                        onClick={() => void saveEdit(subject)}
                        disabled={busyId === subject.id}
                      >
                        {busyId === subject.id ? 'Saving...' : 'Save'}
                      </button>
                      <button
                        type="button"
                        className="btn-secondary btn-small"
                        onClick={() => setEditingId(null)}
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                ) : (
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <h3 className="truncate text-base font-semibold text-white">{subject.name}</h3>
                      {subject.description && (
                        <p className="mt-1 text-sm text-slate-300">{subject.description}</p>
                      )}
                      <p className="mt-1 text-xs text-muted">
                        Created {new Date(subject.created_at).toLocaleDateString()}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        className="btn-secondary btn-small"
                        aria-label={`Rename ${subject.name}`}
                        onClick={() => startEdit(subject)}
                      >
                        Rename
                      </button>
                      <button
                        type="button"
                        className="btn-danger btn-small"
                        aria-label={`Delete ${subject.name}`}
                        onClick={() => void removeSubject(subject)}
                        disabled={busyId === subject.id}
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  )
}
