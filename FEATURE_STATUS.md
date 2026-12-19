# FEATURE_STATUS.md: StudyPilot AI

Status as of 19 December 2026, after the master brief's Phase 2. Frontend not re-checked in a browser after this change; the frontend was not changed in Phase 1 or Phase 2.

**How to read this:** "Verified" means a test in this repository passes and was run for this status. "Implemented" means code exists but was not verified by this run. Earlier statements in this file (before Phase 1) said no backend or tests existed. That was true then. The backend was built from scratch in Phase 1 because the brief's "existing" backend was not in the repository or on any remote branch (user chose "Build the backend from scratch").

## Phase 2 test evidence (ran 19 December 2026)

| Configuration | Command | Result |
|---|---|---|
| SQLite | `../.venv/bin/python scripts/test_matrix.py` | 213 passed |
| PostgreSQL 16, JSON vector fallback | `../.venv/bin/python scripts/test_matrix.py` | 213 passed |
| PostgreSQL 16 + pgvector 0.6.2 (HNSW for 384/768/1024/1536) | `../.venv/bin/python scripts/test_matrix.py` | 213 passed |
| Migration 0002 -> 0003 -> 0002 -> head | `tests/test_migrations.py` (in all three runs) | passed |

Provider tests use `httpx.MockTransport`. No live provider API was called; live vendor keys were not available.

### Phase 2 features

| Feature | Status | Notes |
|---|---|---|
| Adapters `openai_compatible`, `anthropic`, `gemini`, `azure_openai`, `local_embeddings`, built-in `local_extractive` | Verified | Adapter registry; no provider imports outside `app/ai/adapters/*`; conformance tests run every HTTP adapter through the same cases |
| Normalised provider errors | Verified | `ProviderAuthError`, `ProviderRateLimited(retry_after)`, `ProviderUnavailable`, `ProviderBadRequest`, `ContextTooLong`; raw upstream bodies never shown |
| Encrypted key storage + rotation | Verified | AES-256-GCM with `APP_ENCRYPTION_KEY`/`APP_ENCRYPTION_KEY_ID`/`APP_ENCRYPTION_PREVIOUS_KEYS`; keys write-only, only `key_last4` returned; `python -m app.ai.rotate_keys` re-encrypts rows |
| Profile API: CRUD, test, models | Verified | Owner-scoped; deployment-wide rows read-only (403); `503 encryption_not_configured` without a master key |
| Resolution order chosen -> user default -> deployment default -> env -> local_extractive | Verified | Chat and embedding defaults are independent per capability |
| Capability fallbacks | Verified | JSON-mode negotiation + one repair retry; non-streaming provider returned as one token event; `ContextTooLong` retried once with dropped history and top 2 chunks (`context_trimmed` flag); vision flag exposed via capabilities |
| Provider chat path with citations | Verified | SSE `meta`/`token`/`done` or `meta`/`error`; server-assigned markers `[S1]..`; unknown markers stripped and flagged `invalid_citations_removed`; failure stores message flagged `provider_error` |
| Prompt-injection isolation | Verified | Document chunks in delimited untrusted data block; forged delimiters neutralised; system prompt forbids following chunk instructions |
| Per-dimension embedding tables + re-embed jobs | Verified | Tables 384/768/1024/1536/3072 (JSON or pgvector `vector(dim)`, HNSW for <=1536); `POST /documents/{id}/reembed`; failure leaves document `ready` with old vectors |
| Multi-space retrieval | Verified | Query embedded once per space present in selected documents; spaces never compared with each other |
| Retries/backoff/circuit breaker/rate limits/budget/ai_runs cost log | Verified | Backoff with jitter, breaker, per-user rate and concurrency limits, monthly token/spend caps, cost known or explicitly unknown; limits are in memory per API process |
| SSRF protection for provider URLs | Verified | HTTPS required in production; credentials in URL rejected; private/loopback/link-local/metadata/multicast/reserved blocked; redirects never followed; URL re-validated on every call |
| Frontend Gemini key removal | Missing | Deferred to Phase 3 (frontend untouched in Phase 2) |
| Live provider calls (real vendor APIs) | Not verified | Only mock-transport conformance tests were run |

## Phase 1 test evidence (ran 19 December 2026)

| Configuration | Command | Result |
|---|---|---|
| SQLite | `../.venv/bin/python -m pytest -q` (in `backend/`) | 66 passed |
| PostgreSQL 16, JSON vector fallback | `../.venv/bin/python scripts/test_matrix.py` | 66 passed |
| PostgreSQL 16 + pgvector 0.6.2 (HNSW) | `../.venv/bin/python scripts/test_matrix.py` | 66 passed |
| Migration up / down / up | `tests/test_migrations.py` (in all three runs) | passed |
| App start | `uvicorn app.main:create_app --factory`, then `GET /health`, `/health/ready`, register | 200 OK |

Test runner output: `66 passed` in each of the three runs (log: `/tmp/studypilot_matrix.log` on the build machine, not committed).

| Status | Meaning |
|---|---|
| Verified | A passing test that I ran covers it |
| Implemented | Code exists and looks complete; no passing test run yet |
| Partial | Exists but missing important behaviour |
| Missing | Not started |

## A. Backend features (Phase 1, `backend/`)

| Feature | Status | Notes |
|---|---|---|
| Registration, login, logout, logout-all, `/auth/me` | Verified | Argon2id hashes, hashed session tokens in DB, HttpOnly `SameSite=Lax` cookie, rotation on login |
| Session expiry / revocation / logout-all | Verified | Expired, revoked or unknown cookies get 401 |
| Login throttling | Verified | In memory per process (5 failures / 15 min by default); not shared across workers |
| Origin/CSRF check on unsafe methods | Verified | Same-origin or `ALLOWED_ORIGINS`; missing/invalid origin gets 403 |
| Security headers, request id, consistent error shape | Verified | CSP, `nosniff`, `X-Frame-Options`, `no-referrer`, `no-store`, `X-Request-ID`; validation errors do not echo input values |
| Profiles (`PATCH /profile`) | Verified | Display name |
| Subjects CRUD, owner-scoped | Verified | Foreign or unknown ids return 404 |
| Second-user isolation across owned routes | Verified | Route walk in `tests/test_ownership.py` expects 404 on every owned route as a second user |
| Audit log | Verified | Stores actions and ids only; test asserts no passwords or emails are logged |
| PDF upload validation (magic bytes, size, empty) | Verified | 415 / 413 / 400 |
| Per-page extraction, page-bound chunking | Verified | Chunks never cross pages and stay verbatim substrings of their page |
| Local lexical embedder (`semantic=False`) | Verified | Hashed bag-of-words, 384 dims, deterministic; lexical, **not** semantic |
| DB-backed job queue, inline and external worker | Verified | Upload queues a job; `JOB_RUNNER=external` stays queued until the worker runs |
| Honest ingestion failures | Verified | Corrupt, encrypted and scanned/empty PDFs fail with a user message and code; never marked ready; summary blocked with 409 |
| Delete / rename / reprocess document | Verified | Delete removes rows and stored file; reprocess rebuilds chunks without duplicates |
| Embeddings stored as JSON or pgvector `vector(384)` + HNSW | Verified | Column and index checked per `PGVECTOR_ENABLED` on PostgreSQL; Python cosine fallback otherwise |
| Hybrid retrieval (vector + keyword, RRF), owner and document scoped | Verified | Relevance gate blocks unrelated questions |
| Citation validation | Verified | Markers come only from retrieved chunks; unknown markers or snippets not on the cited page are stripped and flagged |
| SSE streaming chat, persisted conversations and messages | Verified | Events: `meta`, `token`, `done`; extractive mode labelled; provider/model recorded |
| Refusal on weak or missing evidence | Verified | Flags `insufficient_evidence` / `no_documents`, empty citations, refusal text |
| Extractive summary with page references | Verified | Verbatim sentences with page numbers; 409 until the document is ready |
| Document search (`GET /api/v1/search`) | Verified | Lexical hybrid search; never returns other users' chunks |
| Registered health / readiness endpoints | Verified | Readiness checks DB and storage, reports pgvector state |
| Reversible Alembic migrations | Verified | Up, down to base, one-revision down, up again |
| Real AI answers with provider citations | Verified (mock providers) | Phase 2: provider chat path with citation validation; extractive mode remains the default when no provider is configured. No live vendor API was called |
| OCR for scanned PDFs | Missing | Fails honestly with `scanned_or_empty` |
| Shared rate limits / object storage | Missing | Later phases |

## B. Existing frontend features (unchanged in Phase 1)

| Feature | Status | Notes |
|---|---|---|
| Gemini chat (user-supplied key) | Partial | Single-turn only; no streaming; still calls Gemini from the browser (unchanged in Phase 2) |
| API key save / test / clear | Implemented | Key stored in `localStorage`; sent in URL query |
| Model selection | Implemented | Confirm model names are current |
| Offline demo (3 topics) | Implemented | Keyword matching only |
| Study modes | Partial | Cram/Code add a prompt suffix; Socratic has no distinct prompt |
| Notes grounding ("RAG") | Partial | Pasted text is prepended to the prompt; no retrieval or citations |
| Markdown + LaTeX rendering | Implemented | Sanitized; needs browser check |
| Quiz generator (3 MCQs) | Partial | Brittle JSON parsing; no persistence of results |
| Defense deck and A5 poster | Implemented | Static; metrics are hard-coded and unverified |
| Command palette, notifications, responsive sidebar, themes | Implemented (browser-only) | |
| Dashboard with streak, study time, XP, tasks and widgets | Missing | Only a basic Progress page exists |
| Login/register UI, connection to backend | Missing | Phase 3 |
| Accessibility | Missing | No ARIA labels |

## C. AI University modules (master brief Section 6)

| # | Module | Status | Depends on |
|---|---|---|---|
| 1 | Multi-PDF AI Chat | Partial (backend provider layer ready with mock-tested adapters; no UI connection; extractive default without a provider) | Phase 4 UI, live provider check |
| 2 | Adaptive AI Tutor | Missing | Provider layer, persisted assessments (Phase 6) |
| 3 | AI Exam Predictor | Missing | Past-paper uploads (Phase 7) |
| 4 | Voice AI Tutor | Partial (browser text-to-speech button only) | Speech adapter (Phase 10) |
| 5 | Smart Flashcards | Missing | SM-2 (Phase 6) |
| 6 | AI Mind Maps | Missing | Graph library (Phase 7) |
| 7 | AI Coding Lab | Missing | Isolated sandbox (Phase 12) |
| 8 | AI Presentation Maker | Missing | Export libraries (Phase 10) |
| 9 | AI Career Advisor | Missing | Career profiles (Phase 11) |
| 10 | AI Formula Solver | Missing | Deterministic maths library (Phase 7) |
| 11 | Gamification | Missing | XP ledger (Phase 9) |
| 12 | Collaborative Study Rooms | Missing | Auth, WebSockets (Phase 11) |

## D. Next actions

1. Phase 3: React/Vite frontend foundation, login/register UI, protected routes, AI provider settings UI (add/test profiles), and connect it to `/api/v1`; remove the Gemini key from the browser.
2. Verify adapters against at least one live provider key when available (mock transport is not a live check). Move rate limits/breaker to a shared store before running several API workers.
3. Report numbers (`96.8%`, `3.2%`, `0.94 s`) are still unmeasured. Relabel them as targets now, and replace them with real evaluation output in Phase 8.
