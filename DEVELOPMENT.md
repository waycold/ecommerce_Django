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

## In Progress (Working Tree — BI Assistant Redesign, Simulator Overhaul & Portal Polish / Data Integrity Pass)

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
- **Phase 3 — Synthetic Data Simulator Visual Unification & QoL Overhaul**
  (`templates/analytics/simulator.html`, `static/css/views/simulator.css`,
  `static/js/simulator.js` `?v=1.0`):
  - Migrated off inline CSS/JS and Bootstrap utility classes onto scoped Vanilla assets following
    `DESIGN.md`: borderless tonal-elevation `.surface-card` split grid
    (`minmax(0, 2.15fr) minmax(0, 1fr)` with sticky right rail, stacking at `<= 1024px`), custom
    `.range-slider` controls, zero glowing gradient bars, and unified `ChartTheme` donut (6
    categorical colors + `--cat-other`, `cutout: '72%'`, disabled floating tooltip, hover
    slice/legend dimming, largest-remainder integer normalization to `100%`).
  - Added 4 one-click presets (`Balanced E-Commerce`, `Heavy Pareto (80/20)`,
    `High Inflation Stress`, `Global Expansion`) with `Custom` badge; strict `100%` hard caps on
    `Sales Weight` (T1–T4) and `Catalog %` (T1–T3, auto-calculated locked `Long Tail`); defensive
    normalization for loaded configs exceeding `100%`; 4-segment stacked
    `Sales Weight Distribution` bar with `Fill Long Tail (+X%)` and `Normalize to 100%` actions;
    balanced `2×2` `Engine Attributes` grid with `> 1,000` web-cap warning and inline seed
    `Randomize`; copyable dynamic CLI block (`python manage.py generate_data --seed <seed>`);
    6 `.info-tip` methodology popovers; and completion toast with `View Dashboard →` link.
  - Restored local/gitignored `apps/analytics/data/weights_config.json` baseline
    (`tier_4_long_tail.sales_weight: 0.05`, sum `1.00`, `monthly_inflation: 0.005`, empty
    `Beauty_and_Personal_Care` removed).
  - Preserved existing backend endpoints (`/analytics/api/simulator-config/`,
    `/analytics/api/generate-dataset/`, `/analytics/api/generation-progress/`) and verified
    `invalidate_dashboard_cache()` clears both Dashboard and Scenario Lab caches
    (`apps/analytics/tests.py::test_invalidate_dashboard_cache_clears_dashboard_and_scenario_lab`).
  - `templates/analytics/base_analytics.html` still retains Bootstrap 5 until `ai_chat.html`
    finishes migrating.
- **Analytics Portal Multi-Subagent Polish & Data Integrity Pass** (working tree; full `pytest`
  count and `1440×900` / `390×844` browser checks **pending**):
  - **Phase 0A — Global Tokens & Chart Theme** (`DESIGN.md`, `static/css/tokens.css`,
    `static/css/layout.css`, `static/css/components.css`, `templates/analytics/base_analytics.html`,
    `static/js/chartTheme.js`): Upgraded text tokens to WCAG AA (`#F4F4F6`, `#B4B4C0`, `#888896`),
    monochrome Icon Rail active state (`2px` `#F4F4F6` left indicator), neutral `#D4D4DC` sliders,
    institutional Slate-Teal brand accent (`--accent-brand: #2E7D73`, hover `#389488`) scoped to
    CTAs/focus rings only, purposeful data colors (`#26A69A` Revenue, `#E09F3E` Orders, `#34B37E`
    Profit, `#E05260` Negative, `#64748B` Baseline), 6-color categorical palette + `--cat-other:
    #6E7385`, `createDiagonalHatchPattern()`, and `formatCompactCurrencyFixed()`.
  - **Phase 0B — Data Science & Integrity Fixes:**
    - `apps/analytics/data_ingestion.py`: `parse_price()` regex handling ranges and commas.
    - `apps/analytics/services/generator_service.py`: category-conditioned USD fallback (clamped
      `$5–$250`, removing legacy ARS `$50k` cap), `0 < cost < price`, `OFF10` (`$10.00`) coupon,
      `start_date` backfill matching `ordered_date`, weighted Tier-1 selection, optional
      `num_users` parameter.
    - `config/settings/base.py`: `DOMESTIC_SHIPPING_COST = Decimal('9.99')` and
      `INTERNATIONAL_SHIPPING_COST = Decimal('29.99')`.
    - `apps/orders/models.py`, `apps/orders/services.py`, `templates/orders/order_summary.html`:
      added `OFF10` (`$10.00`) coupon and updated storefront hint while keeping `OFF500`
      backward-compatible.
    - `apps/analytics/management/commands/generate_data.py`: added `--users` CLI flag.
    - `apps/analytics/services/kpi_service.py`: `Coalesce('ordered_date', 'start_date')` + `cat_q`
      scoping for `Abandonment Rate` on all ranges (including `latest`), exposed `prior_aov`, and
      updated `CATEGORICAL_PALETTE` (6 colors).
    - `apps/analytics/services/scenario_service.py`: classify domestic vs. international shipping
      via `user__profile__country` (fallback to threshold only when profile country is absent).
    - `apps/analytics/views.py`: `get_simulator_spotlight_categories(limit=6)` for Top 6 populated
      categories and exposed `prior_aov` in Dashboard JSON.
    - `apps/analytics/services/etl_service.py`: intentionally retained all order statuses so the
      `'Order Status'` column supports downstream reporting and abandonment tracking.
    - `tests/test_data_integrity.py`: added 11 regression tests.
  - **Phase 1 — Portal Views Polish (4 views):**
    - *Management Dashboard* (`dashboard.html`, `dashboard.css`, `analytics_dashboard.js`):
      differentiated `Revenue` (Teal bars), `Orders` (Amber line + area + dashed MTD segment), and
      `Gross Profit` (Emerald bars over ghosted Revenue backdrop); 3M dashed moving average; dynamic
      header micro-summary (`Avg` · `Peak`); 45° diagonal hatch MTD on Dashboard & Product Drawer
      with `animation: false`; aligned `AOV` vs. `prior_aov` and `"Paid, shipped & delivered orders"`
      subtitle.
    - *Scenario Lab* (`scenario_lab.html`, `scenario_lab.css`, `scenario_lab.js`): balanced `2×2`
      lever grid with side-by-side shipping sub-grid; `maxBarThickness: 76` on Profit Bridge; Saved
      Scenarios never highlight negative deltas green and format compact currency to 1 decimal
      (`-$6.0M`); edge-case guards (`M0 <= 0`, `R0 === 0`, negative profit stack labels).
    - *Synthetic Data Simulator* (`simulator.html`, `simulator.css`, `simulator.js`): seamless
      inline `DM Mono` inputs without native spinners, monochrome `#D4D4DC` sliders,
      `--accent-brand` on `Generate Dataset`, compact left-aligned Engine Attributes inputs, idle
      `100%` / `N categories` Donut center state, dynamic Top 6 populated categories, and dynamic
      `--seed` + `--users` CLI command.
    - *BI Assistant* (`ai_chat.html`, `ai_chat.css`, `bi_assistant_renderer.js`,
      `tests/test_analytics_chat.py`): removed floating top-right icons, added collapsible `250px`
      left conversation history sidebar (`localStorage` `bi_assistant_threads_v1`, `New Chat`, footer
      diagnostics trigger), replaced trap/obsolete starter prompts (`"Summarize the latest complete
      month's KPIs"` & `"Which categories have the lowest profit margin right now?"`), and preserved
      the calm minimalist empty state.

## Prioritized Stage-B Backlog

1. **P1 — Fix N+1 Query in `generate_data` Step `3c` (`EmbeddingSyncTask` seeding):**
   `apps/analytics/services/generator_service.py` line 298 loads `items_db` with
   `Item.objects.select_related('category').order_by('id')` (missing `'brand'`), while
   `build_embedding_text(item)` (`apps/catalog/models.py` line 46) accesses `item.brand.name`
   for every item—triggering ~2,000+ sequential `SELECT` round-trips against remote Neon
   PostgreSQL (observed stalling for 7+ minutes). Fix: change to
   `select_related('category', 'brand')`.
2. **P1 — Resolve `revenue` Naming Contract** across `kpi_service.py` (*Order Revenue*) vs.
   `query_engine_service.py` / `margins_service.py` (*Product Revenue*) in coordination with
   `Chatbot-Engine-Gateway`.
3. **P1 — Per-Product Sales Ranking (`hallazgo-D`):** Add `"product"` dimension support on
   `/api/v1/internal/analytics/query/` or `sort_by` (`units`/`revenue`) on
   `/api/v1/internal/analytics/margins/` for best-seller queries without raw SQL fallback.
4. **P2 — Remove Legacy Bootstrap 5 from `base_analytics.html`:** `simulator.html` is migrated
   onto the Vanilla charcoal design system (working tree); retain Bootstrap 5 in
   `templates/analytics/base_analytics.html` until `ai_chat.html` finishes migrating.
5. **P2 — Dead Code & Duplicate Cleanup:**
   - Remove shadowed `apps/analytics/services.py` (package `apps/analytics/services/` wins).
   - Remove 12 unused duplicate templates under `templates/catalog/` and `templates/orders/`, plus
     legacy `templates/analytics/forecast.html`.
   - Remove or wire unused CBVs (`CreateProductView`, `EditProductView`, `AboutView`,
     `ProfileView`, `EditProfileView`).
   - Rename Spanish route/view `agregar_imagen` (`apps/orders/urls.py`) with redirect/test update.
6. **P3 — Incremental Ruff Debt Cleanup:** Address baseline findings surfaced by `ruff check`
   module-by-module alongside feature work (never via blind repo-wide formatting).

## Shared Contracts with `Chatbot-Engine-Gateway`

- **20 `/api/v1/internal/*` routes** (`apps/core/internal_urls.py` == `INTERNAL_ENDPOINT_METHODS`),
  including `GET store/policies/` (`ETag` / `If-None-Match` -> `304 Not Modified`, sourced from
  `apps/core/data/store_policies.md`).
- **`hallazgo-D`:** Coordinated per-product ranking contract before Gateway tool exposure.
- **`revenue` semantics:** Do not rename JSON keys unilaterally; note external Power BI also maps
  Django `PAID` status to `PROCESSING`.
- **Auth contract:** Native `is_staff`/`is_superuser` HS256 JWT booleans (no custom `role` strings).
- **`chat-widget.js` (hosted contract):** Gateway serves the self-contained IIFE bundle (`marked` + `DOMPurify`, zero runtime CDN dependencies) at `GET /widget/chat-widget.js` (`ETag`/`304`, `Cache-Control: public, max-age=300, must-revalidate`, `X-Content-Type-Options: nosniff`). Storefront (`templates/base.html`) now embeds `https://ai-agent-gateway-sued.onrender.com/widget/chat-widget.js` with `data-api-url="https://ai-agent-gateway-sued.onrender.com"`, `data-agent="ecommerce"`, `data-theme="light"`, and `data-lock-agent="true"`; `static/js/chat-widget.js` remains on disk pending optional cleanup.

## Ecosystem Snapshot (Sibling Projects — Read-Only Orientation)

- **`Chatbot-Engine-Gateway`:** FastAPI + Gemini multi-agent microservice (12 tools consuming
  `/api/v1/internal/`, SSE streaming, Redis memory, `slowapi`, 3-layer fail-closed auth; **706+
  pytest + 5 Node SSE + 14 frontend tests**, plus `+4 new widget/Docker tests` for the hosted
  `GET /widget/chat-widget.js` endpoint). Storefront (`templates/base.html`) now loads the hosted
  bundle; `static/js/chat-widget.js` remains on disk pending optional cleanup.
- **`Portfolio`:** React 19 + Vite 8 + Tailwind v4 SPA on GitHub Pages showcasing this platform
  and embedding the `portfolio` AI widget. Completed `404.html` (`aa705b8`), `chat-widget.js` SSE
  fix (`5802f41`), copy/metrics cleanup (`e5ca642`), bilingual EN/ES i18n, and **0 `oxlint`
  warnings** + CI lint gate (`cc49be7`). Google Doc `"Portfolio Context (Portfolio)"` updated
  (2026-12-26). Remaining tech debt: partial Spanish copy in remaining case studies, hardcoded UI
  strings/hex values, duplicate `id: 5` in `web-scraping.js`, no Vitest suite.
