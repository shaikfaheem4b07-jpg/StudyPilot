# FEATURE_STATUS.md: StudyPilot AI

Status as of 19 December 2026, after the master brief's Phase 1. Frontend not re-checked in a browser after this change; the frontend was not changed in Phase 1.

**How to read this:** "Verified" means a test in this repository passes and was run for this status. "Implemented" means code exists but was not verified by this run. Earlier statements in this file (before Phase 1) said no backend or tests existed. That was true then. The backend was built from scratch in Phase 1 because the brief's "existing" backend was not in the repository or on any remote branch (user chose "Build the backend from scratch").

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
| Real AI answers with provider citations | Missing | Phase 2 (provider layer). Phase 1 answers are extractive quotes only |
| OCR for scanned PDFs | Missing | Fails honestly with `scanned_or_empty` |
| Shared rate limits / object storage | Missing | Later phases |

## B. Existing frontend features (unchanged in Phase 1)

| Feature | Status | Notes |
|---|---|---|
| Gemini chat (user-supplied key) | Partial | Single-turn only; no streaming; still calls Gemini from the browser |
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
| 1 | Multi-PDF AI Chat | Partial (backend ready; no UI connection, no real AI answer yet) | Phase 2 provider layer, Phase 4 UI |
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

1. Phase 2: provider-agnostic AI layer with conformance tests; replace the extractive-only path behind the existing answer interface; remove the Gemini key from the browser.
2. Then Phase 3: React/Vite frontend foundation, login/register UI, protected routes, and connect it to `/api/v1`.
3. Report numbers (`96.8%`, `3.2%`, `0.94 s`) are still unmeasured. Relabel them as targets now, and replace them with real evaluation output in Phase 8.
