export interface User {
  id: string
  email: string
  display_name: string | null
  created_at: string
}

export interface ReadyStatus {
  status: string
  database?: string
  storage?: string
  pgvector?: boolean
}

export interface AdapterInfo {
  name: string
  label: string
  supports_chat: boolean
  supports_embeddings: boolean
  uses_key: boolean
  key_required: boolean
  requires_base_url: boolean
  default_base_url: string | null
  presets: { label: string; base_url: string }[]
  builtin: boolean
}

export interface AiProfile {
  id: string
  owner_scope: 'user' | 'deployment'
  label: string
  adapter: string
  base_url: string | null
  chat_model: string | null
  embedding_model: string | null
  embedding_dim: number | null
  has_key: boolean
  key_last4: string | null
  is_default: boolean
  extra: Record<string, unknown> | null
  created_at: string
  updated_at: string
}

export interface AiProfileCreateInput {
  label: string
  adapter: string
  base_url?: string | null
  chat_model?: string | null
  embedding_model?: string | null
  embedding_dim?: number | null
  api_key?: string | null
  extra?: Record<string, unknown> | null
  is_default?: boolean
}

export interface AiProfileUpdateInput {
  label?: string
  base_url?: string | null
  chat_model?: string | null
  embedding_model?: string | null
  embedding_dim?: number | null
  api_key?: string | null
  extra?: Record<string, unknown> | null
  is_default?: boolean
}

export interface AiTestPart {
  ok: boolean
  model: string | null
  latency_ms: number | null
  capabilities: Record<string, boolean | number> | null
  dim: number | null
  error: { code: string; message: string } | null
}

export interface AiTestResult {
  profile_id: string
  key_last4: string | null
  chat: AiTestPart | null
  embedding: AiTestPart | null
}

export interface AiModelsResult {
  profile_id: string
  adapter: string
  supported: boolean
  free_text: boolean
  models: string[]
  message: string | null
}
