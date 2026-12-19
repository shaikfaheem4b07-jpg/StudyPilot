# FEATURE_STATUS.md: StudyPilot AI

Status as of 19 December 2026, after the master brief's Phase 7. The new React frontend was checked in a browser against a running backend with a local mock provider; no live vendor API was called.

**How to read this:** "Verified" means a test in this repository passes and was run for this status. "Implemented" means code exists but was not verified by this run. Earlier statements in this file (before Phase 1) said no backend or tests existed. That was true then. The backend was built from scratch in Phase 1 because the brief's "existing" backend was not in the repository or on any remote branch (user chose "Build the backend from scratch").

## Phase 7 test evidence (ran 19 December 2026)

| Check | Command | Result |
|---|---|---|
| Frontend unit/component tests | `npm test` (in `frontend/`) | 69 passed in 12 files |
| Typecheck + production build | `npm run build` (in `frontend/`) | passed |
| Browser: command palette | Vite dev server and running backend, existing account | `Ctrl+K` opened the palette with focus in the search box, `flash` + `Enter` went to `/flashcards`, `Escape` closed it, a search with no match showed `No commands match that search.` |
| Browser: notifications | Same setup | The bell showed a count and the panel listed only real data: `Biology mastery is 50% - Below 60%` |
| Browser: light/dark | Same setup, toggled from the header and from the palette | The document theme and colours changed; the choice stayed after a reload (`studypilot_theme=dark`) |
| Browser: skeletons | Delayed `GET /api/v1/quizzes` by 2.5 s | 23 skeleton blocks and the `Loading dashboard` status showed before the data |
| Browser: contrast | Measured computed colours in both themes | Body text 16.5:1 (light) / 18.8:1 (dark); muted text on cards 7.6:1 / 6.6:1; primary button 5.7:1 / 5.7:1 |
| Browser: mobile | 390 px viewport | No horizontal scroll (scroll width equalled client width); the palette fit in the viewport |
| Secret in browser | `localStorage` keys | only `studypilot_theme` |

### Phase 7 features

| Feature | Status | Notes |
|---|---|---|
| Design tokens | Verified | CSS variables for background, surface, card, line, ink, muted, primary, accent, cyan and status tones; Tailwind classes read them |
| Light/dark/system themes | Verified | Saved in `studypilot_theme`; a small inline script applies the choice before first paint; the system setting is followed while the choice is `system` |
| Command palette | Verified | `Ctrl+K` or `Cmd+K`; filters pages and theme commands; arrow keys, `Enter` and `Escape` work |
| Notifications | Verified | Built only from due cards and weak topics that the API returns; says so when there are none |
| Skeletons | Verified | Shimmer placeholders on the dashboard with a polite loading status |
| Sidebar shell | Verified | Sticky sidebar with active route marker, top bar, user block and sign out |
| Notification history and read state | Missing | The panel has no stored events, so it shows the current state only |
| A human tone in chat | Verified for extractive mode | The answer opens with a plain intro, quotes the evidence, and ends with one next step. Provider answers use a tutor-style system prompt with a direct opening, short paragraphs and an optional check question; the prompt is not checked against a live model |
| Empty/error states everywhere | Partial | Existing page-level errors stay; no shared empty-state component |

## Phase 6 test evidence (ran 19 December 2026)

| Check | Command | Result |
|---|---|---|
| Backend tests (SQLite) | `../.venv/bin/python -m pytest -q` (in `backend/`) | 233 passed |
| Frontend unit/component tests | `npm test` (in `frontend/`) | 57 passed in 10 files |
| Typecheck + production build | `npm run build` (in `frontend/`) | passed |
| Migration up/down | `tests/test_migrations.py` | up, one, two and three revisions down and back up, back to base and up |
| Browser flow: deck and review | Vite dev server, uvicorn, SQLite, existing subject and PDF | generated a 5-card `Deck: Biology`, revealed an answer, rated `Good`, saw `Next review in 1 day.`, then rated the other cards (`Again`, `Again`, `Good`, `Good`) |
| Browser flow: history and mastery | Same setup | review history listed all 5 reviews with ratings and deck names; deck showed `0 due now`; dashboard showed `Biology | Quiz 2/5 - good reviews 3/5 - 0 cards due | 50%` under Weak topics and `Cards due today: 0` |
| Secret in browser | `localStorage` and `sessionStorage` | empty |

### Phase 6 features

| Feature | Status | Notes |
|---|---|---|
| Flashcard deck generation | Verified | Fill-the-blank cards from verbatim document sentences, scoped by chosen documents or a subject; 5 to 50 cards; deterministic for the same request |
| Manual cards | Verified | Add a card with your own question and answer; delete a card (its reviews go with it) |
| SM-2 scheduling | Verified | Unit tests cover the first interval, the 6-day step, interval growth by ease, ease changes, a failure reset and the 1.3 ease floor |
| Review history | Verified | Every review stores the rating, interval, ease and due date; history shows card, deck, rating, time and next interval |
| Daily review queue | Verified | Due cards across all decks, oldest due first, limited and ordered by `due_at` |
| Weak-topic list | Verified | Mastery per subject from quiz answers and successful reviews; sorted weakest first; dashboard lists topics below 60% with evidence counts |
| Cards due today | Verified | Sum of due cards across the user's decks |
| AI-written flashcards | Missing | Only extractive generation is built; no provider is used |
| Adaptive quiz difficulty | Missing | Not built; quizzes keep a fixed count |

## Phase 5 test evidence (ran 19 December 2026)

| Check | Command | Result |
|---|---|---|
| Backend tests (SQLite) | `../.venv/bin/python -m pytest -q` (in `backend/`) | 223 passed |
| Frontend unit/component tests | `npm test` (in `frontend/`) | 51 passed in 9 files |
| Typecheck + production build | `npm run build` (in `frontend/`) | passed |
| Migration up/down | `tests/test_migrations.py` | up, one revision down and up, two revisions down and up, back to base and up |
| Browser flow: quiz | Vite dev server, uvicorn, SQLite, existing subject and uploaded PDF | generated 5 questions from `photosynthesis.pdf`, answered all, saw `2 / 5 correct (40%)`, the correct option and `Source: photosynthesis.pdf, page 2` |
| Browser flow: dashboard | Same setup | quiz average card showed `40%` and `1 attempt saved`; saved quiz row showed `best 40% - last 40%` |
| Secret in browser | `localStorage` and `sessionStorage` | empty |

### Phase 5 features

| Feature | Status | Notes |
|---|---|---|
| Extractive quiz generation | Verified | Fill-the-blank questions from verbatim sentences on ready document pages; same request gives the same quiz; 3 to 20 questions |
| Answer key stays on the server | Verified | Quiz detail returns prompt, options, file and page only; the correct option and explanation arrive after submission |
| Server-side scoring and saved attempts | Verified | One attempt per submission; best and last percentage per quiz; attempts and answers stored in the database |
| Subject and document scope | Verified | A quiz can use chosen documents or all ready documents in a subject; foreign documents and subjects return 404 |
| Honest failures | Verified | `no_ready_documents`, `not_enough_content`, `document_not_ready`, `incomplete_answers`, `duplicate_answer`, `unknown_question` |
| Quiz screens | Verified | Generate form, question cards, result view with explanations and source pages, saved list with stats, delete |
| Real quiz stats on the dashboard | Verified | Average of the best score per quiz and the number of saved attempts |
| AI-written quiz questions | Missing | Only extractive generation is built; no provider is used |
| Flashcards and spaced repetition | Done in Phase 6 | See the Phase 6 evidence above |

## Phase 4 test evidence (ran 19 December 2026)

| Check | Command | Result |
|---|---|---|
| Frontend unit/component tests | `npm test` (in `frontend/`) | 45 passed in 8 files |
| Typecheck + production build | `npm run build` (in `frontend/`) | passed |
| Browser flow: subjects, upload, extractive chat | Vite dev server, uvicorn, SQLite, local mock provider | created a subject, uploaded a 2-page PDF with that subject, changed to `ready`, asked a question, saw the streamed extractive answer with a page citation |
| Browser flow: provider chat and citations | Same setup, mock OpenAI-compatible profile as default | streamed answer `Photosynthesis converts light energy into chemical energy [S1].` with source file and page 1 |
| Browser flow: document summary | Same setup | extractive summary showed 4 sentences with page numbers and the extractive note |
| Secret in browser | `localStorage` and `sessionStorage` after the flows | empty |
| Live vendor provider | not run | no live vendor key was available; the mock provider only checks the protocol |

### Phase 4 features

| Feature | Status | Notes |
|---|---|---|
| Chat UI with streaming answers | Verified | `POST /conversations/{id}/messages` read as SSE over `fetch`; tokens render as they arrive; Stop aborts the request |
| Citations in chat | Verified | Server-assigned markers, file name, page number and snippet under each answer; no citation is made in the browser |
| Extractive mode and refusals | Verified | Extractive badge and honest flags (`no_documents`, `insufficient_evidence`, `provider_error`, `context_trimmed`, `invalid_citations_removed`) |
| Document upload | Verified | PDF file plus optional subject; upload limit and type errors come from the API; status list polls while a job is `queued` or `processing` |
| Document actions | Verified | Rename, delete, reprocess and extractive summary with page numbers |
| Subject screens | Verified | Create, rename, delete; owner-scoped by the backend |
| Conversation management | Verified | Create with selected documents, open, edit the document selection, delete |
| SSE parser tests | Verified | Covers split chunks, split event markers, CRLF, comments and final flush |
| Quizzes UI | Done in Phase 5 | See the Phase 5 evidence above |
| Flashcards UI | Missing | Later phase |

## Phase 3 test evidence (ran 19 December 2026)

| Check | Command | Result |
|---|---|---|
| Frontend unit/component tests | `npm test` (in `frontend/`) | 23 passed in 4 files |
| Typecheck + production build | `npm run build` (in `frontend/`) | passed |
| Browser flow against a live backend | Vite dev server, uvicorn, SQLite, local mock OpenAI-compatible provider | register, sign out, protected-route redirect, sign in, add/default/test/models/delete profile all worked |
| Secret in browser | Browser `localStorage` and `sessionStorage` after add and test | empty |
| Legacy page source scan | `index.html` after cleanup | no Gemini key storage, key input, key modal or Gemini API call remains |

### Phase 3 features

| Feature | Status | Notes |
|---|---|---|
| React + Vite + TypeScript + Tailwind frontend (`frontend/`) | Verified | Router, auth context, layout, design tokens; dev and preview proxy `/api` and `/health` to the backend |
| Login and register UI | Verified | Browser-tested; password minimum 8 characters and confirmation checked in the UI |
| Protected routes | Verified | `/` and `/ai-providers` redirect to `/login` after sign out |
| Connection to `/api/v1` | Verified | HttpOnly cookie auth with `credentials: include`; `/health/ready` status on the dashboard |
| AI provider settings UI | Verified | Adapter catalog and presets, add profile, write-only key, test, models, set/unset default, delete; deployment-wide profiles read-only |
| Gemini key removed from the browser | Verified | New app never stores keys; it deletes the two legacy `studypilot_gemini_*` keys on start; `index.html` no longer stores, reads or sends a key and runs demo answers only |
| Live vendor provider test from the UI | Not done | A local mock provider was used; no live vendor key was available |
| Chat, document upload and citations UI | Done in Phase 4 | See the Phase 4 evidence above |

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
| Frontend Gemini key removal | Done in Phase 3 | New app stores no keys; legacy `index.html` no longer stores or sends one (see Phase 3 evidence) |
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

## B. Frontend features

### New app (`frontend/`, Phase 3)

| Feature | Status | Notes |
|---|---|---|
| Login, register, sign out | Verified | Browser-tested against the backend |
| Protected routes | Verified | Redirect to `/login` when the session is gone |
| Dashboard | Verified | Account, profile count, chat mode, readiness, display-name update |
| AI provider settings | Verified | Add, test, models, set/unset default, delete; keys write-only and never in browser storage |
| Chat with streaming and citations | Verified | Browser-tested with the mock provider and in extractive mode |
| Documents (upload, status, rename, delete, reprocess, summary) | Verified | Browser-tested; processing status polls until the job finishes |
| Subjects (create, rename, delete) | Verified | Browser-tested |
| Quizzes (generate, take, score, history) | Verified | Browser-tested; extractive generation from ready documents; attempts saved |
| Flashcards with SM-2 reviews | Verified | Browser-tested; deck generation, review queue, history and weak topics |
| Mastery per subject | Verified | Combines quiz answers and reviews; shown on the dashboard |
| Design tokens and light/dark themes | Verified | Tokens in CSS variables; choice saved in the browser |
| Command palette | Verified | `Ctrl+K`; filters navigation and theme commands |
| Notifications | Verified | Shows due cards and weak topics from the API |
| Skeleton loading | Verified | Dashboard placeholders during the first load |
| Accessibility | Partial | Labels and landmarks exist; no full audit |

### Legacy prototype (`index.html`)

| Feature | Status | Notes |
|---|---|---|
| Offline demo (3 topics, quizzes) | Implemented | Demo answers only; no API call |
| Gemini key storage or live Gemini call | Removed | Older `studypilot_gemini_*` keys are deleted on start |
| Study modes, notes box, quiz, defense deck, poster | Implemented | Static or local only; not connected to the backend |
| Report numbers (96.8%, 3.2%, 0.94 s) | Unmeasured | Hard-coded in the static report; still needs real evaluation output |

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

1. Phase 8: exam predictor, mind maps and formula solver (each needs its own evidence and limits).
2. Verify adapters against at least one live provider key when available (mock transport is not a live check). Move rate limits/breaker to a shared store before running several API workers.
3. Report numbers (`96.8%`, `3.2%`, `0.94 s`) are still unmeasured. Relabel them as targets now, and replace them with real evaluation output in Phase 8.
