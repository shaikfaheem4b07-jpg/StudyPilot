# PROJECT_AUDIT.md: StudyPilot AI

Audit date: 5 December 2026 (original audit). Re-verified 19 December 2026.
Baseline audited: `index.html` v1.1 (92 KB) in the original audit. The repository now contains a later, larger `index.html`.

## Re-verification, 19 December 2026 (commit `6b25f5a`, tag `v1-prototype`)

I inspected every tracked file and the remote branch list. The repository has 6 tracked files: `index.html` and four Markdown documents. It has no `studypilot-backend` folder, no Python or Node manifest, no migrations, no tests, no CI configuration and no `studypilot-backend` code on any remote branch.

| Claimed or assumed state | What the repository contains |
|---|---|
| FastAPI backend, SQLAlchemy, Alembic, PostgreSQL, Argon2id auth, 30 passing tests | **Absent.** None of these files exist. The 30-test claim cannot be checked or reproduced from this repository. |
| Document/RAG backend with unfinished tests | **Absent.** There is no backend or RAG test suite to finish or run. |
| `index.html` is a 92 KB v1.1 file without app shell | **Stale.** `index.html` is 117,367 bytes and 1,893 lines. It appends a v2 shell: collapsible sidebar, mobile bottom nav, hash routes, Ctrl/Cmd+K command palette with chat search, notification centre, and light/dark/system themes. |
| Dashboard with streak, study time, XP, tasks and widgets | **Absent.** The shell has a Progress page only: stored quiz attempts, average, best score and session question count. |
| Login UI and server-backed data | **Absent.** All data is in browser `localStorage`. |
| Gemini key removed from the browser | **Not done.** The key is still stored as `studypilot_gemini_key` and sent as the `?key=` URL query parameter. |
| Report and poster numbers are measured | **Not done.** 96.8% accuracy, 3.2% hallucination and 0.94 s latency remain hard-coded and unmeasured. |

The original audit below remains useful for the core chat, quiz, report and poster code. Its statements about navigation, themes, notifications and command palette are superseded by this re-verification. The current `index.html` still uses Tailwind Play CDN, sends most features through one Gemini call, and has no backend connection.

## Phase 1 backend, 19 December 2026 (built from scratch)

The brief said a backend with 30 passing auth tests and a written (unverified) document/RAG suite existed. No such code was in the repository or on any remote branch (see the re-verification below). With the user's approval ("Build the backend from scratch"), Phase 1 now adds `backend/`:

- FastAPI app factory (`app.main:create_app`), SQLAlchemy 2.0 models, Alembic migrations, SQLite for development and PostgreSQL 16 for production.
- Argon2id passwords, hashed server-side sessions in HttpOnly `SameSite=Lax` cookies, rotation on login, logout-all, login throttling, Origin/Referer CSRF check on unsafe methods, security headers, request ids, consistent error shape.
- Profiles, owner-scoped subjects, audit log (actions and ids only; no secrets, passwords or emails).
- Documents: PDF magic-byte and size validation, private local storage, DB-backed job queue (inline and external worker), per-page extraction, page-bound chunks, local lexical hashed embedder (`semantic=False`, 384 dims), embeddings stored as JSON or pgvector `vector(384)` with HNSW index when `PGVECTOR_ENABLED=true` on PostgreSQL, hybrid retrieval (vector + keyword, RRF), relevance gate, citation validation, extractive answers and summaries, SSE streaming chat with persisted conversations, rename/delete/reprocess, search, health and readiness endpoints.
- Unsupported or unsafe input fails honestly: corrupt, encrypted and scanned/empty PDFs get a failure code and message, are never marked ready, and summaries return 409 until a document is ready.

### Phase 1 test results (ran 19 December 2026)

| Configuration | Result |
|---|---|
| SQLite | 66 passed |
| PostgreSQL 16.2, JSON vector fallback (`PGVECTOR_ENABLED=false`) | 66 passed |
| PostgreSQL 16.2 + pgvector 0.6.2, `vector(384)` + HNSW (`PGVECTOR_ENABLED=true`) | 66 passed |

Reliability note: the test PostgreSQL cluster comes from the `pgserver` dev dependency (PostgreSQL 16.2 binaries, UTF-8, pgvector 0.6.2). `backend/scripts/test_matrix.py` creates a fresh UTF-8 database for each mode and runs the whole suite; migration up/down/up is part of every run. The app was also started with uvicorn (`app.main:create_app --factory`): `/health`, `/health/ready` and registration returned 200.

### Still not done after Phase 1

- No AI provider layer yet (Phase 2): chat answers are extractive quotes in a labelled extractive mode, not model output.
- The local embedder is lexical, not semantic; there is no OCR; login throttling is in memory per process; upload storage is local disk only.
- The frontend is still `index.html` only: not connected to the backend, no login UI, Gemini key still in `localStorage` and URL query, report/poster numbers still unmeasured.
- The master brief's Phase 1 was "finish and verify the document/RAG backend tests". The "existing" backend could not be finished because it did not exist; it was rebuilt from scratch instead, with the user's approval.

## Phase 2 AI layer, 19 December 2026

Phase 2 adds a provider-agnostic AI layer to `backend/` and replaces the extractive-only chat path behind the same conversations API (extractive mode remains the default when no provider is configured):

- Adapters: `openai_compatible` (OpenAI, OpenRouter, Groq, Ollama, ...), `anthropic`, `gemini`, `azure_openai`, `local_embeddings` (optional `sentence-transformers`), plus built-in `local_extractive`. No provider code outside `app/ai/adapters/*`.
- Encrypted profile keys: AES-256-GCM with `APP_ENCRYPTION_KEY`, key id rotation via `APP_ENCRYPTION_PREVIOUS_KEYS` and `python -m app.ai.rotate_keys`; keys are write-only and only `key_last4` is returned.
- Profile API (`/api/v1/ai/*`): CRUD, test, model list, adapter catalog; owner-scoped; deployment-wide profiles read-only for users; SSRF validation of base URLs on save and on every call; redirects not followed.
- Chat: provider streaming (SSE), untrusted document chunks in a delimited data block, server-assigned citation markers validated after streaming, retry once on `ContextTooLong` with trimmed prompt, retryable-error retry with backoff before any token, safe `error` event and stored `provider_error` message.
- Embeddings: per-dimension vector tables 384/768/1024/1536/3072 (JSON fallback, pgvector `vector(dim)` + HNSW for <=1536 because pgvector 0.6.2 lacks `halfvec`); `POST /api/v1/documents/{id}/reembed` with atomic vector replacement; multi-space retrieval.
- Limits and logs: per-user rate limit, concurrency guard, per-provider circuit breaker (all in memory per API process), monthly token/spend caps, `ai_runs` cost log with `cost_known=false` when the model has no price entry.

### Phase 2 test results (ran 19 December 2026)

| Configuration | Result |
|---|---|
| SQLite | 213 passed |
| PostgreSQL 16.2, JSON vector fallback (`PGVECTOR_ENABLED=false`) | 213 passed |
| PostgreSQL 16.2 + pgvector 0.6.2, `vector(dim)` + HNSW (`PGVECTOR_ENABLED=true`) | 213 passed |

All provider tests used `httpx.MockTransport`; no live vendor API was called. Migration `0003` copies existing 384-dim rows into `chunk_vectors_384` and drops `chunk_vectors`; downgrade recreates the 384-only table (vectors in other dimensions are lost on downgrade).

### Still not done after Phase 2

- Adapters are verified against mock transports only, not live vendor APIs.
- Rate limits, concurrency guard and circuit breaker are per API process; move them to a shared store before running several API workers.
- Summaries remain extractive even when a provider is configured.
- The local embedder is lexical, not semantic; no OCR; login throttling in memory per process; upload storage on local disk only.

### Phase 3 frontend, 19 December 2026

Phase 3 adds `frontend/`: a React 18 + Vite 5 + TypeScript + Tailwind app with
login/register, protected routes, a dashboard, and AI provider settings (add,
test, models, default, delete). It talks to `/api/v1` with the HttpOnly session
cookie. Provider keys are write-only and are never stored in browser storage;
the app deletes the legacy `studypilot_gemini_*` keys on start.

The legacy `index.html` no longer stores, reads or sends a Gemini key. Its key
modal, key test, key status code and Gemini API call were removed; it now uses
demo answers only. Static report and poster text is unchanged.

Evidence: frontend `npm test` 23 passed; `npm run build` passed; a browser run
against uvicorn + SQLite + a local mock OpenAI-compatible provider completed
register, sign out, protected redirect, sign in, and add/default/test/models on
a profile, with empty browser storage. No live vendor API was called.

### After Phase 4 and Phase 5

- Chat (streamed answers and citations), document upload, subject screens,
  quizzes with saved scores and real quiz stats on the dashboard are now in
  the new frontend and were checked in a browser against a local mock provider.
- Flashcards, SM-2 reviews, the daily queue, review history and a weak-topic
  list are now built and were checked in a browser (Phase 6).
- The React app now has a design-token shell with dark, light and system
  themes, a `Ctrl+K` command palette, a notification centre and dashboard
  skeletons (Phase 7).
- Report/poster numbers remain unmeasured and hard-coded.
- The new frontend's provider test used a local mock provider, not a live vendor API.

---

## Original audit (5 December 2026)

Baseline audited: `index.html` (v1.1, 92 KB), which is the original upload plus the fixes applied earlier in this conversation.

## 0. Scope and limits of this audit

**What exists:** one HTML file (HTML + inline CSS + one inline `<script>` block) and a live deployment at `https://studyaipilot.netlify.app`.

**What I was not given, so it is not audited:**
- A Git repository, folder structure, `package.json`, backend code, database, or migrations
- Netlify settings (`netlify.toml`, build command, environment variables, Git linkage)
- Browser-level runtime testing. The sandbox has no browser and blocks the CDNs, so findings come from code reading and a JavaScript syntax check (passes), not from clicking through the app.

If a larger repository exists, send it and Sections 2-4 and 7 should be re-run. Everything below is true of the single file.

## 1. Inventory

| Area | What it contains |
|---|---|
| Header | Brand, API status pill, "Connect Gemini API Key" button |
| Tab 1: AI Study Chat | Mode cards (Socratic / Exam Cram / Code & Trace / RAG), notes box, prompt chips, chat, Copy / Speak / Export |
| Tab 2: Quiz Generator | Topic + difficulty, 3-question MCQ drill, scoring, confetti |
| Tab 3: Academic Defense | Static capstone report sections, architecture SVG, results table, team matrix |
| Tab 4: A5 Poster | Static printable poster (`@media print`) |
| Data | `SYLLABUS_FALLBACK_DB` (3 topics) and `getFallbackQuiz()` for offline demo |

## 2. Frontend and backend technologies

| Layer | Technology | Notes |
|---|---|---|
| Frontend | Vanilla JS, HTML, Tailwind **Play CDN** | No framework, no build step, no TypeScript |
| Libraries (CDN) | marked 12.0.2, DOMPurify 3.1.6, KaTeX 0.16.11, Phosphor icons 2.1.1, canvas-confetti 1.6.0, Google Fonts (Inter, JetBrains Mono) | Pinned in v1.1 |
| Backend | **None** | The browser calls Google directly |
| Hosting | Netlify static hosting (inferred from the URL) | Settings not visible |

## 3. Database and authentication

- **Database:** none. 
- **Authentication:** none. There are no users, sessions, or roles.
- **Persisted data:** only two `localStorage` keys: `studypilot_gemini_key` and `studypilot_gemini_model`.
- **Existing user data to preserve:** effectively nothing server-side. Any new version should keep reading those two keys so current users aren't forced to re-enter them.

## 4. AI integrations

| Item | Current behaviour |
|---|---|
| Provider | Google Gemini via `generativelanguage.googleapis.com/v1beta/models/{model}:generateContent` |
| Key handling | User pastes their own key; stored in `localStorage`; sent as a URL query parameter |
| Models offered | `gemini-2.5-flash` (default), `gemini-2.5-pro`, `gemini-2.5-flash-lite` (replaced retired 1.5 entries in v1.1; verify names against Google's current list) |
| System prompt | One `SYSTEM_INSTRUCTION` used for every mode |
| Modes | Cram and Code append a one-line suffix; Socratic and RAG add nothing distinct |
| "RAG" | Pasted notes are prepended to the prompt. There is no PDF upload, chunking, embedding, retrieval, or citation |
| Conversation memory | **None.** `AppState.chatHistory` is declared but never used; every request sends a single user message |
| Streaming | None |
| Offline fallback | Keyword match to 3 canned answers and canned quizzes |

## 5. Findings: broken features, errors, and risks

Severity: **H** = affects correctness or credibility, **M** = likely to cause visible failures, **L** = polish.

| # | Sev | Finding | Where | Recommended fix |
|---|---|---|---|---|
| 1 | H | **No conversation memory.** Follow-ups like "explain step 2" lose context. | `callGeminiAPI`, `AppState.chatHistory` | Send prior turns in `contents` with a token cap |
| 2 | H | **Report/poster claims exceed the code.** The deck describes an embedding/retrieval RAG pipeline and measured metrics (96.8% accuracy, 3.2% hallucination, 0.94 s, 50-question evaluation). The code does prompt-stuffing and measures nothing. | Defense tab, poster | Either run a real evaluation and record it, or reword as targets/expected results. Be ready to explain this in the viva |
| 3 | H | **API key lives in the browser** and travels in the URL query string. Any XSS or shared device exposes it, and it blocks multi-user features. | `callGeminiAPI`, `saveApiKey` | Short term: use the `x-goog-api-key` header. Long term: backend proxy with server-side key |
| 4 | M | Unescaped values in `innerHTML` (`topic`, `err.message`) in the quiz generator. | `generateLiveQuiz` | Escape with the existing `escapeHtml` |
| 5 | M | **Gemini 2.5 "thinking" tokens can consume the 2048 output limit**, causing truncated or empty replies and quiz-JSON parse failures. | `generationConfig.maxOutputTokens` | Raise the limit and/or set a thinking budget; use `responseMimeType: "application/json"` with a schema for quizzes |
| 6 | M | Quiz JSON parsing is brittle (strips fences, `JSON.parse`, no validation or retry). | `generateLiveQuiz` | Schema-constrained output + validation + one retry |
| 7 | M | Only the first response part is read. | `callGeminiAPI` | Join all text parts |
| 8 | M | Inline `onclick` handlers with interpolated text (`escapeJsString`) are fragile. | `renderBotMessage` | Event delegation with `data-` attributes |
| 9 | M | Nothing persists: chats, quiz results, and scores vanish on refresh. | App-wide | Local persistence first (IndexedDB), then server DB |
| 10 | M | Tailwind Play CDN compiles CSS in the browser; it is intended for prototyping. | `<head>` | Build static CSS (Vite/Tailwind CLI) |
| 11 | L | Socratic mode has no Socratic prompt of its own. | `setMode`, `SYSTEM_INSTRUCTION` | Per-mode system instructions |
| 12 | L | Read-aloud truncates at 400 characters; transcript export uses `innerText` and loses Markdown. | `speakText`, `exportChatMarkdown` | Chunked speech; export stored Markdown |
| 13 | L | No ARIA labels on icon-only buttons; focus handling in modal untested. | HTML | Accessibility pass |
| 14 | L | No tests, linting, CI, or error reporting. | n/a | Add with the build tooling |
| 15 | L | One 92 KB file mixes markup, styles, data, and logic. | n/a | Split into modules when a build step is added |

**Already fixed in v1.1:** KaTeX math rendering (including doubled-backslash demo formulas), DOMPurify on chat output, escaping of quiz question/explanation text, real QR code, SEO/OG/favicon tags, font loading, pinned and deferred scripts, single `<h1>`, retired model names, temperatures aligned with the report (0.3 / 0.7).

## 6. Reusable assets

| Asset | Reuse value |
|---|---|
| `callGeminiAPI` wrapper | Becomes the first provider adapter in the AI orchestration layer |
| `renderMd` (math-safe, sanitized Markdown) | Reuse as-is in a React component |
| `SYLLABUS_FALLBACK_DB`, `getFallbackQuiz` | Seed content, offline demo mode, and test fixtures |
| Quiz state engine (`selectQuizOption`, `evaluateTotalScore`) | Port to the assessment module; add persistence |
| `showToast` | Pattern for the toast system |
| Mode/system-prompt concept | Basis for per-mode prompt templates |
| Print stylesheet and A5 poster markup | Keep for the capstone deliverable |
| Visual language (dark slate + indigo, rounded cards) | Starting point for the design system |

## 7. Deployment configuration

- Netlify static site; no `netlify.toml`, build step, redirects, or security headers visible to me.
- **To verify in the Netlify dashboard:** Is the site connected to a Git repo? Are deploy previews on? Are there environment variables or functions?
- **Recommended:** connect to Git, add security headers (CSP, `X-Content-Type-Options`, `Referrer-Policy`), and protect the production branch.

## 8. Missing functionality (against the AI University vision)

Not present at all: accounts, database, backend API, PDF upload/processing, vector retrieval with citations, adaptive learner profile, exam predictor, voice input (speech-to-text), flashcards and spaced repetition, mind maps, coding lab, presentation maker, career advisor, formula solver, gamification, study rooms, dashboard with real analytics, automated tests, notifications.

Present in basic form: chat tutoring, notes grounding (paste only), quizzes (no persistence), text-to-speech.

## 9. Summary

StudyPilot today is a polished single-page **prototype**: a good front end over one API call. That is a solid base for a capstone, but it is not yet a platform. The largest gaps are persistence, a server, and the honesty of what the report claims versus what the code does. See `IMPLEMENTATION_ROADMAP.md` for the safest order of work.
