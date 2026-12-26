# DEVELOPMENT.md

Live engineering status, active issues, and cross-repository orientation for `ecommerce_Django`.

> **Context Isolation:** Read sibling-project status ONLY from this file for orientation. In sibling repos, you may edit ONLY `DEVELOPMENT.md` to keep cross-project status/contracts in sync; never scan or edit other sibling files unless explicitly instructed by the user.
>
> **Evidence Rule:** Do not mark an item resolved without passing command/test evidence.

## Completed Baseline (`main` — `364 passed, 9 subtests passed`)

- **Django 5.2.17 LTS upgrade** (from 4.1.2) with compatible DRF (`3.18.0`) and `asgiref` bumps.
- **`pgvector` schema & least-privilege DB role:** Added `ItemEmbedding`, `ProductAttribute`,
  `EmbeddingSyncTask` outbox, widened `Item.title`/`description`, and provisioned
  `docs/sql/create_chatbot_readonly_role.sql` (`chatbot_readonly_role`).
- **Hybrid data ingestion:** Amazon Reviews '23 catalog metadata + statistical `Faker` generator
  (Zipfian suppliers, log-normal prices, Pareto order frequency, seasonality/inflation).
- **20 `/api/v1/internal/` routes** secured with `X-Internal-Secret` and HS256 staff JWT auth for
  the external AI Gateway, including RAG/outbox endpoints, the read-only SQL sandbox, and
  versioned `store/policies` (with `ETag` / conditional `304`).
- **Management Dashboard redesign:** Migrated to the modular Vanilla HTML5/CSS3/JS neutral charcoal
  design system (`DESIGN.md`, `tokens.css`, `layout.css`, `components.css`, `chartTheme.js`).
- **Production storage & API QA:** Fixed `cloudinary_storage` load order and added the `bruno/`
  API collection with CLI/GUI documentation.
- **Stage-A Deterministic Quality Infrastructure** (committed `50131a0`): Added
  `pyproject.toml` (Ruff config), `requirements-dev.txt`, `.agents/hooks.json` +
  `post_edit_check.py` (PostToolUse lint/compile), scoped `.agents/rules/*.md`,
  `.agents/skills/verify-feature/SKILL.md`, `docs/FEATURE_MAP.md`, and consolidated
  `AGENTS.md`, `DEVELOPMENT.md`, and `README.md`.
- **Analytics Portal Migration, Scenario Lab & Order Shipping Cost** (committed `1270564`):
  Migrated `AI Copilot` (`templates/analytics/ai_chat.html`, `static/css/views/ai_chat.css`) to
  the Vanilla charcoal UI, added `Scenario Lab` (`apps/analytics/services/scenario_service.py`,
  `templates/analytics/scenario_lab.html`, `static/css/views/scenario_lab.css`,
  `static/js/scenario_lab.js`), and applied
  `apps/orders/migrations/0003_alter_order_shipping_cost.py` with model/test updates.
- **Storefront `static/js/chat-widget.js` SSE Event-Framing Sync** (committed `d9a387f`):
  Synced the SSE event-framing fix from `Chatbot-Engine-Gateway` (`23c6020`) into the storefront
  widget.

## In Progress (Working Tree — BI Assistant Redesign)

- **Iteration 1 — Canvas, Navigation & Branding** (`templates/analytics/ai_chat.html`,
  `static/css/views/ai_chat.css`):
  - Full-bleed chat canvas (`biChatShell`) with explicit empty (`is-empty` / `biEmptyHero`) vs.
    active (`is-active`) conversation states.
  - Floating rounded composer (`bi-composer-dock` / `bi-composer`) without legacy character
    counter (`charCount`).
  - Collapsible utility & diagnostics drawer (`telemetrySidebar`, collapsed by default) housing
    gateway health, export actions, quick prompts, and session diagnostics.
  - Unified `BI Assistant` naming (replacing legacy `AI Copilot`) and minimalist SVG mark
    (`bi-assistant-icon`).
- **Iteration 2 — Markdown, Sanitization & Smart Table-to-Chart Rendering:**
  - Vendored libraries in `static/js/vendor/`: `marked.min.js` (`v15.0.12`) and `purify.min.js`
    (`DOMPurify 3.2.5`).
  - Added `static/js/bi_assistant_renderer.js`: GFM parsing (`gfm: true`) with strict `DOMPurify`
    `SANITIZE_CONFIG` allowlist, `Title_Snake_Case`-only category slug formatting
    (`TITLE_SNAKE_CASE_RE`), smart table-to-chart eligibility (2–15 rows, 1 metric at a time via
    `bi-chart-metric-select`, automatic horizontal bars for `> 6` rows or long labels),
    data-driven allowed chart types (`bar`, `line`, `doughnut` — no `pie`), and `ChartTheme`
    integration.
  - Updated `static/css/views/ai_chat.css` with editorial response typography and hover/focus
    floating table actions (`.table-floating-actions`, replacing `.table-toolbar`).
  - Updated `templates/analytics/ai_chat.html` to load the vendored scripts and renderer module
    and throttle SSE streaming renders (`STREAM_RENDER_INTERVAL_MS = 80`, `scheduleStreamRender`).
  - Updated `tests/test_analytics_chat.py` with Iteration 1/2 template and branding contract checks
    plus Node.js regression tests for markdown rendering, category slug hygiene, smart chart
    eligibility/styling, and XSS sanitization.

## Prioritized Stage-B Backlog

1. **P1 — Resolve `revenue` Naming Contract** across `kpi_service.py` (*Order Revenue*) vs.
   `query_engine_service.py` / `margins_service.py` (*Product Revenue*) in coordination with
   `Chatbot-Engine-Gateway`.
2. **P1 — Per-Product Sales Ranking (`hallazgo-D`):** Add `"product"` dimension support on
   `/api/v1/internal/analytics/query/` or `sort_by` (`units`/`revenue`) on
   `/api/v1/internal/analytics/margins/` for best-seller queries without raw SQL fallback.
3. **P2 — Migrate `simulator.html`** off legacy Bootstrap 5 compatibility in
   `templates/analytics/base_analytics.html` onto the Vanilla charcoal design system.
4. **P2 — Dead Code & Duplicate Cleanup:**
   - Remove shadowed `apps/analytics/services.py` (package `apps/analytics/services/` wins).
   - Remove 12 unused duplicate templates under `templates/catalog/` and `templates/orders/`, plus
     legacy `templates/analytics/forecast.html`.
   - Remove or wire unused CBVs (`CreateProductView`, `EditProductView`, `AboutView`,
     `ProfileView`, `EditProfileView`).
   - Rename Spanish route/view `agregar_imagen` (`apps/orders/urls.py`) with redirect/test update.
5. **P3 — Incremental Ruff Debt Cleanup:** Address baseline findings surfaced by `ruff check`
   module-by-module alongside feature work (never via blind repo-wide formatting).

## Shared Contracts with `Chatbot-Engine-Gateway`

- **20 `/api/v1/internal/*` routes** (`apps/core/internal_urls.py` == `INTERNAL_ENDPOINT_METHODS`),
  including `GET store/policies/` (`ETag` / `If-None-Match` -> `304 Not Modified`, sourced from
  `apps/core/data/store_policies.md`).
- **`hallazgo-D`:** Coordinated per-product ranking contract before Gateway tool exposure.
- **`revenue` semantics:** Do not rename JSON keys unilaterally; note external Power BI also maps
  Django `PAID` status to `PROCESSING`.
- **Auth contract:** Native `is_staff`/`is_superuser` HS256 JWT booleans (no custom `role` strings).
- **`chat-widget.js`:** Storefront SSE event-framing fix synced (`d9a387f`) with Gateway
  reference (`23c6020`).

## Ecosystem Snapshot (Sibling Projects — Read-Only Orientation)

- **`Chatbot-Engine-Gateway`:** FastAPI + Gemini multi-agent microservice (11 tools consuming
  `/api/v1/internal/`, SSE streaming, Redis memory, `slowapi`, 3-layer fail-closed auth; **690
  pytest + 5 Node SSE tests** passing on `fix/agent-isolation-and-routing`, CI workflow added).
  Stage-B plan moves `EcommerceAgent` policies onto `GET /api/v1/internal/store/policies/` and
  drops hardcoded fallbacks. Includes `chat-widget.js` SSE event-framing fix (`23c6020`).
- **`Portfolio`:** React 19 + Vite 8 + Tailwind v4 SPA on GitHub Pages showcasing this platform
  and embedding the `portfolio` AI widget. Completed `404.html` (`aa705b8`), `chat-widget.js` SSE
  fix (`5802f41`), copy/metrics cleanup (`e5ca642`), bilingual EN/ES i18n, and **0 `oxlint`
  warnings** + CI lint gate (`cc49be7`). Google Doc `"Portfolio Context (Portfolio)"` updated
  (2026-12-26). Remaining tech debt: partial Spanish copy in remaining case studies, hardcoded UI
  strings/hex values, duplicate `id: 5` in `web-scraping.js`, no Vitest suite.
