# IMPLEMENTATION_ROADMAP.md: StudyPilot AI

## Principles

1. **Never break the live site.** Work on branches, ship through Netlify deploy previews, keep `main` deployable.
2. **Strangler approach.** Build the new app alongside the old one; retire the old page only when the new one matches it.
3. **One vertical slice at a time**, each with UI, API, persistence, permissions, error states, mobile layout, and tests.
4. **Size is relative:** S = a few focused sessions, M = about a week of part-time work, L = multiple weeks. Re-estimate after Phase 2.
5. **Run one phase per Claude Code session.** Give it the phase text below, not the whole 24-part brief.

## Recommended sequence

### Phase 0: Safety net (S)
- Put the project in Git; tag the current version as `v1-prototype`.
- Connect Netlify to the repo; enable deploy previews.
- Add security headers via `netlify.toml`.
- **Exit:** live site unchanged; rollback to the tag works.

### Phase 1: Fix the prototype's real gaps (S)
No new stack yet. Highest value per effort.
- Add conversation memory (send prior turns, with a token cap).
- Per-mode system prompts (a real Socratic mode).
- Quiz: structured JSON output, validation, one retry; escape remaining interpolated strings.
- Raise token limits / handle Gemini "thinking" tokens; read all response parts.
- Move the key to the `x-goog-api-key` header.
- **Make the report honest:** run a small real evaluation (e.g., 20-50 syllabus questions, with and without notes) or relabel the metrics as targets.
- **Exit:** follow-up questions work; quiz failures recover; report matches the code.

### Phase 2: Tooling and componentisation (M)
- Vite + React + TypeScript + compiled Tailwind (removes the Play CDN).
- Port the four tabs 1:1 with the same behaviour; reuse `renderMd`, fallback data, quiz engine.
- Add Vitest + a Playwright smoke test (chat with demo mode, quiz scoring).
- **Exit:** visual and functional parity; faster first load; tests green.

### Phase 3: Backend and auth foundation (M, decision point)
- Choose Path A (FastAPI + Postgres) or Path B (managed backend). See `ARCHITECTURE.md` §4.
- Users, sessions, preferences, audit log, migrations.
- Server-side Gemini proxy (key off the client) behind the provider interface; rate limits; structured errors.
- Keep a "bring your own key" demo path until the proxy is stable.
- **Exit:** register/login works; authorization tests prove one user cannot read another's data.

### Phase 4: Persistence and dashboard (M)
- Save conversations, messages, quiz attempts and scores.
- Dashboard from real data only: streak, study time, quiz average, recent items.
- **Exit:** refresh keeps history; every dashboard number traces to stored rows.

### Phase 5: Multi-PDF chat with citations (L, the flagship feature)
- Upload, validation, private storage, background extraction, page-aware chunks, pgvector.
- Retrieval scoped to selected documents; citations mapped to document and page; "not enough evidence" behaviour.
- Processing status in the UI; delete/rename documents.
- Prompt-injection tests with a hostile PDF.
- **Exit:** answers cite real pages; cross-user access tests pass.

### Phase 6: Flashcards and mastery (M)
- Generate cards from documents; SM-2 scheduling; review history.
- Mastery scores computed from reviews and quiz results; weak-topic list; adaptive difficulty for quizzes.
- **Exit:** daily review queue is correct per SM-2 unit tests.

### Phase 7: Premium shell and design system (M)
- Target palette via tokens, sidebar, command palette (Ctrl+K), notifications, skeletons, empty/error states, light/dark.
- Can start earlier in parallel with Phase 4 if one person owns it.
- **Exit:** contrast and mobile checks pass.

### Phase 8: Exam predictor, mind maps, formula solver (M each)
- Exam predictor needs uploaded past papers; show evidence and confidence; never imply guarantees.
- Mind maps: structured JSON → graph library, saved and editable.
- Formula solver: deterministic maths library for results; AI only explains.

### Later, only after the above is stable
- **Voice tutor:** browser speech APIs first behind an adapter, with text fallback.
- **Gamification:** auditable XP ledger awarded only for verified activity.
- **Presentation maker:** PPTX/PDF export.
- **Career advisor:** reasoning shown; no outcome guarantees.
- **Collaborative rooms:** WebSockets, per-action authorization.
- **Coding lab (highest risk):** run code only in an isolated sandbox with CPU/memory/time/network limits, preferably a hosted execution service; never on the app server.

## Why this order is safest

| Choice | Reason |
|---|---|
| Fix the prototype first | Cheapest improvements; makes the capstone defensible now |
| Tooling before backend | Lets you test the UI in isolation and removes the CDN dependency |
| Auth before any data features | Every later table needs `user_id` ownership |
| PDF chat before breadth | It is the signature feature and exercises storage, jobs, retrieval, and security |
| Risky modules last | Sandboxed code execution and realtime rooms carry the most security burden |

## Scope warning

The brief covers 12 modules. Phases 0-6 already form a complete, defensible product (accounts, persistent study history, cited PDF chat, flashcards, mastery). Treat Phases 8+ as optional extensions; five solid modules beat twelve half-built ones, especially for a viva.

## Risks and mitigations

| Risk | Mitigation |
|---|---|
| Scope creep | Hard stop after Phase 6 unless time remains |
| LLM cost/rate limits | Per-user rate limits, usage logging, demo mode |
| Hallucinated citations | Cite only retrieved chunk IDs; test with unanswerable questions |
| Prompt injection via PDFs | Treat document text as data; adversarial tests |
| Hosting complexity | Decide Path A vs B at Phase 3; document setup in README |
| Regression | Playwright smoke suite from Phase 2 onward |

## Rollback

Every phase merges via pull request with a deploy preview. Rollback = revert the merge or republish the previous Netlify deploy; database changes ship as reversible migrations.
