# FEATURE_STATUS.md: StudyPilot AI

Status as of 5 December 2026, baseline `index.html` v1.1.

**How to read this:** statuses come from code reading and a JavaScript syntax check. Nothing has been run in a real browser, and no automated tests exist, so nothing here is marked "Verified".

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
| Command palette, notifications, responsive sidebar | Missing |
| Light/dark themes | Missing |
| Rate limiting, audit logs, security headers | Missing |
| Deployment pipeline (Git, previews) | Unknown; verify in Netlify |

## D. Next actions

1. Confirm whether a Git repository or other project files exist.
2. Phase 0: Git checkpoint and Netlify linkage.
3. Phase 1: conversation memory, per-mode prompts, quiz hardening, honest evaluation.
4. Decide backend Path A or B before Phase 3.
