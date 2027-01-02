# DEVELOPMENT.md

Live engineering status, active issues, and cross-repository orientation for `ecommerce_Django`.

> **Context Isolation:** Read sibling-project status ONLY from this file for orientation. In sibling repos, you may edit ONLY `DEVELOPMENT.md` to keep cross-project status/contracts in sync; never scan or edit other sibling files unless explicitly instructed by the user.
>
> **Evidence Rule:** Do not mark an item resolved without passing command/test evidence.

## Completed Baseline (`main` — `431 passed, 9 subtests passed`)

- **Django 5.2.17 LTS upgrade** (from 4.1.2) with compatible DRF (`3.18.0`) and `asgiref` bumps.
- **`pgvector` schema & least-privilege DB role:** Added `ItemEmbedding`, `ProductAttribute`,
  `EmbeddingSyncTask` outbox, widened `Item.title`/`description`, and provisioned
  `docs/sql/create_chatbot_readonly_role.sql` (`chatbot_readonly_role`).
- **Hybrid data ingestion:** Amazon Reviews '23 catalog metadata + statistical `Faker` generator
  (Zipfian suppliers, log-normal prices, Pareto order frequency, seasonality/inflation).
- **21 `/api/v1/internal/` routes** secured with `X-Internal-Secret` and HS256 staff JWT auth for
  the external AI Gateway, including `POST auth/login/` & `auth/validate-token/`, RAG/outbox
  endpoints, the read-only SQL sandbox, and versioned `store/policies` (with `ETag` / conditional
  `304`).
- **Management Dashboard redesign:** Migrated to the modular Vanilla HTML5/CSS3/JS neutral charcoal
  design system (`DESIGN.md`, `tokens.css`, `layout.css`, `components.css`, `chartTheme.js`).
- **Production storage & API QA:** Fixed `cloudinary_storage` load order and added the `bruno/`
  API collection with CLI/GUI documentation.
- **Stage-A Deterministic Quality Infrastructure** (`50131a0`): Added `pyproject.toml` (Ruff
  config), `requirements-dev.txt`, `.agents/hooks.json` + `post_edit_check.py`, scoped
  `.agents/rules/*.md`, `.agents/skills/verify-feature/SKILL.md`, `docs/FEATURE_MAP.md`, and
  consolidated `AGENTS.md`, `DEVELOPMENT.md`, and `README.md`.
- **Analytics Portal Migration, Scenario Lab & Order Shipping Cost** (`1270564`): Migrated
  `BI Assistant` and added `Scenario Lab` with `0003_alter_order_shipping_cost.py`.
- **Storefront 3-Phase Design & UX Overhaul** (`bf96c22`): Unified `DESIGN.md` storefront tokens
  (`static/css/custom_ui.css?v=3`), neutralized MDB overrides, added `catalog_tags.py`
  (`pretty_category`, `safe_img_url`), mobile-safe cart with `@require_POST` + CSRF, in-place
  checkout (`0004_order_shipping_address_snapshot.py`), and hosted Gateway `chat-widget.js` embed.
- **Analytics Portal Polish, Accounting Sync, BI Assistant & Simulator Overhaul**
  (`51a940e`, `7e19faa`, `63ceacc`, `1f087a0`):
  - Full-bleed `BI Assistant` with vendored `marked.min.js` + `purify.min.js`, smart table-to-chart
    rendering (`bi_assistant_renderer.js`), and consolidated left history/utilities sidebar.
  - Vanilla charcoal `Synthetic Data Simulator` (`simulator.css`, `simulator.js`) with P0/P1
    hardening (`ALLOW_PROD_SIMULATOR` production guardrail, `is_superuser` RBAC, single-transaction
    atomicity, Step 3c `select_related` N+1 fix, isolated RNG, cache locking/409).
  - Option 2 Global Free Shipping (`$0.00` customer shipping, internal carrier cost preserved on
    `Order.shipping_cost`), Bone White chrome vs. 8-hue data palette, `PLACEHOLDER_TITLES` hygiene,
    and Scenario Lab inline bounds + `High-Margin SKUs (>45%)` scope.
- **Render `collectstatic` WhiteNoise Fix** (`38d69be`): Removed dangling `sourceMappingURL` in
  `static/js/vendor/purify.min.js` and added `tests/test_static_collectstatic.py`.
- **P1 Backlog & Live Eval JWT Support (`431 passed, 9 subtests passed`):**
  - **Legacy local widget labeling (`static/js/chat-widget.js`):** Retained temporarily on disk
    with an explicit `LEGACY / DEPRECATED LOCAL IMPLEMENTATION` top banner so contributors do not
    confuse it with the hosted bundle loaded from `Chatbot-Engine-Gateway` in `templates/base.html`.
  - **P1 #1 — Per-Account Chat History Isolation:** Storefront (`templates/base.html`) passes
    `data-user-key="u_<user.id>|anon"` and authenticated `data-user-token="<user_jwt_token>"`
    (Option B: browser + server-side Redis isolation) plus logout cleanup resetting
    `sessionStorage` and `window.AiChatWidget.setUserContext`; BI Assistant
    (`templates/analytics/ai_chat.html`) namespaces `localStorage` threads
    (`bi_assistant_threads_v1:u_<id>`) and `sessionStorage` per user ID without migrating legacy
    shared threads, purges stale unscoped session keys on init, and sends best-effort
    `DELETE /api/v1/chat/history/{session_id}` with `Authorization: Bearer` on thread deletion.
  - **P1 #2 — Additive `revenue` Contract & Reconciliation (Non-Breaking):** Preserved all
    existing JSON keys across `kpi_service.py`, `query_engine_service.py`, and `margins_service.py`,
    adding `revenue_basis` (`product_subtotal` vs. `order_total`), `product_revenue`,
    `order_revenue`, and `total_discounts` on `/api/v1/internal/analytics/metrics/` plus
    `revenue_reconciliation` on `/api/v1/internal/analytics/query/`.
  - **P1 #3 — Per-Product Sales Ranking (`hallazgo-D`):** Added `group_by=product` and optional
    `sort_by=revenue|units|orders|profit` on `GET /api/v1/internal/analytics/query/`, plus
    `order_by=units_desc|units_asc` and shorthand `sort_by=units|revenue|profit|margin` on
    `GET /api/v1/internal/analytics/margins/`.
  - **P2 #6 — Automated Staff JWT Login for Gateway Live Evals (`evals/run_live_evals.py`):**
    Added route #21 `POST /api/v1/internal/auth/login/` (`internal_auth_login`, protected by
    `X-Internal-Secret`, minting `1–60` min HS256 JWTs, default `30`, returning `access`/`token`,
    `token_type`, `expires_in`, `user`; `401` invalid/inactive, `403` non-staff) and idempotent
    `python manage.py ensure_eval_staff_user` reading `EVAL_STAFF_USERNAME`/`EVAL_STAFF_PASSWORD`
    (refuses to modify existing superusers).

## Prioritized Stage-B Backlog

1. **P2 — Remove Legacy Bootstrap 5 from `base_analytics.html`:** `simulator.html` is migrated
   onto the Vanilla charcoal design system; retain Bootstrap 5 in
   `templates/analytics/base_analytics.html` until `ai_chat.html` finishes migrating.
2. **P2 — Dead Code & Duplicate Cleanup:**
   - Remove shadowed `apps/analytics/services.py` (package `apps/analytics/services/` wins).
   - Remove 12 unused duplicate templates under `templates/catalog/` and `templates/orders/`, plus
     legacy `templates/analytics/forecast.html`.
   - Remove or wire unused CBVs (`CreateProductView`, `EditProductView`, `AboutView`,
     `ProfileView`, `EditProfileView`).
   - Rename Spanish route/view `agregar_imagen` (`apps/orders/urls.py`) with redirect/test update.
   - Optionally remove legacy `static/js/chat-widget.js` once static integrity tests migrate.
3. **P3 — Incremental Ruff Debt Cleanup:** Address baseline findings surfaced by `ruff check`
   module-by-module alongside feature work (never via blind repo-wide formatting).

## Shared Contracts with `Chatbot-Engine-Gateway`

- **21 `/api/v1/internal/*` routes** (`apps/core/internal_urls.py` == `INTERNAL_ENDPOINT_METHODS`),
  including `GET store/policies/` (`ETag` / `If-None-Match` -> `304 Not Modified`, sourced from
  `apps/core/data/store_policies.md`) and `POST auth/login/` (documented `DJANGO_LOGIN_URL` for
  `evals/run_live_evals.py` to mint short-lived `EVAL_STAFF_TOKEN` in memory using
  `X-Internal-Secret` + `EVAL_STAFF_USERNAME` / `EVAL_STAFF_PASSWORD`).
- **`hallazgo-D` (ready for Gateway tool wiring):**
  - `GET /api/v1/internal/analytics/query/` supports `group_by=product` and
    `sort_by=revenue|units|orders|profit` (plus `date_from`, `date_to`, `limit`).
  - `GET /api/v1/internal/analytics/margins/` supports `order_by=units_desc|units_asc` and
    shorthand `sort_by=units|revenue|profit|margin`.
- **`revenue` semantics (resolved additively):** Do not rename existing JSON keys (`monthly_revenue`,
  `revenue`, `total_revenue`); consume `revenue_basis` (`product_subtotal` vs. `order_total`) plus
  `product_revenue`, `order_revenue`, and `total_discounts` (and `revenue_reconciliation` on
  `/analytics/query/`) to disambiguate Order Revenue vs. Product Revenue when coupons apply. Note
  external Power BI also maps Django `PAID` status to `PROCESSING`.
- **Auth contract:** Native `is_staff`/`is_superuser` HS256 JWT booleans (no custom `role` strings).
- **`chat-widget.js` (hosted contract):** Gateway serves the self-contained IIFE bundle (`marked` + `DOMPurify`, zero runtime CDN dependencies) at `GET /widget/chat-widget.js` (`ETag`/`304`, `Cache-Control: public, max-age=300, must-revalidate`, `X-Content-Type-Options: nosniff`). Storefront (`templates/base.html`) embeds `https://ai-agent-gateway-sued.onrender.com/widget/chat-widget.js` with `data-api-url`, `data-agent="ecommerce"`, `data-theme="light"`, `data-lock-agent="true"`, **`data-user-key="u_<user.id>|anon"`**, and authenticated **`data-user-token="<jwt>"`** for full browser + server-side history isolation.
- **Per-account session memory contract (Gateway server-side):** When `user_token` validates on `ecommerce` or `analytics`, the Gateway automatically scopes Redis/fallback memory and ownership cookies under `u:<user_id>:<session_id>` (anonymous uses `<session_id>`, with `anon:` prefix guard against `u:` spoofing; `portfolio` never touches Django). `GET/DELETE /api/v1/chat/history/{session_id}` accepts optional `Authorization: Bearer <token>` to resolve the same authenticated scope and returns `404` on cross-account access.

## Planned Analytics Tools & Cross-Repo Conventions (Gateway -> Django Handoff)

### 1. Immediate Contract Alignment & Diagnostics Needed from Django
- **SQL Sandbox `HTTP 400` diagnostic (`POST /api/v1/internal/query/raw-read/`):** Gateway sends `{"sql_query": "<SELECT|WITH>", "max_rows": <=50}` with `X-Internal-Secret` and `Authorization: Bearer <jwt>`. Gateway now injects the real PostgreSQL `product_*` ER schema into `AnalyticsAgent` (eliminating hallucinated `sales`/`analytics_sales` table names) and logs truncated `4xx/5xx` response bodies. Please verify on Django:
  1. Exact request JSON field name (`sql_query`) and trailing semicolon (`;`) handling.
  2. Table/column allowlist covers `product_category`, `product_brand`, `product_supplier`, `product_item`, `product_item_attribute`, `product_order`, `product_orderitem`, `product_comments`, and `product_profile` while blocking `auth_user.password` and raw PII.
  3. Permission check aligns with `validate-token`: Gateway authorizes both `is_staff` and `is_superuser`; confirm whether `raw-read/` requires `is_superuser` or allows `is_staff`.
- **`analytics/query/` & `analytics/margins/` parameter wiring (live in Gateway):**
  - `GET /api/v1/internal/analytics/query/`: Gateway now sends `dimension="product"` together with `group_by="product"` (plus optional `sort_by=revenue|units|orders|profit` and `limit` 1–50). Ensure `dimension` and `group_by` are accepted interchangeably without `400`.
  - `GET /api/v1/internal/analytics/margins/`: Gateway now exposes `sort_by=margin|revenue|profit|units` and `order_by=margin_desc|margin_asc|revenue_desc|revenue_asc|profit_desc|profit_asc|units_desc|units_asc`. Please verify `margin_asc`/`margin_desc` (and `revenue_*`/`profit_*`) alongside `units_desc|units_asc` so *"lowest profit margin by category"* resolves natively without SQL fallback.
- **Reviews IPI taint-guard (`include_raw_text`):** Gateway's `get_customer_reviews_summary` now defaults to `include_raw_text=false` and enforces a strict allowlist (not denylist) of safe scalar/numeric aggregation fields (`_SAFE_REVIEW_SCALAR_KEYS`, `_SAFE_REVIEW_NUMERIC_MAP_KEYS`), failing closed on any unknown key or non-numeric nested value, so numeric rating queries keep `execute_raw_sql_sandbox` available in the same turn without opening an Indirect Prompt Injection (IPI) -> SQL pivot. Optional Django-side support for `include_raw_text=false` will reduce wire payload size.
- **Analytics product lookup:** Gateway added `lookup_catalog_product` for `AnalyticsAgent` (reusing `GET /api/v1/internal/catalog/search/`) projecting lookup-only fields (`id`, `title`, `slug`, `price`, `stock`, `brand`, `category`, `in_stock`, `currency`) and omitting free-text `description` so staff queries referencing products by name can safely resolve numeric `product_id` without introducing catalog IPI into SQL-capable turns.
- **Unwired `GET /api/v1/internal/analytics/metrics/`:** Gateway implements `DjangoAPIService.query_analytics()` but does not expose it as an LLM tool yet; confirm whether it should stay dashboard-only or be declared as an executive KPI overview tool.

### 2. Mandatory Conventions for New / Extended `/api/v1/internal/` Analytics Endpoints
- **Routing & registry:** Mount under `/api/v1/internal/...`, register in `apps/core/internal_urls.py`, and keep `INTERNAL_ENDPOINT_METHODS` in sync.
- **Auth (fail-closed):** Require `X-Internal-Secret` plus `Authorization: Bearer <jwt>` validated via Django's native `is_staff` / `is_superuser` booleans (`401` missing/invalid, `403` non-staff; never custom role strings).
- **Response envelopes:** Success `{"status": "success", ...}`; error `{"status": "error", "error": "<clear actionable message>"}` with accurate HTTP `4xx`/`5xx`.
- **Data types & accounting:** ISO-8601 dates (`YYYY-MM-DD`), raw JSON numbers (no `$`-formatted strings), bounded `limit` (default `10`, max `50`), and explicit `revenue_basis` (`product_subtotal` vs. `order_total`) whenever monetary totals are returned (Option 2 Global Free Shipping: `$0.00` customer shipping, internal carrier cost on `product_order.shipping_cost`).
- **Security & IPI hygiene:** Keep user-authored prose isolated under dedicated keys (`highlights`, `critical_alerts`, `comments`); never expose `auth_user.password` or unnecessary PII.

### 3. Proposed Endpoint Extensions & New Tools Backlog (Django Side)

| Priority | Endpoint | Brief Context & Target Contract |
| :--- | :--- | :--- |
| **P1 (Extend)** | `GET /api/v1/internal/analytics/margins/` | Confirm/add `order_by=margin_asc\|margin_desc\|revenue_asc\|revenue_desc\|profit_asc\|profit_desc\|units_asc\|units_desc` plus optional filters `category`, `brand`, `supplier`. |
| **P1 (Extend)** | `GET /api/v1/internal/analytics/query/` | Accept `dimension` and `group_by` aliases interchangeably (including `product`), `sort_by`, `limit`, plus optional cross-filters `category`, `brand`, `country`, `payment_method`. |
| **P1 (Extend)** | `GET /api/v1/internal/analytics/funnel/` | Accept optional `date_from`/`date_to` alongside `timeframe` (`7d\|30d\|90d`), optional `limit` for `top_abandoned_products`, and optional `group_by=category`. |
| **P1 (Extend)** | `GET /api/v1/internal/catalog/reviews-summary/` | Add optional `group_by=store\|product\|category`, `sort_order=asc\|desc`, `date_from`/`date_to`, and `include_raw_text=false\|true` (omits user-authored text when `false`). |
| **P1 (Extend)** | `GET /api/v1/internal/inventory/health/` | Add optional filters `category`, `brand`, `supplier`, optional `group_by=item\|category\|brand\|supplier`, and `status_filter=overstock\|slow_moving`. |
| **P2 (New)** | `GET /api/v1/internal/query/schema/` | Dynamic read-only SQL sandbox schema & allowlist metadata (tables, columns, FK joins, denied PII columns) with `ETag`/`304`, allowing Gateway to replace static ER prompt context over time. |
| **P2 (New)** | `GET /api/v1/internal/analytics/orders-operations/` | Order counts and totals by `product_order.status` (`pending`, `paid`/`processing`, `shipped`, `delivered`, `cancelled`, `refunded`), refund/cancellation rates, `shipping_cost` averages/totals, and stuck pending orders (`>48h`). Params: `date_from`, `date_to`, `country`. |
| **P2 (New)** | `GET /api/v1/internal/analytics/coupons/` | Per-`discount_code` redemptions, `total_discounts`, attributed `order_revenue`, and gross margin impact. Params: `date_from`, `date_to`, `limit`. |
| **P2 (New)** | `GET /api/v1/internal/analytics/cohorts/` | 30/60/90-day customer retention cohorts, new vs. returning customer revenue split, and top customers by lifetime spend (or add as modes on `customers/insights/`). Params: `date_from`, `date_to`, `country`, `limit`. |

## Ecosystem Snapshot (Sibling Projects — Read-Only Orientation)

- **`Chatbot-Engine-Gateway`:** FastAPI + Gemini multi-agent microservice (14 tools: 8 analytics + 6 catalog consuming `/api/v1/internal/`, SSE streaming, Redis per-account scoped memory, `slowapi`, 3-layer fail-closed auth, PostgreSQL `product_*` SQL schema grounding, and safe numeric-vs-raw-text review taint-guard; **731+ pytest + 5 Node SSE + 14 frontend tests**). Storefront (`templates/base.html`) now loads the hosted bundle; `static/js/chat-widget.js` remains on disk pending optional cleanup.
- **`Portfolio`:** React 19 + Vite 8 + Tailwind v4 SPA on GitHub Pages showcasing this platform
  and embedding the `portfolio` AI widget. Completed `404.html` (`aa705b8`), `chat-widget.js` SSE
  fix (`5802f41`), copy/metrics cleanup (`e5ca642`), bilingual EN/ES i18n, and **0 `oxlint`
  warnings** + CI lint gate (`cc49be7`). Google Doc `"Portfolio Context (Portfolio)"` updated
  (2026-12-26). Remaining tech debt: partial Spanish copy in remaining case studies, hardcoded UI
  strings/hex values, duplicate `id: 5` in `web-scraping.js`, no Vitest suite.
