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

## In Progress (Working Tree — BI Assistant Redesign, Simulator Overhaul, Portal Polish & Storefront Overhaul)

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
- **Analytics Portal — Final Alignment, Accounting Sync & Polish Pass** (working tree; supersedes
  earlier `Slate-Teal`, `Top 6`, and right-drawer notes above):
  - **Option 2 Global Free Shipping** (`apps/orders/models.py`, `apps/orders/services.py`,
    `apps/analytics/services/generator_service.py`, `templates/checkout.html`,
    `templates/order_summary.html`): Customer checkout charges `$0.00` shipping (`Order.total`),
    while `Order.shipping_cost` remains untouched (zero migrations) as the store-absorbed internal
    Carrier / Fulfillment Cost (`$9.99` domestic / `$29.99` international) for Power BI, ETL, and
    Scenario Lab alignment.
  - **Chrome vs. Data Color Separation** (`DESIGN.md`, `static/css/tokens.css`,
    `static/css/components.css`, `static/css/layout.css`, `static/js/chartTheme.js`,
    `apps/analytics/services/kpi_service.py`): Bone White primary CTAs (`--btn-primary-bg: #F4F4F6`,
    `--btn-primary-text: #09090C`) and neutral silver `--focus-ring`; teal/green removed from UI
    chrome; expanded categorical palette to 8 hues (`--cat-1`–`--cat-8`) + `--cat-other: #6E7385`.
  - **Header Hygiene:** Removed static filler subtitles on `Scenario Lab` and
    `Synthetic Data Simulator` (dynamic period/status subtitle retained on `Management Dashboard`).
  - **Management Dashboard & Title Hygiene** (`apps/analytics/data_ingestion.py`,
    `apps/analytics/services/generator_service.py`, `apps/analytics/services/kpi_service.py`,
    `templates/analytics/dashboard.html`, `static/js/analytics_dashboard.js`): Added
    `PLACEHOLDER_TITLES` filtering (`Untitled Product`, `No Title`, `Untitled`, `None`, `N/A`,
    blank); exposed `unit_cost` and `unit_margin_pct` on Dashboard products (including 0-sale Slow
    Movers, `Unit Cost` column); expanded Dashboard categories to Top 8 + `Other`; updated
    `3M Moving Avg` to render edge-to-edge progressively (including projected MTD endpoint).
  - **Scenario Lab** (`apps/analytics/services/scenario_service.py`,
    `templates/analytics/scenario_lab.html`, `static/css/views/scenario_lab.css`,
    `static/js/scenario_lab.js`): Added inline-editable slider bounds (`hardMin: -95`,
    `hardMax: 500`); renamed labels across UI and Excel/PDF exports to
    `Domestic Carrier Cost` / `International Carrier Cost`; calibrated
    `Black Friday (-15% / High Vol)` preset (`price: -15`, `volume: 110`, `recovery: 15`,
    `repeat: 6`); added `High-Margin SKUs (>45%)` scope (`scope=high_margin`); migrated saved
    scenarios to `localStorage` key `scenario_lab_saved_v2_usd` with a `Clear all` button.
  - **Synthetic Data Simulator** (`apps/analytics/views.py`,
    `templates/analytics/simulator.html`, `static/css/views/simulator.css`,
    `static/js/simulator.js` `?v=2.0`): Returned all populated categories
    (`get_simulator_spotlight_categories(limit=None)`) with search and `All | Modified` filter;
    switched Live Mix donut to global Top 7 + `Other`; wrapped CLI command block; styled
    `Generate Dataset` CTA in Bone White (`btn-ui--primary`).
  - **BI Assistant** (`templates/analytics/ai_chat.html`, `static/css/views/ai_chat.css` `?v=3.2`,
    `tests/test_analytics_chat.py`): Consolidated utilities into the single collapsible left
    sidebar with borderless collapsed-by-default accordions (`Gateway Status`,
    `Export Conversation`, `Session Diagnostics`); removed the right utility drawer
    (`telemetrySidebar`) and sidebar `Quick Prompts`.
- **Storefront 3-Phase Design & UX Overhaul** (working tree; `397 passed, 9 subtests passed`):
  - **Tokens & MDB neutralization** (`static/css/custom_ui.css?v=3`, `templates/base.html`):
    Unified `DESIGN.md` Section 2 tokens (updated with in-place checkout & storefront hygiene
    standards); neutralized MDB purple `.text-secondary`/`.badge-secondary`/`.btn-outline-secondary`,
    muddy `.bg-light`, and neon `.badge-success`; added custom SVG `<select>` chevron (`42px`),
    dark-slate `.checkout-step-badge`, dynamic navbar active underline, per-page
    `{% block title %}`, footer contrast, and mobile bottom clearance for the floating chat widget.
  - **Legacy CSS cleanup:** Removed global `admin_create-1.css`, `log_in-1.css`, and
    `style.min.css` links from `templates/base.html` and deleted orphan `static/css/profile.css`.
  - **Template hygiene (`apps/catalog/templatetags/catalog_tags.py`):** Added `pretty_category`
    and `safe_img_url` filters to eliminate raw underscore category slugs and hardcoded
    `/uploads/` paths across storefront templates.
  - **Catalog, Product & Copy:** White category bar with always-visible mobile search
    (`templates/home.html`); FA 5.11.2 icons, aligned `Ask AI about this product`
    (`askAiAboutProduct`), and mobile image gutter fix (`templates/product.html`); English-only
    copy across `/login/`, `/signup/`, `templates/create_product.html`, and AI prompts.
  - **Cart (`templates/order_summary.html`, `apps/orders/views.py`, `apps/orders/services.py`):**
    2-tier mobile grid (0 horizontal overflow at `390×844`), `@require_POST` + CSRF on
    `-`/`+`/`Remove`/`delete` mutations, `OFF10` placeholder, and coupon `Remove` action
    (`remove_discount_service`).
  - **In-place Checkout (`templates/checkout.html`, `apps/orders/forms.py`, `apps/orders/models.py`,
    `apps/orders/migrations/0004_order_shipping_address_snapshot.py`):** Added
    `CheckoutAddressForm` with `save_to_profile`, immutable `Order` shipping address snapshot
    fields, dynamic domestic/international shipping calculation, and standard Bootstrap 4 radio
    alignment.
  - **Profile (`templates/profile.html`, `templates/edit_profile.html`):** Non-overlapping mobile
    header and inline Django validation error rendering; existing `/agregar_imagen` route preserved.
  - **Browser verification:** Verified on an isolated SQLite fixture at `1440×900` and `390×844`;
    minor headless-webview quirk noted where native `<select>` renders a caret below the box
    despite `appearance: none` and 0 `.caret` DOM nodes.
- **Synthetic Data Simulator P0/P1 Hardening Pass** (`apps/analytics/services/generator_service.py`,
  `apps/analytics/data_ingestion.py`, `apps/analytics/views.py`, `apps/analytics/tests.py`):
  - **Production guardrail & RBAC:** Blocked destructive dataset regeneration in production unless
    `ALLOW_PROD_SIMULATOR=true` (case-insensitive) via `is_simulator_execution_allowed()` (raising
    `PermissionError` / returning HTTP `403`); restricted `POST /analytics/api/simulator-config/`
    and `POST /analytics/api/generate-dataset/` to `is_superuser` (`403` for non-superusers).
  - **Full transactional atomicity & `bulk_create` PKs:** Wrapped database purge and full
    regeneration inside a single `transaction.atomic()` block (all-or-nothing rollback on failure),
    consuming PKs returned directly by `Order.objects.bulk_create()` in `flush_order_chunk()`, and
    invalidating dashboard caches only after commit.
  - **Order, cart, active-item & stock invariants:** Enforced at most one `PENDING` cart per user
    (`ordered_date=None`, historical `start_date` preserved), sequential weighted sampling without
    replacement (`_weighted_sample_without_replacement`) to prevent duplicate `(order, item)` rows,
    sellable pool restricted to `is_active=True` items, stock decremented exclusively by
    `PAID`/`SHIPPED`/`DELIVERED` orders, and `OFF10` discount parity (`min(10.00, subtotal)`) with
    `Order.recalculate_discount()`.
  - **Step 3c N+1 fix:** Preloaded `Item.objects.select_related('category', 'brand')` before
    seeding `EmbeddingSyncTask` rows, eliminating per-item `Brand` queries in `build_embedding_text`
    (covered by `test_h04_no_n_plus_one_brand_queries_in_step_3c`; resolved prior Stage-B backlog `#1`).
  - **Reproducibility & config/cache safety:** Replaced process-global RNG calls with isolated
    `random.Random(seed)` + deterministic multi-locale Faker proxy + optional `reference_date`;
    added strict server-side `validate_simulator_config()` / `_merge_and_validate_config()`
    (HTTP `400` on malformed or out-of-bounds payloads without corrupting `weights_config.json`);
    and guarded `get_amazon_data()` in `data_ingestion.py` against creating or overwriting
    `amazon_ingest_cache.json` when 0 products are ingested.
  - **Distributed lock & status:** Replaced process-local state with multi-worker-safe Django
    cache locking and progress tracking (`SIMULATOR_LOCK_KEY`, `SIMULATOR_STATUS_KEY`), returning
    HTTP `409 Conflict` on concurrent runs and releasing locks in `finally` on both success and
    failure.
  - **Verification:** Full test suite verified at `410 passed, 9 subtests passed`
    (`.\venv\Scripts\python.exe -m pytest -q`), `ruff check` on modified analytics/test files
    (`All checks passed!`), and `manage.py check` (`System check identified no issues (0 silenced).`).
- **Render `collectstatic` WhiteNoise Fix** (`static/js/vendor/purify.min.js`,
  `apps/core/storage.py`, `tests/test_static_collectstatic.py`):
  - Removed the dangling `//# sourceMappingURL=purify.min.js.map` comment from vendored
    `static/js/vendor/purify.min.js` that caused Render's `build.sh` `collectstatic` step to fail
    with `whitenoise.storage.MissingFileError`.
  - Clarified `NonStrictCompressedManifestStaticFilesStorage`'s docstring in `apps/core/storage.py`
    to note that `manifest_strict = False` only covers runtime manifest lookups, not
    `collectstatic` post-processing.
  - Added regression test
    `tests/test_static_collectstatic.py::test_collectstatic_succeeds_with_production_whitenoise_storage`.

## Prioritized Stage-B Backlog

1. **P1 — Per-Account Chat History Isolation (Storefront & BI Assistant):** Adopt the Gateway's per-account session-isolation conventions (2026-12-31) so logging out and signing in with another account on the same browser never shares chat history:
   - **Storefront (`templates/base.html`):** Add `data-user-key="{% if user.is_authenticated %}u_{{ user.id }}{% else %}anon{% endif %}"` to the hosted `chat-widget.js` `<script>` tag (and optionally `data-user-token="<user-jwt>"` for authenticated storefront users so the Gateway also namespaces Redis memory server-side under `u:<user_id>:<session_id>`). The hosted widget automatically namespaces `sessionStorage` keys by `<agent>:<user-key>` (`ai_gateway_session_id:<agent>:<user-key>`, `ai_chat_history_<agent>:<user-key>_<session_id>`), rotates/switches sessions when `user-key` changes, and exposes `window.AiChatWidget.setUserContext({ userKey, userToken })`.
   - **BI Assistant (`templates/analytics/ai_chat.html`):** Namespace the `localStorage` thread store by authenticated user ID (`bi_assistant_threads_v1:u_<user_id>` instead of the shared `bi_assistant_threads_v1`), clear/switch active threads on logout/account switch, and send `Authorization: Bearer <user_token>` if calling `GET/DELETE /api/v1/chat/history/{session_id}`.
   - **Logout hygiene:** Optionally clear legacy unscoped `sessionStorage` keys (`ai_gateway_session_id`, `ai_chat_history_*`) on logout; with `data-user-key` set, switching to `anon` or another `u_<id>` already isolates the feed.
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
7. **P2 — Automated JWT Login Support for Gateway Live Evals (`evals/run_live_evals.py`):**
   Coordinate with `Chatbot-Engine-Gateway` on a dedicated/documented staff JWT login endpoint
   (`DJANGO_LOGIN_URL`) and low-privilege `is_staff=True, is_superuser=False` eval account
   (`EVAL_STAFF_USERNAME` / `EVAL_STAFF_PASSWORD` stored via `.env` / CI secrets, never hardcoded)
   so the Gateway's planned `evals/run_live_evals.py` launcher can mint a fresh short-lived
   `EVAL_STAFF_TOKEN` in memory before running `promptfooconfig.live.yaml`.

## Shared Contracts with `Chatbot-Engine-Gateway`

- **20 `/api/v1/internal/*` routes** (`apps/core/internal_urls.py` == `INTERNAL_ENDPOINT_METHODS`),
  including `GET store/policies/` (`ETag` / `If-None-Match` -> `304 Not Modified`, sourced from
  `apps/core/data/store_policies.md`).
- **`hallazgo-D`:** Coordinated per-product ranking contract before Gateway tool exposure.
- **`revenue` semantics:** Do not rename JSON keys unilaterally; note external Power BI also maps
  Django `PAID` status to `PROCESSING`.
- **Auth contract:** Native `is_staff`/`is_superuser` HS256 JWT booleans (no custom `role` strings).
- **`chat-widget.js` (hosted contract):** Gateway serves the self-contained IIFE bundle (`marked` + `DOMPurify`, zero runtime CDN dependencies) at `GET /widget/chat-widget.js` (`ETag`/`304`, `Cache-Control: public, max-age=300, must-revalidate`, `X-Content-Type-Options: nosniff`). Storefront (`templates/base.html`) embeds `https://ai-agent-gateway-sued.onrender.com/widget/chat-widget.js` with `data-api-url`, `data-agent="ecommerce"`, `data-theme="light"`, `data-lock-agent="true"`, and should add **`data-user-key="u_<user.id>|anon"`** (plus optional **`data-user-token="<jwt>"`**) for per-account history isolation.
- **Per-account session memory contract (Gateway server-side):** When `user_token` validates on `ecommerce` or `analytics`, the Gateway automatically scopes Redis/fallback memory and ownership cookies under `u:<user_id>:<session_id>` (anonymous uses `<session_id>`, with `anon:` prefix guard against `u:` spoofing; `portfolio` never touches Django). `GET/DELETE /api/v1/chat/history/{session_id}` accepts optional `Authorization: Bearer <token>` to resolve the same authenticated scope and returns `404` on cross-account access.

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
