# ARCHITECTURE.md: StudyPilot AI

## 1. Current architecture (as built, Phase 7)

```mermaid
flowchart LR
  U[Student browser] -->|static files| W[React + Vite app]
  U -->|legacy demo page| P[index.html]
  W -->|/api/v1 + HttpOnly cookie| A[FastAPI backend]
  A --> DB[(SQLite dev / PostgreSQL prod)]
  A -->|server-side encrypted keys| L[AI providers]
```

- `frontend/` is the React + TypeScript + Tailwind app: login/register,
  protected routes, dashboard, AI provider settings, subjects, document
  upload and processing status, chat with streamed answers and citations,
  quizzes with saved scores, and flashcards with reviews.
- The shell (Phase 7) uses design tokens in CSS variables (`src/index.css`,
  `tailwind.config.js`), a `ThemeProvider` for dark, light and system themes, a
  `Ctrl+K` command palette, a notification centre built from due cards and weak
  topics, and skeleton placeholders on the dashboard.
- `backend/app/assessment/` builds fill-the-blank quizzes from verbatim
  document sentences. The answer key stays on the server; attempts and scores
  are stored in `quiz_attempts` and `quiz_answers`.
- `backend/app/study/` builds flashcard decks from the same sentences and
  schedules reviews with SM-2 (`sm2.py`). `flashcard_reviews` keeps the review
  history; `/api/v1/mastery` combines quiz answers and successful reviews per
  subject.
- The backend owns auth, data and provider keys. Keys are encrypted at rest and
  never sent to the browser.
- `index.html` remains a static demo page with sample answers only. It stores
  no API key and calls no provider.

## 2. Target architecture (AI University)

A **modular monolith**: one backend deployable with clear internal module boundaries, plus one web front end. This keeps operations simple while allowing modules to be split later.

```mermaid
flowchart TB
  subgraph Client
    W[React + TypeScript SPA]
  end
  subgraph Backend["Backend (FastAPI modular monolith)"]
    API[API layer /api/v1]
    AUTH[auth]
    DOC[documents + ingestion]
    RET[retrieval]
    CHAT[chat]
    ASM[assessment: quizzes, flashcards]
    LRN[learning profile]
    ANA[analytics]
    AI[AI orchestration]
  end
  subgraph Data
    PG[(PostgreSQL + pgvector)]
    OBJ[(Object storage)]
    RD[(Redis: jobs, rate limits)]
  end
  W --> API
  API --> AUTH & DOC & CHAT & ASM & ANA
  CHAT --> RET --> PG
  DOC --> OBJ
  DOC --> RD
  CHAT & ASM & LRN --> AI --> LLM[Gemini / other providers]
  AUTH & DOC & CHAT & ASM & LRN & ANA --> PG
```

### Layer responsibilities

| Layer | Responsibility |
|---|---|
| Presentation | Components, design tokens, layout shell |
| Frontend application | Routing, data fetching, client state |
| API | Validation (Pydantic), authN/authZ, consistent errors, pagination |
| AI orchestration | Provider adapters, prompt templates, structured output, retries, timeouts, token/cost logging, rate limits |
| Domain services | Business rules (mastery, spaced repetition, XP) kept independent of HTTP |
| Persistence | SQLAlchemy models, migrations (Alembic), row-level ownership checks |
| Infrastructure | Object storage, background jobs, config, logging |

## 3. Keep vs change

| Keep | Change |
|---|---|
| Gemini as first provider | Move calls server-side behind a provider interface |
| Offline demo mode | Keep as "demo mode" and as test fixtures |
| `renderMd` (sanitized Markdown + KaTeX) | Port to a React component |
| Quiz scoring logic | Port to assessment service; persist attempts |
| Dark visual direction | Re-theme to the target palette via design tokens |
| Print/A5 poster | Keep as a separate static page for the capstone |
| Two `localStorage` keys | Read once for migration to the new settings screen |

## 4. Stack decision

The brief prefers React/TypeScript/Tailwind and FastAPI/PostgreSQL/pgvector. The current app has no framework, so adopting this stack is a **new build that reuses assets**, not an in-place edit. Two realistic paths:

| Path | Pros | Cons |
|---|---|---|
| **A. FastAPI + Postgres (as briefed)** | Full control; Python suits PDF/RAG work; matches the brief | You operate auth, storage, jobs, and hosting yourself |
| **B. Managed backend (e.g., Supabase for Postgres + pgvector + auth + storage) with a thin API/functions layer** | Much less infrastructure to build; auth and storage come ready | Less control; some logic lives in functions; vendor coupling |

**Recommendation:** Path A if the goal is to demonstrate backend engineering for the capstone; Path B if the goal is to ship working features sooner. Decide before Phase 3. Either way, keep the module boundaries below.

Netlify serves the front end well. A FastAPI backend needs a separate host (Render, Fly.io, Railway, or similar); verify current pricing and limits before choosing.

## 5. Module boundaries (backend)

`auth` · `users` · `documents` · `retrieval` · `chat` · `assessment` · `learning` · `analytics` · `notifications` · `ai` (orchestration)

Rules: modules talk through service interfaces, never through each other's tables; the `ai` module is the only code that calls an LLM provider; every query is scoped by `user_id` on the server.

## 6. Data model: phased, not all at once

The brief lists ~45 tables. Create them **per phase** so unused tables never exist.

| Phase | Tables |
|---|---|
| Foundation | `users`, `profiles`, `sessions`, `user_preferences`, `audit_logs` |
| Documents/RAG | `documents`, `document_pages`, `document_chunks` (vector column + index), `file_assets`, `conversations`, `messages`, `ai_runs` |
| Assessment | `subjects`, `topics`, `quizzes`, `questions`, `quiz_attempts`, `quiz_answers` |
| Flashcards | `flashcard_decks`, `flashcards`, `flashcard_reviews` |
| Analytics/XP | `study_tasks`, `xp_transactions`, `achievements`, `user_achievements` |
| Later modules | mind maps, coding, presentations, career, solver, rooms, notifications |

Conventions: UUID primary keys, foreign keys with ownership constraints, indexes on `(user_id, created_at)`, migrations for every change, and soft retention rules for uploaded files.

## 7. Retrieval design (Multi-PDF chat)

1. Upload → validate type/size → store privately.
2. Background job extracts text **per page**, chunks with page metadata, embeds, and stores in `document_chunks`.
3. Query → embed → vector search scoped to the user's selected documents → optional rerank.
4. Prompt contains only retrieved chunks with IDs; the model must cite chunk IDs, and the app maps them to document and page. If retrieval is weak, the answer says so.
5. Treat document text as untrusted: it is quoted as data, never as instructions.

## 8. Security baseline

Password hashing (Argon2/bcrypt), short-lived sessions, server-side authorization on every route, rate limiting, upload validation, signed file URLs, CSP and secure headers, audit logs, no secrets or document text in logs, and the API key never leaves the server.

## 9. Design system

Tokens from the brief: background `#080B14`, secondary `#101525`, cards `#151C2E`, primary `#8B5CF6`, blue `#3B82F6`, cyan `#22D3EE`, text `#F8FAFC`, muted `#94A3B8`.

As built: the tokens are CSS variables with RGB channels in `frontend/src/index.css`, and `tailwind.config.js` maps `bg`, `surface`, `card`, `line`, `hover`, `primary`, `accent`, `cyan`, `ink`, `muted`, `err`, `ok` and `warn` to them. A `data-theme="dark|light"` attribute on `<html>` switches the values, so every component is theme-neutral. Measured contrast: body text 16.5:1 (light) and 18.8:1 (dark), muted text on cards 7.6:1 and 6.6:1, primary button 5.7:1 in both themes (the dark theme uses the deeper violet `#7C3AED`).

## 10. Quality gates

Pytest (backend), Vitest + React Testing Library (front end), Playwright (end-to-end). A feature counts as done only when the UI, API, persistence, permissions, error states, mobile layout, and tests all exist and pass.
