import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError } from './api'

function mockResponse(status: number, body?: unknown) {
  const text = body === undefined ? '' : JSON.stringify(body)
  return { ok: status >= 200 && status < 300, status, text: async () => text } as Response
}

function stubFetch(response: Response) {
  const fetchMock = vi.fn(async () => response)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('api client', () => {
  it('sends JSON with credentials to /api/v1', async () => {
    const fetchMock = stubFetch(mockResponse(200, { id: 'u1', email: 'a@b.com', display_name: 'Ada', created_at: '2026-01-01T00:00:00' }))
    const user = await api.login('a@b.com', 'correct-horse-9')
    expect(user.email).toBe('a@b.com')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/v1/auth/login')
    expect(init.method).toBe('POST')
    expect(init.credentials).toBe('include')
    expect(new Headers(init.headers).get('content-type')).toBe('application/json')
    expect(JSON.parse(String(init.body))).toEqual({ email: 'a@b.com', password: 'correct-horse-9' })
  })

  it('turns an API error body into ApiError with code and status', async () => {
    stubFetch(mockResponse(409, { error: { code: 'email_taken', message: 'An account with this email already exists.' } }))
    await expect(api.register('a@b.com', 'correct-horse-9')).rejects.toMatchObject({
      name: 'ApiError',
      status: 409,
      code: 'email_taken',
      message: 'An account with this email already exists.',
    })
  })

  it('gives a safe fallback message for non-JSON errors', async () => {
    stubFetch({ ok: false, status: 503, text: async () => '<html>bad gateway</html>' } as Response)
    const error = await api.me().catch((err: unknown) => err)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).status).toBe(503)
    expect((error as ApiError).code).toBe('request_failed')
    expect((error as ApiError).message).not.toContain('<html>')
  })

  it('returns undefined for 204 responses', async () => {
    const fetchMock = stubFetch(mockResponse(204))
    await expect(api.logout()).resolves.toBeUndefined()
    const [, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(init.method).toBe('POST')
    expect(init.body).toBeUndefined()
  })

  it('reports network failures as ApiError network_error', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new Error('connection refused'))))
    const error = await api.me().catch((err: unknown) => err)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).code).toBe('network_error')
    expect((error as ApiError).status).toBe(0)
  })

  it('sends profile fields and the API key only to the backend', async () => {
    const created = {
      id: 'p1',
      owner_scope: 'user',
      label: 'Mine',
      adapter: 'openai_compatible',
      base_url: 'https://api.openai.com/v1',
      chat_model: 'gpt-4o-mini',
      embedding_model: null,
      embedding_dim: null,
      has_key: true,
      key_last4: '3456',
      is_default: false,
      extra: null,
      created_at: '2026-01-01T00:00:00',
      updated_at: '2026-01-01T00:00:00',
    }
    const fetchMock = stubFetch(mockResponse(201, created))
    const profile = await api.createProfile({
      label: 'Mine',
      adapter: 'openai_compatible',
      base_url: 'https://api.openai.com/v1',
      chat_model: 'gpt-4o-mini',
      api_key: 'sk-secret-123456',
    })
    expect(profile.key_last4).toBe('3456')
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/v1/ai/profiles')
    expect(JSON.parse(String(init.body)).api_key).toBe('sk-secret-123456')
    expect(localStorage.length).toBe(0)
  })

  it('builds test, models and profile URLs correctly', async () => {
    const fetchMock = vi.fn(async () => mockResponse(200, {}))
    vi.stubGlobal('fetch', fetchMock)
    await api.testProfile('p 1')
    await api.profileModels('p/1')
    await api.deleteProfile('p1')
    const urls = fetchMock.mock.calls.map((call) => (call as unknown as [string])[0])
    expect(urls[0]).toBe('/api/v1/ai/profiles/p%201/test')
    expect(urls[1]).toBe('/api/v1/ai/models?profile_id=p%2F1')
    expect(urls[2]).toBe('/api/v1/ai/profiles/p1')
  })

  it('uploads a PDF as multipart data with an optional subject', async () => {
    const fetchMock = stubFetch(mockResponse(202, { id: 'd1', filename: 'notes.pdf' }))
    const file = new File(['%PDF-1.4 test'], 'notes.pdf', { type: 'application/pdf' })
    await api.uploadDocument(file, 's1')
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/v1/documents')
    expect(init.method).toBe('POST')
    expect(new Headers(init.headers).get('content-type')).toBeNull()
    const body = init.body as FormData
    expect(body.get('subject_id')).toBe('s1')
    expect((body.get('file') as File).name).toBe('notes.pdf')
  })

  it('reads SSE chat events in order and sends the question as JSON', async () => {
    const encoder = new TextEncoder()
    const chunks = [
      'event: meta\ndata: {"mode":"provider","provider":"p","model":"m","flags":[]}\n\nevent: tok',
      'en\ndata: {"text":"Hello"}\n\nevent: done\ndata: {"message_id":"m1","citations":[],"flags":[],"provider":"p","model":"m"}\n\n',
    ]
    let index = 0
    const reader = {
      read: async () =>
        index < chunks.length
          ? { done: false, value: encoder.encode(chunks[index++]) }
          : { done: true, value: undefined },
      releaseLock: () => undefined,
    }
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 200,
      body: { getReader: () => reader },
    }))
    vi.stubGlobal('fetch', fetchMock)

    const onMeta = vi.fn()
    const onToken = vi.fn()
    const onDone = vi.fn()
    await api.streamMessage('c/1', 'What is it?', { onMeta, onToken, onDone })

    expect(onMeta).toHaveBeenCalledWith(expect.objectContaining({ mode: 'provider' }))
    expect(onToken).toHaveBeenCalledTimes(1)
    expect(onToken).toHaveBeenCalledWith('Hello')
    expect(onDone).toHaveBeenCalledWith(expect.objectContaining({ message_id: 'm1' }))
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/v1/conversations/c%2F1/messages')
    expect(init.credentials).toBe('include')
    expect(JSON.parse(String(init.body))).toEqual({ content: 'What is it?' })
  })

  it('creates a quiz and submits the answers in question order', async () => {
    const fetchMock = vi.fn(async () => mockResponse(201, { id: 'q1', questions: [] }))
    vi.stubGlobal('fetch', fetchMock)
    await api.createQuiz({ title: 'Week 3', document_ids: ['d1'], question_count: 3 })
    await api.submitQuizAttempt('q/1', [
      { question_id: 'qq1', selected_index: 2 },
      { question_id: 'qq2', selected_index: 0 },
      { question_id: 'qq3', selected_index: 1 },
    ])
    const first = fetchMock.mock.calls[0] as unknown as [string, RequestInit]
    expect(first[0]).toBe('/api/v1/quizzes')
    expect(JSON.parse(String(first[1].body))).toEqual({
      title: 'Week 3',
      document_ids: ['d1'],
      subject_id: null,
      question_count: 3,
    })
    const second = fetchMock.mock.calls[1] as unknown as [string, RequestInit]
    expect(second[0]).toBe('/api/v1/quizzes/q%2F1/attempts')
    expect(second[1].method).toBe('POST')
    expect(JSON.parse(String(second[1].body)).answers).toHaveLength(3)
  })

  it('builds flashcard, review and mastery URLs', async () => {
    const fetchMock = vi.fn(async () => mockResponse(200, {}))
    vi.stubGlobal('fetch', fetchMock)
    await api.createDeck({ subject_id: 's1', card_count: 5 })
    await api.getDeck('d/1')
    await api.reviewCard('c 1', 4)
    await api.reviewQueue(10)
    await api.mastery()
    const calls = fetchMock.mock.calls as unknown as [string, RequestInit][]
    expect(calls[0][0]).toBe('/api/v1/flashcards/decks')
    expect(JSON.parse(String(calls[0][1].body))).toEqual({
      title: null,
      document_ids: [],
      subject_id: 's1',
      card_count: 5,
    })
    expect(calls[1][0]).toBe('/api/v1/flashcards/decks/d%2F1')
    expect(calls[2][0]).toBe('/api/v1/flashcards/cards/c%201/reviews')
    expect(JSON.parse(String(calls[2][1].body))).toEqual({ quality: 4 })
    expect(calls[3][0]).toBe('/api/v1/flashcards/queue?limit=10')
    expect(calls[4][0]).toBe('/api/v1/mastery')
  })

  it('rejects a chat stream that fails before it starts', async () => {
    stubFetch(
      mockResponse(422, { error: { code: 'validation_error', message: 'Request validation failed.' } }),
    )
    await expect(api.streamMessage('c1', 'hi', {})).rejects.toMatchObject({
      status: 422,
      code: 'validation_error',
    })
  })
})
