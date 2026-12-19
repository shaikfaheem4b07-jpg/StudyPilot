# FEATURE_STATUS.md: StudyPilot AI

Status as of 19 December 2026, repository at commit `6b25f5a` (tag `v1-prototype`).

**How to read this:** statuses come from inspecting all tracked files and the remote branch list. Nothing has been run in a real browser. No automated tests exist in the repository, so nothing here is marked "Verified".

**Repository check:** there is no backend directory, Python or Node manifest, migration, test file or CI file. Any status below that assumes a backend is therefore **Missing**, not "unverified".

**Shell update since the 5 December audit:** `index.html` now includes a collapsible sidebar, mobile bottom nav, hash routes, a command palette with chat search, a notification centre and light/dark/system themes. It still has no dashboard, login or server persistence.

| Status | Meaning |
|---|---|
| Implemented | Code exists and looks complete for its purpose |
| Partial | Exists but missing important behaviour |
| Missing | Not started |

## A. Existing features

| Feature | Status | Notes |
|---|---|---|
| Gemini chat (user-supplied key) | Partial | Works as single-turn only; no memory, no streaming |
| API key save / test / clear | Implemented | Key stored in `localStorage`; sent in URL query |
| Model selection | Implemented | Updated in v1.1; confirm model names are current |
| Offline demo (3 topics) | Implemented | Keyword matching only |
| Study modes | Partial | Cram/Code add a prompt suffix; Socratic has no distinct prompt |
| Notes grounding ("RAG") | Partial | Pasted text is prepended to the prompt; no retrieval or citations |
| Markdown + LaTeX rendering | Implemented | Added in v1.1, sanitized; needs browser check |
| Copy / read aloud / export transcript | Partial | Read-aloud cut at 400 chars; export loses formatting |
| Quiz generator (3 MCQs) | Partial | Brittle JSON parsing; no persistence of results |
| Defense deck and A5 poster | Implemented | Static; metrics are hard-coded and unverified |
| SEO / social tags / favicon / real QR | Implemented | Added in v1.1 |
| Accessibility | Missing | No ARIA labels |
| Automated tests / CI | Missing | |

## B. AI University modules

| # | Module | Status | Depends on |
|---|---|---|---|
| 1 | Multi-PDF AI Chat | Missing (a paste-notes box exists) | Backend, storage, pgvector (Phase 5) |
| 2 | Adaptive AI Tutor | Missing | Persisted assessments, mastery scores (Phase 6) |
| 3 | AI Exam Predictor | Missing | Past-paper uploads (Phase 8) |
| 4 | Voice AI Tutor | Partial (text-to-speech button only) | Speech-to-text adapter (Later) |
| 5 | Smart Flashcards | Missing | Persistence, SM-2 (Phase 6) |
| 6 | AI Mind Maps | Missing | Graph library, saved maps (Phase 8) |
| 7 | AI Coding Lab | Missing | Isolated code sandbox (Later, highest risk) |
| 8 | AI Presentation Maker | Missing | Export libraries (Later) |
| 9 | AI Career Advisor | Missing | Profile data (Later) |
| 10 | AI Formula Solver | Missing | Deterministic maths library (Phase 8) |
| 11 | Gamification | Missing | XP ledger, verified activity events (Later) |
| 12 | Collaborative Study Rooms | Missing | Auth, WebSockets (Later) |

## C. Platform capabilities

| Capability | Status |
|---|---|
| Backend API | Missing |
| Database and migrations | Missing |
| Authentication and sessions | Missing |
| File storage and background jobs | Missing |
| Analytics dashboard (real data) | Missing |
| Command palette, notifications, responsive sidebar | Implemented (browser-only) |
| Light/dark/system themes | Implemented (browser-only) |
| Dashboard with streak, study time, XP, tasks and widgets | Missing (only a basic Progress page exists) |
| Rate limiting, audit logs, security headers | Missing |
| Deployment pipeline (Git, previews) | Unknown; verify in Netlify |

## D. Next actions

1. Decide whether to build the backend from scratch in this repository or restore it from another source.
2. Until a backend exists, do not start the master brief's Phase 1 (backend/RAG verification) or claim any backend test passes.
3. After that, connect the frontend to the backend and move the provider key off the browser.
