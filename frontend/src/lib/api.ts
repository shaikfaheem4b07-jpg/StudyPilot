import { SseParser } from './sse'

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') || ''
import type {
  AdapterInfo,
  AiModelsResult,
  AiProfile,
  AiProfileCreateInput,
  AiProfileUpdateInput,
  AiTestResult,
  ChatStreamDone,
  ChatStreamError,
  ChatStreamHandlers,
  ChatStreamMeta,
  Conversation,
  ConversationDetail,
  ExamPrediction,
  FormulaSolveResult,
  ConversationList,
  CardReview,
  DeckDetail,
  DeckList,
  DocumentDetail,
  DocumentList,
  Flashcard,
  Mastery,
  MindMap,
  MindMapGraph,
  QuizAttempt,
  QuizDetail,
  QuizList,
  ReviewHistory,
  ReviewQueue,
  PageContent,
  ReadyStatus,
  StudyDocument,
  Subject,
  SubjectList,
  SummaryResult,
  User,
} from './types'

export class ApiError extends Error {
  status: number
  code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

interface ErrorBody {
  error?: { code?: string; message?: string }
}

async function errorFromResponse(response: Response): Promise<ApiError> {
  const text = await response.text().catch(() => '')
  let body: unknown = null
  if (text) {
    try {
      body = JSON.parse(text)
    } catch {
      body = null
    }
  }
  const errorBody = (body ?? {}) as ErrorBody
  const code = errorBody.error?.code || 'request_failed'
  const message = errorBody.error?.message || `The request failed (HTTP ${response.status}).`
  return new ApiError(response.status, code, message)
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body !== undefined && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }
  let response: Response
  try {
    response = await fetch(`${API_BASE}/api/v1${path}`, {
      ...init,
      headers,
      credentials: 'include',
    })
  } catch {
    throw new ApiError(0, 'network_error', 'Cannot reach the server. Check that the backend is running.')
  }
  if (response.status === 204) {
    return undefined as T
  }
  if (!response.ok) {
    throw await errorFromResponse(response)
  }
  const text = await response.text()
  let body: unknown = null
  if (text) {
    try {
      body = JSON.parse(text)
    } catch {
      body = null
    }
  }
  return body as T
}

function jsonBody(data: unknown): BodyInit {
  return JSON.stringify(data)
}

function idPath(id: string): string {
  return encodeURIComponent(id)
}

/**
 * Send a message and read the SSE answer stream.
 *
 * Tokens arrive through `onToken`; the final citations and flags arrive through
 * `onDone`. Provider failures arrive as an `error` event (not an exception).
 * A network or HTTP failure throws an ApiError.
 */
export async function streamMessage(
  conversationId: string,
  content: string,
  handlers: ChatStreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  let response: Response
  try {
    response = await fetch(`${API_BASE}/api/v1/conversations/${idPath(conversationId)}/messages`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify({ content }),
      signal,
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err
    }
    throw new ApiError(0, 'network_error', 'Cannot reach the server. Check that the backend is running.')
  }
  if (!response.ok) {
    throw await errorFromResponse(response)
  }
  if (!response.body) {
    throw new ApiError(0, 'stream_error', 'The server did not send an answer stream.')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  const parser = new SseParser()

  function handle(messages: ReturnType<SseParser['push']>) {
    for (const message of messages) {
      let data: unknown
      try {
        data = JSON.parse(message.data)
      } catch {
        continue
      }
      if (message.event === 'meta') {
        handlers.onMeta?.(data as ChatStreamMeta)
      } else if (message.event === 'token') {
        const text = (data as { text?: string }).text
        if (text) {
          handlers.onToken?.(text)
        }
      } else if (message.event === 'done') {
        handlers.onDone?.(data as ChatStreamDone)
      } else if (message.event === 'error') {
        handlers.onError?.(data as ChatStreamError)
      }
    }
  }

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) {
        handle(parser.push(decoder.decode()))
        handle(parser.flush())
        return
      }
      handle(parser.push(decoder.decode(value, { stream: true })))
    }
  } finally {
    reader.releaseLock()
  }
}

export const api = {
  // ---- auth / profile ----
  me: () => request<User>('/auth/me'),
  login: (email: string, password: string) =>
    request<User>('/auth/login', { method: 'POST', body: jsonBody({ email, password }) }),
  register: (email: string, password: string, displayName?: string) =>
    request<User>('/auth/register', {
      method: 'POST',
      body: jsonBody({ email, password, display_name: displayName || undefined }),
    }),
  logout: () => request<void>('/auth/logout', { method: 'POST' }),
  logoutAll: () => request<void>('/auth/logout-all', { method: 'POST' }),
  updateDisplayName: (displayName: string) =>
    request<User>('/profile', { method: 'PATCH', body: jsonBody({ display_name: displayName }) }),

  // ---- AI providers ----
  adapters: () => request<{ adapters: AdapterInfo[] }>('/ai/adapters').then((r) => r.adapters),
  listProfiles: () => request<{ items: AiProfile[]; total: number }>('/ai/profiles'),
  createProfile: (input: AiProfileCreateInput) =>
    request<AiProfile>('/ai/profiles', { method: 'POST', body: jsonBody(input) }),
  updateProfile: (id: string, input: AiProfileUpdateInput) =>
    request<AiProfile>(`/ai/profiles/${idPath(id)}`, { method: 'PATCH', body: jsonBody(input) }),
  deleteProfile: (id: string) =>
    request<void>(`/ai/profiles/${idPath(id)}`, { method: 'DELETE' }),
  testProfile: (id: string) =>
    request<AiTestResult>(`/ai/profiles/${idPath(id)}/test`, { method: 'POST' }),
  profileModels: (id: string) => request<AiModelsResult>(`/ai/models?profile_id=${idPath(id)}`),

  // ---- subjects ----
  listSubjects: () => request<SubjectList>('/subjects'),
  createSubject: (name: string, description?: string | null) =>
    request<Subject>('/subjects', {
      method: 'POST',
      body: jsonBody({ name, description: description || null }),
    }),
  updateSubject: (id: string, input: { name?: string; description?: string | null }) =>
    request<Subject>(`/subjects/${idPath(id)}`, { method: 'PATCH', body: jsonBody(input) }),
  deleteSubject: (id: string) => request<void>(`/subjects/${idPath(id)}`, { method: 'DELETE' }),

  // ---- documents ----
  listDocuments: (params: { status?: string; subject_id?: string } = {}) => {
    const query = new URLSearchParams()
    if (params.status) {
      query.set('status', params.status)
    }
    if (params.subject_id) {
      query.set('subject_id', params.subject_id)
    }
    const suffix = query.toString()
    return request<DocumentList>(`/documents${suffix ? `?${suffix}` : ''}`)
  },
  getDocument: (id: string) => request<DocumentDetail>(`/documents/${idPath(id)}`),
  uploadDocument: (file: File, subjectId?: string | null) => {
    const form = new FormData()
    form.append('file', file)
    if (subjectId) {
      form.append('subject_id', subjectId)
    }
    return request<StudyDocument>('/documents', { method: 'POST', body: form })
  },
  renameDocument: (id: string, filename: string) =>
    request<StudyDocument>(`/documents/${idPath(id)}`, {
      method: 'PATCH',
      body: jsonBody({ filename }),
    }),
  deleteDocument: (id: string) =>
    request<void>(`/documents/${idPath(id)}`, { method: 'DELETE' }),
  reprocessDocument: (id: string) =>
    request<StudyDocument>(`/documents/${idPath(id)}/reprocess`, { method: 'POST' }),
  documentPage: (id: string, pageNumber: number) =>
    request<PageContent>(`/documents/${idPath(id)}/pages/${pageNumber}`),
  documentSummary: (id: string) =>
    request<SummaryResult>(`/documents/${idPath(id)}/summary`, { method: 'POST' }),

  // ---- conversations / chat ----
  listConversations: () => request<ConversationList>('/conversations'),
  createConversation: (input: { title?: string | null; document_ids?: string[] } = {}) =>
    request<ConversationDetail>('/conversations', {
      method: 'POST',
      body: jsonBody({ title: input.title || null, document_ids: input.document_ids ?? [] }),
    }),
  getConversation: (id: string) =>
    request<ConversationDetail>(`/conversations/${idPath(id)}`),
  updateConversation: (
    id: string,
    input: { title?: string | null; document_ids?: string[] | null },
  ) => request<Conversation>(`/conversations/${idPath(id)}`, { method: 'PATCH', body: jsonBody(input) }),
  deleteConversation: (id: string) =>
    request<void>(`/conversations/${idPath(id)}`, { method: 'DELETE' }),

  // ---- quizzes ----
  listQuizzes: () => request<QuizList>('/quizzes'),
  createQuiz: (input: {
    title?: string | null
    document_ids?: string[]
    subject_id?: string | null
    question_count?: number
  }) =>
    request<QuizDetail>('/quizzes', {
      method: 'POST',
      body: jsonBody({
        title: input.title || null,
        document_ids: input.document_ids ?? [],
        subject_id: input.subject_id || null,
        question_count: input.question_count ?? 5,
      }),
    }),
  getQuiz: (id: string) => request<QuizDetail>(`/quizzes/${idPath(id)}`),
  deleteQuiz: (id: string) => request<void>(`/quizzes/${idPath(id)}`, { method: 'DELETE' }),
  submitQuizAttempt: (quizId: string, answers: { question_id: string; selected_index: number }[]) =>
    request<QuizAttempt>(`/quizzes/${idPath(quizId)}/attempts`, {
      method: 'POST',
      body: jsonBody({ answers }),
    }),

  // ---- flashcards / mastery ----
  listDecks: () => request<DeckList>('/flashcards/decks'),
  createDeck: (input: {
    title?: string | null
    document_ids?: string[]
    subject_id?: string | null
    card_count?: number
  }) =>
    request<DeckDetail>('/flashcards/decks', {
      method: 'POST',
      body: jsonBody({
        title: input.title || null,
        document_ids: input.document_ids ?? [],
        subject_id: input.subject_id || null,
        card_count: input.card_count ?? 10,
      }),
    }),
  getDeck: (id: string) => request<DeckDetail>(`/flashcards/decks/${idPath(id)}`),
  deleteDeck: (id: string) => request<void>(`/flashcards/decks/${idPath(id)}`, { method: 'DELETE' }),
  addCard: (deckId: string, input: { front: string; back: string }) =>
    request<Flashcard>(`/flashcards/decks/${idPath(deckId)}/cards`, {
      method: 'POST',
      body: jsonBody(input),
    }),
  deleteCard: (deckId: string, cardId: string) =>
    request<void>(`/flashcards/decks/${idPath(deckId)}/cards/${idPath(cardId)}`, {
      method: 'DELETE',
    }),
  reviewQueue: (limit = 20) => request<ReviewQueue>(`/flashcards/queue?limit=${limit}`),
  reviewCard: (cardId: string, quality: number) =>
    request<CardReview>(`/flashcards/cards/${idPath(cardId)}/reviews`, {
      method: 'POST',
      body: jsonBody({ quality }),
    }),
  reviewHistory: (limit = 50) => request<ReviewHistory>(`/flashcards/history?limit=${limit}`),
  mastery: () => request<Mastery>('/mastery'),

  // ---- exam predictor ----
  predictExam: (input: { document_ids: string[]; limit?: number }) =>
    request<ExamPrediction>('/exams/predictions', { method: 'POST', body: jsonBody(input) }),

  // ---- mind maps ----
  listMindMaps: () => request<{ items: MindMap[]; total: number }>('/mind-maps'),
  getMindMap: (id: string) => request<MindMap>(`/mind-maps/${idPath(id)}`),
  createMindMap: (input: { document_id: string; title?: string | null }) =>
    request<MindMap>('/mind-maps', { method: 'POST', body: jsonBody(input) }),
  updateMindMap: (id: string, input: { title?: string; graph: MindMapGraph }) =>
    request<MindMap>(`/mind-maps/${idPath(id)}`, { method: 'PUT', body: jsonBody(input) }),
  deleteMindMap: (id: string) => request<void>(`/mind-maps/${idPath(id)}`, { method: 'DELETE' }),

  // ---- formula solver ----
  solveFormula: (input: { formula: string; solve_for?: string | null; values?: Record<string, number> }) =>
    request<FormulaSolveResult>('/formulas/solve', { method: 'POST', body: jsonBody(input) }),

  streamMessage,
}

export async function fetchReady(): Promise<ReadyStatus> {
  try {
    const response = await fetch(`${API_BASE}/health/ready`, { credentials: 'include' })
    const body = (await response.json().catch(() => ({}))) as ReadyStatus
    return body
  } catch {
    return { status: 'unreachable' }
  }
}
