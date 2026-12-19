import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { CitationList } from '../components/CitationList'
import { api, ApiError } from '../lib/api'
import type {
  ChatMessage,
  ChatStreamMeta,
  Conversation,
  ConversationDetail,
  StudyDocument,
} from '../lib/types'

const FLAG_TEXT: Record<string, string> = {
  no_documents:
    'No documents are linked to this conversation, so the assistant cannot answer. Add documents and ask again.',
  insufficient_evidence:
    'The selected documents did not contain enough evidence. This is a refusal, not a guess.',
  provider_error: 'The AI provider failed. Check your provider profile and try again.',
  context_trimmed:
    'The conversation was too long, so older messages and some sources were dropped for this answer.',
  invalid_citations_removed:
    'Citation markers that did not match the retrieved sources were removed from the answer.',
}

function errorMessage(err: unknown): string {
  return err instanceof ApiError ? `${err.message} (${err.code})` : 'The request failed. Try again.'
}

function flagText(flag: string): string {
  return FLAG_TEXT[flag] ?? `Flag: ${flag}`
}

function nowIso(): string {
  return new Date().toISOString()
}

function MessageBubble({ message }: { message: ChatMessage }) {
  const isUser = message.role === 'user'
  const isExtractive = message.provider === 'local_extractive'
  return (
    <article
      className={`rounded-2xl border p-4 ${
        isUser ? 'border-primary/30 bg-primary/10' : 'border-line bg-card'
      }`}
      aria-label={isUser ? 'Your message' : 'Assistant answer'}
    >
      <p className="text-xs font-semibold uppercase tracking-wide text-muted">
        {isUser ? 'You' : 'StudyPilot'}
        {!isUser && message.provider ? ` - ${message.provider}` : ''}
        {!isUser && message.model ? ` (${message.model})` : ''}
      </p>
      <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-ink">
        {message.content || (isUser ? '' : 'The answer is empty.')}
      </p>
      {isExtractive && (
        <p className="mt-2 text-xs text-warn">
          Extractive mode: this answer quotes your documents word for word.
        </p>
      )}
      {message.flags.length > 0 && (
        <ul className="mt-2 space-y-1 text-xs text-warn">
          {message.flags.map((flag) => (
            <li key={flag}>{flagText(flag)}</li>
          ))}
        </ul>
      )}
      <CitationList citations={message.citations} />
    </article>
  )
}

export function ChatPage() {
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [readyDocuments, setReadyDocuments] = useState<StudyDocument[]>([])
  const [current, setCurrent] = useState<ConversationDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [newOpen, setNewOpen] = useState(false)
  const [newTitle, setNewTitle] = useState('')
  const [newDocIds, setNewDocIds] = useState<string[]>([])
  const [creating, setCreating] = useState(false)

  const [docPanelOpen, setDocPanelOpen] = useState(false)
  const [docIds, setDocIds] = useState<string[]>([])
  const [savingDocs, setSavingDocs] = useState(false)

  const [question, setQuestion] = useState('')
  const [streaming, setStreaming] = useState(false)
  const [sendError, setSendError] = useState<string | null>(null)
  const [meta, setMeta] = useState<ChatStreamMeta | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)

  const loadConversations = useCallback(async () => {
    const list = await api.listConversations()
    setConversations(list.items)
  }, [])

  const load = useCallback(async () => {
    setLoading(true)
    setLoadError(null)
    try {
      const [conversationResult, documentResult] = await Promise.allSettled([
        api.listConversations(),
        api.listDocuments({ status: 'ready' }),
      ])
      if (conversationResult.status === 'fulfilled') {
        setConversations(conversationResult.value.items)
      } else {
        setLoadError(errorMessage(conversationResult.reason))
      }
      if (documentResult.status === 'fulfilled') {
        setReadyDocuments(documentResult.value.items)
      }
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  useEffect(() => {
    bottomRef.current?.scrollIntoView?.({ block: 'end' })
  }, [current?.messages.length, streaming])

  async function openConversation(id: string) {
    setLoadError(null)
    setSendError(null)
    setMeta(null)
    try {
      const detail = await api.getConversation(id)
      setCurrent(detail)
      setDocIds(detail.document_ids)
      setDocPanelOpen(false)
    } catch (err) {
      setLoadError(errorMessage(err))
    }
  }

  async function createChat(event: FormEvent) {
    event.preventDefault()
    setLoadError(null)
    setCreating(true)
    try {
      const detail = await api.createConversation({
        title: newTitle.trim() || null,
        document_ids: newDocIds,
      })
      setCurrent(detail)
      setDocIds(detail.document_ids)
      setConversations((prev) => [
        { id: detail.id, title: detail.title, document_ids: detail.document_ids, created_at: detail.created_at, updated_at: detail.updated_at },
        ...prev,
      ])
      setNewTitle('')
      setNewDocIds([])
      setNewOpen(false)
    } catch (err) {
      setLoadError(errorMessage(err))
    } finally {
      setCreating(false)
    }
  }

  async function saveDocuments(event: FormEvent) {
    event.preventDefault()
    if (!current) {
      return
    }
    setSavingDocs(true)
    setSendError(null)
    try {
      const updated = await api.updateConversation(current.id, { document_ids: docIds })
      setCurrent((prev) =>
        prev && prev.id === updated.id ? { ...prev, document_ids: updated.document_ids } : prev,
      )
      setDocPanelOpen(false)
      await loadConversations()
    } catch (err) {
      setSendError(errorMessage(err))
    } finally {
      setSavingDocs(false)
    }
  }

  function patchAssistant(localId: string, patch: Partial<ChatMessage>) {
    setCurrent((prev) =>
      prev
        ? {
            ...prev,
            messages: prev.messages.map((message) =>
              message.id === localId ? { ...message, ...patch } : message,
            ),
          }
        : prev,
    )
  }

  async function send(event: FormEvent) {
    event.preventDefault()
    const content = question.trim()
    if (!content || !current || streaming) {
      return
    }
    const conversationId = current.id
    const localUserId = `local-user-${Date.now()}`
    const localAssistantId = `local-assistant-${Date.now()}`
    const userMessage: ChatMessage = {
      id: localUserId,
      role: 'user',
      content,
      provider: null,
      model: null,
      citations: [],
      flags: [],
      created_at: nowIso(),
    }
    const assistantMessage: ChatMessage = {
      id: localAssistantId,
      role: 'assistant',
      content: '',
      provider: null,
      model: null,
      citations: [],
      flags: [],
      created_at: nowIso(),
    }

    setQuestion('')
    setSendError(null)
    setMeta(null)
    setStreaming(true)
    setCurrent((prev) =>
      prev && prev.id === conversationId
        ? { ...prev, messages: [...prev.messages, userMessage, assistantMessage] }
        : prev,
    )

    const controller = new AbortController()
    abortRef.current = controller
    let answer = ''

    try {
      await api.streamMessage(
        conversationId,
        content,
        {
          onMeta: (nextMeta) => {
            setMeta(nextMeta)
          },
          onToken: (text) => {
            answer += text
            patchAssistant(localAssistantId, { content: answer })
          },
          onDone: (done) => {
            patchAssistant(localAssistantId, {
              id: done.message_id,
              content: done.content ?? answer,
              provider: done.provider,
              model: done.model,
              citations: done.citations,
              flags: done.flags,
            })
            void loadConversations().catch(() => undefined)
          },
          onError: (streamError) => {
            patchAssistant(localAssistantId, {
              content: answer,
              flags: streamError.flags,
            })
            setSendError(`${streamError.error.message} (${streamError.error.code})`)
          },
        },
        controller.signal,
      )
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        patchAssistant(localAssistantId, { content: answer })
        setSendError('You stopped this answer.')
      } else {
        setCurrent((prev) =>
          prev
            ? {
                ...prev,
                messages: prev.messages.filter(
                  (message) => message.id !== localAssistantId && message.id !== localUserId,
                ),
              }
            : prev,
        )
        setSendError(errorMessage(err))
      }
    } finally {
      abortRef.current = null
      setStreaming(false)
    }
  }

  function stop() {
    abortRef.current?.abort()
  }

  async function removeChat() {
    if (!current) {
      return
    }
    if (!window.confirm(`Delete the conversation "${current.title}"?`)) {
      return
    }
    try {
      await api.deleteConversation(current.id)
      setCurrent(null)
      setConversations((prev) => prev.filter((item) => item.id !== current.id))
    } catch (err) {
      setSendError(errorMessage(err))
    }
  }

  function toggle(list: string[], id: string): string[] {
    return list.includes(id) ? list.filter((item) => item !== id) : [...list, id]
  }

  const documentLabel = (document: StudyDocument) => document.filename

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-ink">Chat</h1>
          <p className="mt-1 text-sm text-muted">
            Ask questions about your documents. Answers use only your selected sources and show citations.
          </p>
        </div>
        <button type="button" className="btn-primary" onClick={() => setNewOpen((open) => !open)}>
          {newOpen ? 'Close' : 'New chat'}
        </button>
      </header>

      {loadError && (
        <div className="alert-error" role="alert">
          {loadError}
        </div>
      )}

      {newOpen && (
        <section className="card" aria-label="New conversation">
          <h2 className="text-lg font-semibold text-ink">New chat</h2>
          <form className="mt-3 space-y-4" onSubmit={createChat}>
            <div>
              <label className="label" htmlFor="chat-title">
                Title (optional)
              </label>
              <input
                id="chat-title"
                className="input"
                placeholder="Photosynthesis questions"
                maxLength={200}
                value={newTitle}
                onChange={(e) => setNewTitle(e.target.value)}
              />
            </div>
            <fieldset>
              <legend className="label">Documents</legend>
              {readyDocuments.length === 0 ? (
                <p className="text-sm text-muted">
                  No ready documents. <Link to="/documents" className="text-cyan hover:underline">Upload a PDF</Link>{' '}
                  first.
                </p>
              ) : (
                <ul className="space-y-2">
                  {readyDocuments.map((document) => (
                    <li key={document.id}>
                      <label className="flex items-center gap-2 text-sm text-ink">
                        <input
                          type="checkbox"
                          checked={newDocIds.includes(document.id)}
                          onChange={() => setNewDocIds((prev) => toggle(prev, document.id))}
                        />
                        {documentLabel(document)}
                      </label>
                    </li>
                  ))}
                </ul>
              )}
            </fieldset>
            <button type="submit" className="btn-primary" disabled={creating}>
              {creating ? 'Starting...' : 'Start chat'}
            </button>
          </form>
        </section>
      )}

      <div className="grid gap-6 lg:grid-cols-[16rem,1fr]">
        <aside className="card h-fit space-y-2" aria-label="Conversations">
          <h2 className="text-sm font-semibold uppercase tracking-wide text-muted">Conversations</h2>
          {loading ? (
            <p className="text-sm text-muted">Loading...</p>
          ) : conversations.length === 0 ? (
            <p className="text-sm text-muted">No conversations yet.</p>
          ) : (
            <ul className="space-y-1">
              {conversations.map((conversation) => (
                <li key={conversation.id}>
                  <button
                    type="button"
                    className={`w-full truncate rounded-lg px-2 py-1.5 text-left text-sm ${
                      current?.id === conversation.id
                        ? 'bg-primary/20 text-ink'
                        : 'text-muted hover:bg-hover'
                    }`}
                    aria-label={`Open ${conversation.title}`}
                    onClick={() => void openConversation(conversation.id)}
                  >
                    {conversation.title}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </aside>

        <section className="min-w-0 space-y-4" aria-label="Conversation">
          {!current ? (
            <div className="card">
              <p className="text-sm text-muted">Choose a conversation, or start a new chat.</p>
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <h2 className="truncate text-lg font-semibold text-ink">{current.title}</h2>
                  <p className="text-xs text-muted">
                    {current.document_ids.length === 0
                      ? 'No documents linked.'
                      : `${current.document_ids.length} document${current.document_ids.length === 1 ? '' : 's'} linked.`}
                    {meta?.mode === 'extractive' ? ' Extractive mode.' : ''}
                  </p>
                </div>
                <div className="flex gap-2">
                  <button
                    type="button"
                    className="btn-secondary btn-small"
                    onClick={() => setDocPanelOpen((open) => !open)}
                  >
                    Edit documents
                  </button>
                  <button type="button" className="btn-danger btn-small" onClick={() => void removeChat()}>
                    Delete chat
                  </button>
                </div>
              </div>

              {docPanelOpen && (
                <form className="card space-y-3" onSubmit={saveDocuments} aria-label="Conversation documents">
                  <fieldset>
                    <legend className="label">Documents used for answers</legend>
                    {readyDocuments.length === 0 ? (
                      <p className="text-sm text-muted">No ready documents.</p>
                    ) : (
                      <ul className="space-y-2">
                        {readyDocuments.map((document) => (
                          <li key={document.id}>
                            <label className="flex items-center gap-2 text-sm text-ink">
                              <input
                                type="checkbox"
                                checked={docIds.includes(document.id)}
                                onChange={() => setDocIds((prev) => toggle(prev, document.id))}
                              />
                              {documentLabel(document)}
                            </label>
                          </li>
                        ))}
                      </ul>
                    )}
                  </fieldset>
                  <button type="submit" className="btn-primary btn-small" disabled={savingDocs}>
                    {savingDocs ? 'Saving...' : 'Save documents'}
                  </button>
                </form>
              )}

              <div className="space-y-3" aria-live="polite">
                {current.messages.length === 0 ? (
                  <div className="card">
                    <p className="text-sm text-muted">
                      Ask me anything about your documents. I will answer from your sources and show you the pages.
                    </p>
                  </div>
                ) : (
                  current.messages.map((message) => <MessageBubble key={message.id} message={message} />)
                )}
                <div ref={bottomRef} />
              </div>

              {sendError && (
                <div className="alert-error" role="alert">
                  {sendError}
                </div>
              )}

              <form className="card space-y-3" onSubmit={send}>
                <label className="label" htmlFor="chat-question">
                  Your question
                </label>
                <textarea
                  id="chat-question"
                  className="input min-h-[5rem] resize-y"
                  value={question}
                  maxLength={4000}
                  placeholder="For example: What does page 3 say about the water cycle?"
                  onChange={(e) => setQuestion(e.target.value)}
                  disabled={streaming}
                />
                <div className="flex items-center gap-2">
                  <button type="submit" className="btn-primary" disabled={streaming || !question.trim()}>
                    {streaming ? 'Answering...' : 'Send'}
                  </button>
                  {streaming && (
                    <button type="button" className="btn-secondary" onClick={stop}>
                      Stop
                    </button>
                  )}
                  <p className="text-xs text-muted">Enter a question. Shift+Enter adds a new line.</p>
                </div>
              </form>
            </>
          )}
        </section>
      </div>
    </div>
  )
}
