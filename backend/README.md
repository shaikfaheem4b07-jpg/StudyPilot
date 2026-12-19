# StudyPilot AI backend (Phase 2)

FastAPI + SQLAlchemy 2.0 + Alembic backend for authentication, subjects,
document upload/ingestion, retrieval with citations, streaming chat and a
provider-agnostic AI layer. The React frontend in `../frontend/` connects to
this API through `/api/v1` (Phase 3). The legacy `../index.html` prototype runs
demo answers only and stores no API key.

Chat answers use an AI provider when one is configured (profile or
deployment default). With no provider configured, chat stays in clearly
labelled **extractive mode** and quotes document sentences.

## What is in the backend

| Area | Endpoints / modules | Notes |
|---|---|---|
| Auth | `POST /api/v1/auth/register`, `/login`, `/logout`, `/logout-all`, `GET /auth/me`, `PATCH /profile` | Argon2id passwords, hashed server-side sessions in an HttpOnly `SameSite=Lax` cookie, session rotation on login, login throttling |
| CSRF / headers | `app/main.py` (`SecurityMiddleware`) | Unsafe methods need a same-origin or allowed `Origin`/`Referer`; CSP, `nosniff`, `X-Frame-Options`, `no-store`, request ids |
| Subjects | `POST/GET/PATCH/DELETE /api/v1/subjects` | Owner-scoped; other users get a generic 404 |
| Documents | `POST/GET/PATCH/DELETE /api/v1/documents`, `GET .../pages/{n}`, `POST .../reprocess`, `POST .../reembed`, `POST .../summary` | PDF magic-byte and size checks, private local storage, DB-backed job queue, per-page extraction, page-bound chunks, honest failures (corrupt / encrypted / scanned), re-embedding into another embedding profile |
| AI profiles | `GET /api/v1/ai/adapters`, `POST/GET/PATCH/DELETE /api/v1/ai/profiles`, `POST /api/v1/ai/profiles/{id}/test`, `GET /api/v1/ai/models?profile_id=` | Keys are write-only and encrypted at rest (AES-256-GCM). Responses show only `key_last4`. SSRF-checked base URLs. Deployment-wide profiles (`owner_id` null) are read-only for users |
| AI layer | `app/ai/*` | Adapters `openai_compatible`, `anthropic`, `gemini`, `azure_openai`, `local_embeddings`, built-in `local_extractive`; normalised errors; retries with backoff, per-provider circuit breaker, per-user rate limit and concurrency limit, monthly token/spend caps; `ai_runs` log with cost estimates |
| RAG | `app/rag/*` | Per-dimension vector tables (384/768/1024/1536/3072), hybrid retrieval (vector + keyword, RRF) across every embedding space in the selected documents, relevance gate, citation validation, extractive fallback |
| Chat | `POST/GET/PATCH/DELETE /api/v1/conversations`, `POST .../messages` (SSE) | Persisted conversations and messages. Provider path streams `meta`, `token`, `done` or `meta`, `error`; assistant message stores the cleaned text and validated citations |
| Quizzes | `POST/GET/DELETE /api/v1/quizzes`, `POST /api/v1/quizzes/{id}/attempts` | Extractive fill-the-blank questions built from ready document pages. Questions never return the answer key; the server scores each attempt and returns the correct option, explanation, file and page. Attempts and scores are stored |
| Flashcards | `POST/GET/DELETE /api/v1/flashcards/decks`, `POST .../cards`, `DELETE .../cards/{id}`, `GET /api/v1/flashcards/queue`, `POST /api/v1/flashcards/cards/{id}/reviews`, `GET /api/v1/flashcards/history` | Decks generated from ready document pages plus manual cards. Each card keeps SM-2 state (ease, interval, repetitions, lapses, due date). The queue returns only due cards, and every review is stored |
| Mastery | `GET /api/v1/mastery` | Per subject: quiz answers, review outcomes, cards due and a mastery percentage (correct quiz answers plus reviews rated 3 or more, over all evidence). Weak topics sort first |
| Search | `GET /api/v1/search` | Hybrid search across the user's ready documents using each document's embedding space |
| Health | `GET /health`, `GET /health/ready` | Readiness checks the database and storage; reports whether pgvector is active |

All `/api/v1` data is scoped by `owner_id` on the server. Other users' records
and absent records both return `404 {"error": {"code": "not_found", ...}}`.

## AI provider layer (Phase 2)

### Resolution order

1. `ai_profile_id` chosen on the chat message (or `profile_id` on re-embed)
2. the user's default profile for that capability
3. the deployment-wide default profile (`owner_id` null, `is_default=true`)
4. environment defaults (`AI_PROVIDER`, `AI_BASE_URL`, `AI_API_KEY`, `AI_CHAT_MODEL`, `AI_EMBEDDING_*`)
5. built-in `local_extractive` chat / `local_lexical` embeddings

Chat-capable and embedding-capable defaults are separate: a chat-only default
and an embedding-only default can both be active.

### Keys and rotation

Create a profile with `api_key`; it is encrypted with `APP_ENCRYPTION_KEY`
(AES-256-GCM, key id `APP_ENCRYPTION_KEY_ID`) and never returned again.
Saving a key requires `APP_ENCRYPTION_KEY`; otherwise the API returns
`503 encryption_not_configured`. To rotate:

1. Keep the old key in `APP_ENCRYPTION_PREVIOUS_KEYS="v1:OLD_KEY"`.
2. Set the new `APP_ENCRYPTION_KEY` and `APP_ENCRYPTION_KEY_ID`.
3. Run `python -m app.ai.rotate_keys` (re-encrypts rows whose key id differs).
4. Remove the old key from `APP_ENCRYPTION_PREVIOUS_KEYS`.

A row encrypted with an unknown key id fails with `409 stored_key_unreadable`
and never exposes ciphertext.

### Chat with a provider

- Retrieved chunks go into the user message inside a delimited untrusted data
  block (`<<<UNTRUSTED_DOCUMENT_CHUNKS>>> ... <<<END_UNTRUSTED_DOCUMENT_CHUNKS>>>`).
  Delimiter strings inside document text or filenames are neutralised. The
  system prompt says the block is untrusted data and must never be followed as
  instructions.
- Citation markers `[S1]..[Sn]` are assigned by the server from retrieved
  chunks. After streaming, `validate_and_strip_citations` removes any marker
  that was not supplied (or whose snippet is not on the cited page), stores the
  cleaned text, and adds the flag `invalid_citations_removed`.
- `ContextTooLong` triggers one retry with history dropped and at most two
  chunks; the answer carries the flag `context_trimmed`.
- Retryable provider errors retry up to `AI_MAX_RETRIES` (exponential backoff
  with jitter) before the first token. Failure emits an `error` event with a
  safe code/message, stores an assistant message flagged `provider_error`, and
  logs an error row in `ai_runs`.
- Providers whose `streaming` capability is false are called non-streaming and
  returned as one `token` event.
- History sent to the provider is the last `AI_HISTORY_MAX_TURNS` turns of the
  conversation (cleaned assistant text).
- No evidence → refusal (`insufficient_evidence`), provider not called.

### Embeddings and re-embedding

- Vectors live in `chunk_vectors_384`, `_768`, `_1024`, `_1536`, `_3072`.
  PostgreSQL + `PGVECTOR_ENABLED=true` uses `vector(dim)` for all five;
  HNSW cosine indexes exist for 384/768/1024/1536. 3072 uses `vector(3072)`
  without an index (pgvector 0.6.2 lacks `halfvec`; exact cosine is used).
  Otherwise vectors are JSON and cosine runs in Python.
- `EmbeddingSpace` is keyed by `(provider, model, dim)` and records
  `profile_id` and `semantic` (true for provider embeddings).
- `POST /api/v1/documents/{id}/reembed` (optional `{"profile_id": ...}`) queues
  a `reembed` job. It embeds all chunks first; any provider error leaves the
  document `ready` with its old vectors. On success old vectors are replaced,
  chunks move to the new space, and `documents.embedding_model/embedding_dim`
  are updated. The job is not auto-retried (provider calls use
  `AI_MAX_RETRIES`); start a new job to try again.
- Retrieval embeds the query once per space that appears in the selected
  documents. A space with no usable profile is skipped for vector search
  (keyword ranking still works).

### Limits and cost log

- Rate limit, concurrency guard and circuit breaker are **in memory per API
  process**. With several API workers each has its own counters.
- Every provider call (success or error) is logged to `ai_runs` with tokens,
  latency, status, error code and adapter/model. If the model is in
  `AI_PRICE_TABLE` and usage is present, `estimated_cost_usd` is stored with
  `cost_known=true`; otherwise `cost_known=false` and cost is null.

## Run locally

```bash
cd backend
python3 -m venv ../.venv
../.venv/bin/pip install -r requirements-dev.txt   # requirements.txt for production only
cp .env.example .env                              # optional; defaults work for dev
../.venv/bin/alembic upgrade head                 # needs DATABASE_URL from env or .env
../.venv/bin/python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

Health: `curl http://127.0.0.1:8000/health` and `curl http://127.0.0.1:8000/health/ready`.

Unsafe requests must send an allowed `Origin`, for example:
`curl -X POST http://127.0.0.1:8000/api/v1/auth/register -H 'Origin: http://localhost:5173' -H 'Content-Type: application/json' -d '{"email":"a@example.com","password":"correct-horse-9"}'`.

Uploads are processed inside the API process by default (`JOB_RUNNER=inline`).
For a separate worker set `JOB_RUNNER=external` and run:

```bash
../.venv/bin/python -m app.rag.worker
```

Interactive API docs: `http://127.0.0.1:8000/api/docs`.

## Tests

```bash
cd backend
../.venv/bin/python -m pytest -q                  # SQLite
../.venv/bin/python scripts/test_matrix.py        # SQLite + PostgreSQL 16 + PostgreSQL 16 with pgvector
```

`scripts/test_matrix.py` starts a temporary PostgreSQL 16.2 cluster with the
bundled `pgserver` dev dependency (UTF-8, pgvector 0.6.2 available) and runs
the whole test suite three times: SQLite, PostgreSQL with the JSON vector
fallback, and PostgreSQL with pgvector (`vector(dim)` columns and HNSW indexes).

Provider tests use `httpx.MockTransport`; they never call a real provider:

- `tests/test_ai_conformance.py`: every HTTP adapter through the same cases
  (complete, stream, error mapping, no redirects, timeouts, capabilities,
  embeddings, model list, key never in URL/body) plus adapter metadata.
- `tests/test_ai_units.py`: crypto, SSRF, limits, pricing, backoff, JSON-mode
  negotiation and repair, non-streaming fallback, prompt building and context
  trimming, local embeddings missing-package error.
- `tests/test_ai_profiles.py`: profile CRUD, key encryption/rotation,
  ownership, read-only deployment profiles, test/models endpoints, resolution
  order, rate limit, retries, circuit breaker, budgets, `ai_runs` cost.
- `tests/test_ai_chat.py`: provider streaming chat with citation validation,
  error events, context trimming, prompt-injection isolation, re-embed
  success/failure/conflicts and multi-space retrieval.
- `tests/test_quizzes.py`: extractive generation, hidden answer key,
  deterministic output, scoring, answer validation, ownership, subject scope,
  honest failures and document/quiz deletion behaviour.
- `tests/test_flashcards.py`: SM-2 steps and floor, deck generation, manual
  cards, the due queue, review history, ownership, deck cascade and the mastery
  calculation.

## Migrations

- `migrations/versions/0001_phase1_foundation.py`: users, profiles, sessions, subjects, audit_logs
- `migrations/versions/0002_phase1_documents_rag.py`: embedding_spaces, documents, document_pages, document_chunks, chunk_vectors, processing_jobs, conversations, conversation_documents, messages
- `migrations/versions/0003_phase2_ai.py`: ai_provider_profiles, ai_runs, `embedding_spaces.profile_id`, `documents.embedding_model/embedding_dim`, `processing_jobs.params`, per-dimension vector tables (replaces `chunk_vectors`)
- `migrations/versions/0004_phase5_quizzes.py`: quizzes, quiz_questions, quiz_attempts, quiz_answers
- `migrations/versions/0005_phase6_flashcards.py`: flashcard_decks, flashcards, flashcard_reviews

The vector column types are `vector(dim)` (plus HNSW index for dims ≤ 1536)
only when the database is PostgreSQL **and** `PGVECTOR_ENABLED=true`.
Otherwise they are JSON and cosine similarity runs in Python. The environment
variable is read from the process environment (not just a settings object)
because the migration, the ORM column type and retrieval must agree on it.

`0003` copies existing 384-dimension rows from `chunk_vectors` into
`chunk_vectors_384` and drops the old table. Its downgrade recreates
`chunk_vectors` and copies 384-dimension rows back; vectors in other
dimensions have no home in the old schema and are lost on downgrade.

Up and down migrations are tested (`tests/test_migrations.py`, including one
revision, two revisions and back to base). The `vector` extension is shared and is not
dropped on downgrade.

## Frontend (`frontend/`)

React 18 + Vite 5 + TypeScript + Tailwind, with Vitest and React Testing
Library. Auth uses the backend's HttpOnly session cookie. The app never stores
an API key; the key field is write-only, and the two legacy
`studypilot_gemini_*` keys are deleted on start.

Screens: dashboard, AI providers, subjects, documents (upload and processing
status, rename, delete, reprocess, extractive summary), chat, quizzes and
flashcards. The dashboard shows the quiz average, cards due today and weak
topics from `/api/v1/mastery`. Flashcards include the review queue, SM-2
ratings, deck generation, manual cards and review history. The shell has a
sticky sidebar, a `Ctrl+K` command palette, a notification centre (due cards
and weak topics), skeleton loading on the dashboard, and dark, light and system
themes from CSS design tokens. Chat
reads the SSE stream from `POST /api/v1/conversations/{id}/messages` with
`fetch` and shows the server citations. The small SSE parser is in
`src/lib/sse.ts` and has its own tests. The quiz page builds a quiz from the
chosen documents or subject, answers it and shows the saved score, the correct
option and the source page.

```bash
cd frontend
npm install
npm run dev      # http://localhost:5173, proxies /api and /health to 127.0.0.1:8000
npm test
npm run build
```

Set `VITE_BACKEND_URL` to change the proxy target. For a hosted dev preview,
set `VITE_DEV_ALLOWED_HOSTS` to the exact preview hostname (comma separated).
The backend must allow that origin in `ALLOWED_ORIGINS`.

## Known limitations (Phase 2)

- The frontend has no chat, document or citation screens yet; those are next.
- `frontend` providers were tested against a local mock provider, not a live
  vendor API.
- Rate limits, concurrency guard and circuit breaker are per API process, not
  shared across workers.
- `local_embeddings` needs the optional `sentence-transformers` package, which
  is not in `requirements.txt`. Without it the adapter fails honestly with
  `provider_unavailable` ("Local embedding models are not installed").
- Each adapter is tested against a mock transport, not against live vendor
  APIs. Real provider keys were not available for this build.
- Extractive chat remains the default when no provider is configured; summaries
  are still extractive even when a provider is configured.
- The local lexical embedder is lexical, not semantic. OCR is not available;
  scanned PDFs fail with `scanned_or_empty`.
- Login throttling is in memory per process. Upload storage is local disk only.
- Session cookies are `Secure` only when `APP_ENV=production` or
  `SESSION_COOKIE_SECURE=true`; set one of them in production.
- The test client uses Starlette's deprecated `httpx` integration; it emits a
  warning but does not affect results.
