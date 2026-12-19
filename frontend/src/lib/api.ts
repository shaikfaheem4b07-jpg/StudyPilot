import type {
  AdapterInfo,
  AiModelsResult,
  AiProfile,
  AiProfileCreateInput,
  AiProfileUpdateInput,
  AiTestResult,
  ReadyStatus,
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

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body !== undefined && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }
  let response: Response
  try {
    response = await fetch(`/api/v1${path}`, {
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
  const text = await response.text()
  let body: unknown = null
  if (text) {
    try {
      body = JSON.parse(text)
    } catch {
      body = null
    }
  }
  if (!response.ok) {
    const errorBody = (body ?? {}) as ErrorBody
    const code = errorBody.error?.code || 'request_failed'
    const message = errorBody.error?.message || `The request failed (HTTP ${response.status}).`
    throw new ApiError(response.status, code, message)
  }
  return body as T
}

function jsonBody(data: unknown): BodyInit {
  return JSON.stringify(data)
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
    request<AiProfile>(`/ai/profiles/${encodeURIComponent(id)}`, { method: 'PATCH', body: jsonBody(input) }),
  deleteProfile: (id: string) =>
    request<void>(`/ai/profiles/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  testProfile: (id: string) =>
    request<AiTestResult>(`/ai/profiles/${encodeURIComponent(id)}/test`, { method: 'POST' }),
  profileModels: (id: string) => request<AiModelsResult>(`/ai/models?profile_id=${encodeURIComponent(id)}`),
}

export async function fetchReady(): Promise<ReadyStatus> {
  try {
    const response = await fetch('/health/ready', { credentials: 'include' })
    const body = (await response.json().catch(() => ({}))) as ReadyStatus
    return body
  } catch {
    return { status: 'unreachable' }
  }
}
