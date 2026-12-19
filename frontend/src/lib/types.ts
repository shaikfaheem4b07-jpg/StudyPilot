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

export interface Subject {
  id: string
  name: string
  description: string | null
  created_at: string
  updated_at: string
}

export interface SubjectList {
  items: Subject[]
  total: number
  limit: number
  offset: number
}

export interface JobInfo {
  id: string
  kind: string
  status: string
  attempts: number
  error_code: string | null
  error_message: string | null
  created_at: string
  finished_at: string | null
}

export interface StudyDocument {
  id: string
  filename: string
  subject_id: string | null
  status: string
  failure_code: string | null
  failure_message: string | null
  page_count: number | null
  size_bytes: number
  content_type: string
  embedding_space_id: string | null
  embedding_model: string | null
  embedding_dim: number | null
  created_at: string
  updated_at: string
}

export interface DocumentPageMeta {
  page_number: number
  char_count: number
}

export interface DocumentDetail extends StudyDocument {
  pages: DocumentPageMeta[]
  chunk_count: number
  job: JobInfo | null
}

export interface DocumentList {
  items: StudyDocument[]
  total: number
  limit: number
  offset: number
}

export interface PageContent {
  document_id: string
  page_number: number
  text: string
  char_count: number
}

export interface SummarySentence {
  text: string
  page: number
  marker: string
}

export interface SummaryResult {
  document_id: string
  filename: string
  mode: string
  provider: string
  model: string
  sentences: SummarySentence[]
  note: string
}

export interface Citation {
  marker: string
  document_id: string
  filename: string
  page: number
  chunk_id: string
  snippet: string
}

export interface ChatMessage {
  id: string
  role: string
  content: string
  provider: string | null
  model: string | null
  citations: Citation[]
  flags: string[]
  created_at: string
}

export interface Conversation {
  id: string
  title: string
  document_ids: string[]
  created_at: string
  updated_at: string
}

export interface ConversationDetail extends Conversation {
  messages: ChatMessage[]
}

export interface ConversationList {
  items: Conversation[]
  total: number
  limit: number
  offset: number
}

export interface ChatStreamMeta {
  mode: string
  provider: string
  model: string
  provider_label?: string
  flags: string[]
  citations?: Citation[]
}

export interface ChatStreamDone {
  message_id: string
  citations: Citation[]
  flags: string[]
  provider: string
  model: string
  content?: string
}

export interface ChatStreamError {
  error: { code: string; message: string }
  message_id?: string
  flags: string[]
}

export interface QuizStats {
  attempts: number
  best_percent: number | null
  last_percent: number | null
}

export interface QuizQuestion {
  id: string
  ordinal: number
  prompt: string
  options: string[]
  filename: string
  page: number
}

export interface Quiz {
  id: string
  title: string
  mode: string
  subject_id: string | null
  document_ids: string[]
  question_count: number
  created_at: string
  stats: QuizStats
}

export interface QuizDetail extends Quiz {
  questions: QuizQuestion[]
}

export interface QuizList {
  items: Quiz[]
  total: number
}

export interface QuizResult {
  question_id: string
  ordinal: number
  prompt: string
  options: string[]
  selected_index: number
  correct_index: number
  is_correct: boolean
  explanation: string
  document_id: string | null
  filename: string
  page: number
  snippet: string
}

export interface QuizAttempt {
  id: string
  quiz_id: string
  score_correct: number
  score_total: number
  percent: number
  created_at: string
  results: QuizResult[]
}

export interface Flashcard {
  id: string
  front: string
  back: string
  document_id: string | null
  filename: string | null
  page: number | null
  snippet: string | null
  ease_factor: number
  interval_days: number
  repetitions: number
  lapses: number
  due_at: string
  last_reviewed_at: string | null
}

export interface Deck {
  id: string
  title: string
  subject_id: string | null
  document_ids: string[]
  created_at: string
  cards_total: number
  due_count: number
}

export interface DeckDetail extends Deck {
  cards: Flashcard[]
}

export interface DeckList {
  items: Deck[]
  total: number
}

export interface QueueCard extends Flashcard {
  deck_id: string
  deck_title: string
}

export interface ReviewQueue {
  items: QueueCard[]
  total: number
}

export interface FlashcardReview {
  id: string
  card_id: string
  deck_id: string
  deck_title: string
  front: string
  rating: number
  reviewed_at: string
  interval_days: number
  ease_factor: number
  due_at: string
}

export interface ReviewHistory {
  items: FlashcardReview[]
  total: number
}

export interface CardReview {
  card: Flashcard
  review: FlashcardReview
}

export interface MasteryItem {
  subject_id: string | null
  subject_name: string
  quiz_attempts: number
  quiz_correct: number
  quiz_total: number
  quiz_percent: number | null
  reviews: number
  review_successes: number
  review_lapses: number
  cards_total: number
  cards_due: number
  mastery_percent: number | null
}

export interface Mastery {
  items: MasteryItem[]
  threshold: number
}

export interface ChatStreamHandlers {
  onMeta?: (meta: ChatStreamMeta) => void
  onToken?: (text: string) => void
  onDone?: (done: ChatStreamDone) => void
  onError?: (error: ChatStreamError) => void
}

export interface ExamEvidence {
  document_id: string
  filename: string
  page: number
  snippet: string
}

export interface ExamTopic {
  topic: string
  paper_count: number
  page_count: number
  mentions: number
  confidence: 'high' | 'medium' | 'low'
  basis: string
  evidence: ExamEvidence[]
}

export interface ExamPrediction {
  items: ExamTopic[]
  paper_count: number
  papers: { document_id: string; filename: string }[]
  flags: string[]
  disclaimer: string
}

export interface MindMapNode {
  id: string
  label: string
  detail?: string | null
}

export interface MindMapEdge {
  id: string
  source: string
  target: string
  label?: string | null
}

export interface MindMapGraph {
  nodes: MindMapNode[]
  edges: MindMapEdge[]
}

export interface MindMap {
  id: string
  title: string
  document_id: string | null
  graph: MindMapGraph
  created_at: string
  updated_at: string
}

export interface FormulaSolution {
  value: number
  exact: string
  approx: boolean
}

export interface FormulaSolveResult {
  formula: string
  solve_for: string | null
  kind: 'evaluate' | 'solve'
  value: number | null
  exact: string | null
  solutions: FormulaSolution[]
  steps: string[]
  note: string
}
