# AGENTS.md

Operating rules for AI agents working in `ecommerce_Django`. Live status lives in `DEVELOPMENT.md`.

## Role & Context Isolation
- Act as **tech lead**: own architecture, diffs, and sign-off. Verify subagent output directly.
- Isolate subagents by domain: `apps/core` + auth, `apps/catalog` + RAG, `apps/orders`, `apps/analytics`, `templates` + `static`.
- Read sibling status (`Chatbot-Engine-Gateway`, `Portfolio`) **only** from `DEVELOPMENT.md`. In sibling repos, you may edit **only** `DEVELOPMENT.md` to keep cross-project status or contracts updated; never inspect or edit other sibling files unless asked.
- Never touch `.claude/*`, never read/commit `.env`, and never edit out-of-scope LLM prompts/SSE/Gemini code (owned by Gateway).

## Verification & Reporting
- On any code, template, CSS/JS, or migration edit, spawn both an independent **Testing/QA subagent** and an independent **Documentation subagent**. Skip on read-only, report-only, and **documentation-only** turns.
- End every iteration with: what changed, unrequested recommendations, and open human decisions.

## Documentation Core
- Allowed docs: `README.md`, `AGENTS.md`, `DEVELOPMENT.md`, `docs/FEATURE_MAP.md`, `DESIGN.md`, and `bruno/README.md`.
- Keep operational scripts (`docs/sql/create_chatbot_readonly_role.sql`). Delete stale memos/audits instead of accumulating them.

## Language & Commits
- **English-only** for code, templates, CSS/JS comments, docstrings, migrations, docs, and Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`).
- Translate stray Spanish only inside files already being edited. Reply in the user's prompt language.

## Commands (Windows PowerShell)
- **Lint (targeted):** `.\venv\Scripts\python.exe -m ruff check <files>`
- **Django check:** `.\venv\Scripts\python.exe manage.py check`
- **Tests (SQLite + DummyCache):** `.\venv\Scripts\python.exe -m pytest -q` (targeted: pass path)
- Avoid `&&`/`||` in PowerShell 5.1; use `;` and check `$LASTEXITCODE`.

## Destructive Guardrails
- NEVER run `python manage.py generate_data` against non-dev databases (wipes catalog, orders, non-superusers).
- NEVER run exploratory or destructive SQL against shared Neon PostgreSQL without explicit user approval.
- NEVER run repo-wide `ruff format` over untouched files.

## Rules & Skills (Auto-Loaded / On-Demand)
- Backend invariants: `.agents/rules/django-architecture.md` (App DAG, 20 internal routes, staff JWT, SQL sandbox, outbox, `revenue` contract).
- Analytics UI rules: `.agents/rules/analytics-ui-vanilla.md` (`DESIGN.md` tokens, Vanilla stack, responsive layout, Figma MCP 5-step workflow).
- Verification & TDD skill: `.agents/skills/verify-feature/SKILL.md` (write failing pytest test before bug fixes; browser checks at `1440x900` & `390x844`).
- Route map: `docs/FEATURE_MAP.md`. Post-edit hook: `.agents/hooks.json` -> `.agents/hooks/post_edit_check.py`.
