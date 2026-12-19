import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { api, ApiError } from '../lib/api'
import type { AdapterInfo, AiModelsResult, AiProfile, AiTestPart, AiTestResult } from '../lib/types'

const DIMENSIONS = [384, 768, 1024, 1536, 3072]

interface CardResult {
  test?: AiTestResult
  models?: AiModelsResult
  error?: string
  busy?: boolean
}

function errorMessage(err: unknown): string {
  return err instanceof ApiError ? `${err.message} (${err.code})` : 'The request failed. Try again.'
}

function PartLine({ title, part }: { title: string; part: AiTestPart }) {
  if (part.ok) {
    const caps = part.capabilities
      ? Object.entries(part.capabilities)
          .filter(([, value]) => value === true)
          .map(([key]) => key.replace('_', ' '))
      : []
    return (
      <p className="text-emerald-200">
        {title}: OK
        {part.model ? ` - ${part.model}` : ''}
        {part.latency_ms !== null ? ` - ${part.latency_ms} ms` : ''}
        {part.dim ? ` - ${part.dim} dimensions` : ''}
        {caps.length > 0 ? ` - ${caps.join(', ')}` : ''}
      </p>
    )
  }
  return (
    <p className="text-rose-200" role="alert">
      {title}: Failed - {part.error?.message ?? 'Unknown provider error'}
      {part.error?.code ? ` (${part.error.code})` : ''}
    </p>
  )
}

function TestResultPanel({ result }: { result: AiTestResult }) {
  return (
    <div className="mt-3 space-y-1 rounded-xl bg-surface p-3 text-sm" role="status">
      {result.chat && <PartLine title="Chat" part={result.chat} />}
      {result.embedding && <PartLine title="Embedding" part={result.embedding} />}
      <p className="pt-1 text-xs text-muted">
        {result.key_last4 ? `Tested key ending ${result.key_last4}.` : 'No API key stored for this profile.'}
      </p>
    </div>
  )
}

function ModelsPanel({ result }: { result: AiModelsResult }) {
  return (
    <div className="mt-3 rounded-xl bg-surface p-3 text-sm" role="status">
      {result.supported ? (
        <div className="flex flex-wrap gap-2">
          {result.models.length === 0 ? (
            <span className="text-muted">The provider returned an empty model list.</span>
          ) : (
            result.models.map((model) => (
              <span key={model} className="badge font-mono">
                {model}
              </span>
            ))
          )}
        </div>
      ) : (
        <p className="text-muted">{result.message ?? 'This provider has no model list. Type the model name.'}</p>
      )}
    </div>
  )
}

export function AiProvidersPage() {
  const [adapters, setAdapters] = useState<AdapterInfo[]>([])
  const [profiles, setProfiles] = useState<AiProfile[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [adapterName, setAdapterName] = useState('openai_compatible')
  const [label, setLabel] = useState('')
  const [baseUrl, setBaseUrl] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [chatModel, setChatModel] = useState('')
  const [embeddingModel, setEmbeddingModel] = useState('')
  const [embeddingDim, setEmbeddingDim] = useState('')
  const [isDefault, setIsDefault] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [formMessage, setFormMessage] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  const [results, setResults] = useState<Record<string, CardResult>>({})
  const [listError, setListError] = useState<string | null>(null)

  const adapter = useMemo(() => adapters.find((item) => item.name === adapterName), [adapters, adapterName])

  const loadProfiles = useCallback(async () => {
    const list = await api.listProfiles()
    setProfiles(list.items)
  }, [])

  const loadAll = useCallback(async () => {
    setLoading(true)
    setLoadError(null)
    setListError(null)
    try {
      const [adapterResult, profilesResult] = await Promise.allSettled([api.adapters(), api.listProfiles()])
      if (adapterResult.status === 'fulfilled') {
        const adapterList = adapterResult.value
        setAdapters(adapterList)
        if (adapterList.length > 0 && !adapterList.some((item) => item.name === 'openai_compatible')) {
          setAdapterName(adapterList[0].name)
        }
      } else {
        setLoadError(errorMessage(adapterResult.reason))
      }
      if (profilesResult.status === 'fulfilled') {
        setProfiles(profilesResult.value.items)
      } else {
        setListError(errorMessage(profilesResult.reason))
      }
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  function resetForm() {
    setLabel('')
    setBaseUrl('')
    setApiKey('')
    setChatModel('')
    setEmbeddingModel('')
    setEmbeddingDim('')
    setIsDefault(false)
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault()
    setFormError(null)
    setFormMessage(null)
    if (!adapter) {
      setFormError('Choose an adapter.')
      return
    }
    const cleanLabel = label.trim()
    const cleanBase = baseUrl.trim()
    const cleanChat = chatModel.trim()
    const cleanEmbedding = embeddingModel.trim()
    const cleanKey = apiKey.trim()

    if (!cleanLabel) {
      setFormError('Enter a label for this profile.')
      return
    }
    if (adapter.requires_base_url && !cleanBase) {
      setFormError('This adapter needs a base URL.')
      return
    }
    if (!cleanChat && !cleanEmbedding) {
      setFormError('Add a chat model or an embedding model.')
      return
    }
    if (adapter.key_required && !cleanKey) {
      setFormError('This adapter needs an API key.')
      return
    }
    if (cleanKey && cleanKey.length < 8) {
      setFormError('The API key is too short.')
      return
    }

    setSaving(true)
    try {
      await api.createProfile({
        label: cleanLabel,
        adapter: adapter.name,
        base_url: cleanBase || null,
        chat_model: cleanChat || null,
        embedding_model: cleanEmbedding || null,
        embedding_dim: cleanEmbedding && embeddingDim ? Number(embeddingDim) : null,
        api_key: adapter.uses_key && cleanKey ? cleanKey : null,
        is_default: isDefault,
      })
      resetForm()
      setFormMessage('Profile saved. The API key is encrypted on the server and will never be shown again.')
      await loadProfiles()
    } catch (err) {
      setFormError(errorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  function patchResult(id: string, patch: Partial<CardResult>) {
    setResults((prev) => ({ ...prev, [id]: { ...prev[id], ...patch } }))
  }

  async function runTest(profile: AiProfile) {
    patchResult(profile.id, { busy: true, error: undefined })
    try {
      const result = await api.testProfile(profile.id)
      patchResult(profile.id, { test: result, busy: false })
    } catch (err) {
      patchResult(profile.id, { error: errorMessage(err), busy: false })
    }
  }

  async function loadModels(profile: AiProfile) {
    patchResult(profile.id, { busy: true, error: undefined })
    try {
      const result = await api.profileModels(profile.id)
      patchResult(profile.id, { models: result, busy: false })
    } catch (err) {
      patchResult(profile.id, { error: errorMessage(err), busy: false })
    }
  }

  async function toggleDefault(profile: AiProfile) {
    setListError(null)
    try {
      await api.updateProfile(profile.id, { is_default: !profile.is_default })
      await loadProfiles()
    } catch (err) {
      setListError(errorMessage(err))
    }
  }

  async function removeProfile(profile: AiProfile) {
    if (!window.confirm(`Delete the AI profile "${profile.label}"?`)) {
      return
    }
    setListError(null)
    try {
      await api.deleteProfile(profile.id)
      await loadProfiles()
    } catch (err) {
      setListError(errorMessage(err))
    }
  }

  return (
    <div className="space-y-8">
      <header>
        <h1 className="text-2xl font-bold text-white">AI providers</h1>
        <p className="mt-1 text-sm text-muted">
          Add your own AI provider profiles. Keys are sent once to the backend, encrypted there, and never stored in
          this browser.
        </p>
      </header>

      {loadError && (
        <div className="alert-error" role="alert">
          {loadError}
        </div>
      )}

      <section className="card" aria-label="Add provider profile">
        <h2 className="text-lg font-semibold text-white">Add a provider profile</h2>
        {loading && adapters.length === 0 ? (
          <p className="mt-2 text-sm text-muted">Loading adapters...</p>
        ) : (
          <form className="mt-4 grid gap-4 sm:grid-cols-2" onSubmit={handleSubmit} noValidate>
            <div className="sm:col-span-2">
              {formError && (
                <div className="alert-error mb-3" role="alert">
                  {formError}
                </div>
              )}
              {formMessage && (
                <div className="alert-success" role="status">
                  {formMessage}
                </div>
              )}
            </div>

            <div>
              <label className="label" htmlFor="profile-label">
                Label
              </label>
              <input
                id="profile-label"
                className="input"
                placeholder="My OpenRouter account"
                value={label}
                maxLength={80}
                onChange={(e) => setLabel(e.target.value)}
              />
            </div>

            <div>
              <label className="label" htmlFor="profile-adapter">
                Adapter
              </label>
              <select
                id="profile-adapter"
                className="input"
                value={adapterName}
                onChange={(e) => {
                  setAdapterName(e.target.value)
                  setFormError(null)
                }}
              >
                {adapters.map((item) => (
                  <option key={item.name} value={item.name}>
                    {item.label}
                  </option>
                ))}
              </select>
            </div>

            {adapter && (
              <div className="sm:col-span-2">
                <label className="label" htmlFor="profile-base-url">
                  Base URL{adapter.requires_base_url ? '' : ' (optional)'}
                </label>
                <input
                  id="profile-base-url"
                  className="input"
                  placeholder={adapter.default_base_url || 'https://api.example.com/v1'}
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                />
                {adapter.presets.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-2">
                    {adapter.presets.map((preset) => (
                      <button
                        key={preset.label}
                        type="button"
                        className="badge hover:border-primary"
                        onClick={() => setBaseUrl(preset.base_url)}
                      >
                        {preset.label}
                      </button>
                    ))}
                  </div>
                )}
                <p className="mt-1 text-xs text-muted">
                  Private and local network addresses are blocked unless the server allows them.
                </p>
              </div>
            )}

            {adapter?.supports_chat && (
              <div>
                <label className="label" htmlFor="profile-chat-model">
                  Chat model
                </label>
                <input
                  id="profile-chat-model"
                  className="input"
                  placeholder="gpt-4o-mini"
                  value={chatModel}
                  maxLength={120}
                  onChange={(e) => setChatModel(e.target.value)}
                />
              </div>
            )}

            {adapter?.supports_embeddings && (
              <>
                <div>
                  <label className="label" htmlFor="profile-embedding-model">
                    Embedding model
                  </label>
                  <input
                    id="profile-embedding-model"
                    className="input"
                    placeholder="text-embedding-3-small"
                    value={embeddingModel}
                    maxLength={120}
                    onChange={(e) => setEmbeddingModel(e.target.value)}
                  />
                </div>
                <div>
                  <label className="label" htmlFor="profile-embedding-dim">
                    Embedding dimension
                  </label>
                  <select
                    id="profile-embedding-dim"
                    className="input"
                    value={embeddingDim}
                    onChange={(e) => setEmbeddingDim(e.target.value)}
                  >
                    <option value="">Detect from the provider</option>
                    {DIMENSIONS.map((dim) => (
                      <option key={dim} value={dim}>
                        {dim}
                      </option>
                    ))}
                  </select>
                </div>
              </>
            )}

            {adapter?.uses_key && (
              <div className="sm:col-span-2">
                <label className="label" htmlFor="profile-api-key">
                  API key{adapter.key_required ? '' : ' (optional for local servers)'}
                </label>
                <input
                  id="profile-api-key"
                  className="input font-mono"
                  type="password"
                  autoComplete="new-password"
                  spellCheck={false}
                  placeholder={adapter.key_required ? 'Required' : 'Leave empty if your server needs no key'}
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                />
                <p className="mt-1 text-xs text-muted">
                  The key is stored encrypted on the server. It is never shown again and never saved in this browser.
                </p>
              </div>
            )}

            <div className="sm:col-span-2">
              <label className="flex items-center gap-2 text-sm text-slate-200">
                <input
                  type="checkbox"
                  checked={isDefault}
                  onChange={(e) => setIsDefault(e.target.checked)}
                />
                Use this profile as my default
              </label>
            </div>

            <div className="sm:col-span-2">
              <button type="submit" className="btn-primary" disabled={saving || !adapter}>
                {saving ? 'Saving...' : 'Add provider profile'}
              </button>
            </div>
          </form>
        )}
      </section>

      <section aria-label="Saved provider profiles" className="space-y-4">
        <h2 className="text-lg font-semibold text-white">Saved profiles</h2>
        {listError && (
          <div className="alert-error" role="alert">
            {listError}
          </div>
        )}
        {loading ? (
          <p className="text-sm text-muted">Loading profiles...</p>
        ) : profiles.length === 0 ? (
          <div className="card">
            <p className="text-sm text-muted">
              No AI provider profiles yet. Without one, chat uses extractive mode and quotes your documents.
            </p>
          </div>
        ) : (
          <ul className="space-y-4">
            {profiles.map((profile) => {
              const card = results[profile.id] ?? {}
              return (
                <li key={profile.id} className="card" aria-label={profile.label}>
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="truncate text-base font-semibold text-white">{profile.label}</h3>
                        <span className="badge">{profile.adapter}</span>
                        {profile.is_default && <span className="badge border-primary/50 text-violet-200">Default</span>}
                        {profile.owner_scope === 'deployment' && (
                          <span className="badge border-amber-500/40 text-amber-200">Deployment - read-only</span>
                        )}
                      </div>
                      <dl className="mt-2 grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
                        {profile.chat_model && (
                          <div className="flex gap-2">
                            <dt className="text-muted">Chat model:</dt>
                            <dd className="truncate font-mono text-slate-200">{profile.chat_model}</dd>
                          </div>
                        )}
                        {profile.embedding_model && (
                          <div className="flex gap-2">
                            <dt className="text-muted">Embedding model:</dt>
                            <dd className="truncate font-mono text-slate-200">
                              {profile.embedding_model}
                              {profile.embedding_dim ? ` (${profile.embedding_dim} dims)` : ''}
                            </dd>
                          </div>
                        )}
                        {profile.base_url && (
                          <div className="flex gap-2 sm:col-span-2">
                            <dt className="text-muted">Base URL:</dt>
                            <dd className="truncate font-mono text-slate-300">{profile.base_url}</dd>
                          </div>
                        )}
                        <div className="flex gap-2">
                          <dt className="text-muted">Key:</dt>
                          <dd className="text-slate-200">
                            {profile.has_key ? `ending ${profile.key_last4 ?? '****'}` : 'No API key saved'}
                          </dd>
                        </div>
                      </dl>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <button
                        type="button"
                        className="btn-secondary btn-small"
                        aria-label={`Test ${profile.label}`}
                        onClick={() => void runTest(profile)}
                        disabled={card.busy}
                      >
                        {card.busy ? 'Working...' : 'Test'}
                      </button>
                      <button
                        type="button"
                        className="btn-secondary btn-small"
                        aria-label={`Models ${profile.label}`}
                        onClick={() => void loadModels(profile)}
                        disabled={card.busy}
                      >
                        Models
                      </button>
                      {profile.owner_scope === 'user' && (
                        <>
                          <button
                            type="button"
                            className="btn-secondary btn-small"
                            aria-label={`${profile.is_default ? 'Unset default' : 'Set default'} ${profile.label}`}
                            onClick={() => void toggleDefault(profile)}
                          >
                            {profile.is_default ? 'Unset default' : 'Set default'}
                          </button>
                          <button
                            type="button"
                            className="btn-danger btn-small"
                            aria-label={`Delete ${profile.label}`}
                            onClick={() => void removeProfile(profile)}
                          >
                            Delete
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                  {card.error && (
                    <p className="alert-error mt-3" role="alert">
                      {card.error}
                    </p>
                  )}
                  {card.test && <TestResultPanel result={card.test} />}
                  {card.models && <ModelsPanel result={card.models} />}
                </li>
              )
            })}
          </ul>
        )}
      </section>
    </div>
  )
}
