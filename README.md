# E-Commerce Platform & BI Analytics Portal (`ecommerce_Django`)

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-5.2%20LTS-092E20?style=flat-square&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon%20%2B%20pgvector-336791?style=flat-square&logo=postgresql&logoColor=white)](https://neon.tech/)
[![DRF](https://img.shields.io/badge/DRF-3.18.0-A30000?style=flat-square)](https://www.django-rest-framework.org/)
[![Pandas](https://img.shields.io/badge/Pandas-2.2.0-150458?style=flat-square&logo=pandas&logoColor=white)](https://pandas.pydata.org/)
[![Pytest](https://img.shields.io/badge/Pytest-431%20passed%20(9%20subtests)-0A9EDC?style=flat-square&logo=pytest&logoColor=white)](https://docs.pytest.org/)
[![Deploy](https://img.shields.io/badge/Render-Cloud%20Hosted-46E3B7?style=flat-square&logo=render&logoColor=black)](https://render.com/)

A full-stack e-commerce platform paired with an internal Business Intelligence (BI) portal and an API layer built for an external AI Agent Gateway. It combines a conventional online store for shoppers with a sober, data-dense analytics console for staff—covering sales KPIs, demand forecasting, synthetic dataset simulation, Excel reporting, and conversational AI assistance.

---

## Table of Contents

- [Summary](#summary)
- [Features](#features)
  - [Consumer Storefront](#consumer-storefront)
  - [Analytics Portal (Managerial BI)](#analytics-portal-managerial-bi)
  - [AI Assistant Integration](#ai-assistant-integration)
  - [Search, RAG & pgvector Readiness](#search-rag--pgvector-readiness)
- [Data & Synthetic Generation](#data--synthetic-generation)
- [Design System](#design-system)
- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Internal API Endpoints (21 Routes)](#internal-api-endpoints-21-routes)
- [Technical Stack & Configuration](#technical-stack--configuration)
- [Testing & QA (431 Tests)](#testing--qa-431-tests)
- [Local Quickstart](#local-quickstart)
- [Deployment (Render, Neon & Cloudinary)](#deployment-render-neon--cloudinary)
- [Related Documentation](#related-documentation)
- [Author](#author)

---

## Summary

`ecommerce_Django` serves two distinct audiences from a single domain-driven Django monolith:

- **Shoppers (Storefront):** Browse a real-world-inspired product catalog, read and submit validated reviews, manage carts safely, apply discount coupons, and complete checkout with persistent delivery address snapshots.
- **Managers & Analysts (Analytics Portal):** Track revenue, orders, margins, and inventory health in real time; forecast demand; simulate realistic multi-year sales datasets; export margin reports to Excel (`.xlsx`); and query business data via an AI-powered chat interface.

Long-running LLM inference, prompts, function-calling orchestration, and SSE token streaming live in a separate microservice (**AI Agent Gateway**, FastAPI + Google Gemini). This repository owns the core commerce domain, PostgreSQL/`pgvector` data layer, internal service-to-service APIs, and both web frontends.

---

## Features

### Consumer Storefront
- **Catalog & Product Pages:** Category browsing, persistent mobile search bar, product details with N+1-guarded prefetching, and a clean light-surface UI.
- **Validated Reviews:** Mandatory 1–5 star selection (starts unselected at 0 stars), live hover score label, comment preservation on validation errors, and one review per user/item enforced at the database level.
- **Cart & Checkout Pipeline:** CSRF-protected `POST` quantity mutations, coupon support (with explicit removal), in-place delivery address form pre-filled from `user.profile`, concurrent stock-locking at checkout, and immutable address/price snapshots on every `Order`.
- **Drop-in AI Shopping Widget (`chat-widget.js`):** Encapsulated Shadow DOM Web Component with zero CSS leakage, SSE streaming with unary JSON fallback, `sessionStorage` conversation continuity, and a programmatic `window.AiChatWidget` API.

### Analytics Portal (Managerial BI)
Staff-only workspace under `/analytics/` with four core views:
- **Management Dashboard (`/analytics/dashboard/`):** Executive KPIs (4 → 2 → 1 responsive grid), bento analytics layout, business signals strip, interactive category cross-filtering, tabbed product table (`Top Revenue` | `Low Margin` | `Slow Movers`), slide-over product detail drawer, and Excel (`.xlsx`) export. Defaults to the latest complete month so partial-month data never shows misleading drops.
- **Scenario Lab / Forecast (`/analytics/forecast/`):** Ordinary Least Squares (OLS) linear regression 3-month revenue forecast with standard-error confidence bounds, seasonality context, and partial-month exclusion from slope calculations.
- **Synthetic Data Simulator (`/analytics/simulator/`):** Interactive UI controls for regenerating realistic e-commerce histories with weight balancing and live progress tracking (`/analytics/api/generation-progress/`).
- **BI Copilot Chat (`/analytics/chat/`):** Managerial AI console that connects to the external Gateway, turns Markdown tables from AI responses into dynamic Chart.js visualizations (bar, line, doughnut, pie), shows live telemetry (latency, token estimates, model info), and supports Markdown/CSV/JSON/Print-to-PDF exports.

### AI Assistant Integration
- Exposes **21 internal endpoints** under `/api/v1/internal/` protected by `X-Internal-Secret` (`InternalSecretMiddleware`), including short-lived staff JWT login (`auth/login/`) and validation (`auth/validate-token/`, `PyJWT`, HS256).
- Covers catalog search, inventory health, customer reviews, multidimensional sales queries (including per-product best-seller ranking), margins, funnel metrics, RFM customer segmentation, a guarded read-only SQL sandbox, versioned store policies, and RAG/`pgvector` endpoints.

### Search, RAG & pgvector Readiness
- **Multi-layered fuzzy search (`apps.catalog.services`):** Cleans price prefixes and punctuation, filters Spanish/English stop-words, maps category synonyms, and applies tiered phrase + token relevance scoring.
- **Semantic / vector catalog layer (`apps.catalog.rag_service`):** Built to support `pgvector` embeddings (`ItemEmbedding`), structured `ProductAttribute` name/value filters, similar-item lookup, an embedding sync outbox (`EmbeddingSyncTask`) with stale-task recovery (`requeue_stale_embedding_tasks`), and a gateway wake signal (`apps/catalog/signals.py` via `httpx`).

---

## Data & Synthetic Generation

The catalog and transaction generator (`apps/analytics/services/generator_service.py` + `apps/analytics/data_ingestion.py`) blends real metadata with statistical simulation:

- **Catalog Metadata:** Uses cached **Amazon Reviews '23** metadata (titles, descriptions, categories, brands, structured attributes, and rating distributions).
- **Users, Suppliers & Orders:** Generated with `Faker` and statistical distributions:
  - **Zipfian brand/supplier weights:** $w_i = 1 / i^{1.5}$ so top suppliers drive realistic catalog volume.
  - **Log-normal pricing:** Bounded realistic retail price dispersion.
  - **Pareto order frequency ($\alpha = 2.2$):** A minority of repeat buyers generate most orders, with inactive accounts modeled naturally.
  - **Seasonality & inflation:** Multi-month horizon modeling compound monthly inflation and holiday demand spikes.
- **Memory-Bounded Processing:** Streams inserts in chunks of 500 records with explicit garbage collection to stay safely under cloud RAM limits.
- **Excel ETL (`apps/analytics/services/etl_service.py`):** Streams `.xlsx` margin exports using OpenPyXL `write_only=True` and database `.iterator(chunk_size=2000)`.
- **Dataset Auditing:** `python manage.py audit_dataset` inspects dataset integrity and distributions.

> **Warning (`generate_data`):** `python manage.py generate_data` is **destructive** and for development/demo databases only. It wipes the catalog, orders, and non-superuser accounts before seeding. It requires typing `yes` interactively unless `--noinput` / `--force` is passed (non-TTY shells abort automatically if `--noinput` is omitted).

---

## Design System

The full UI specification lives in [DESIGN.md](DESIGN.md) and separates the two product surfaces strictly:

| Surface | Theme & Palette | Typography | Stack & Structure |
|---|---|---|---|
| **Storefront** (public e-commerce) | Light & sober (`#F4F6F9` canvas, `#FFFFFF` cards, `#E2E8F0` borders, `#1C2331` primary dark, `#1565C0` brand blue, `#D97706` rating amber) | System / clean sans | Django Templates, Bootstrap (legacy storefront), responsive mobile-first (`>= 375px`), WCAG 2.1 AA |
| **Analytics Portal** (staff BI) | Neutral charcoal tonal elevation — **no borders on cards** (`--bg-canvas: #09090C`, `--bg-rail: #070709`, `--bg-surface: #17171D`, `--bg-elevated: #21212A`, `--bg-active: #2B2B36`). Accent: **Steel Blue `#5B8DEF`**. Desaturated semantic colors (`#34B37E`, `#D99B26`, `#E05260`) | `DM Sans` / `Inter` for UI; `DM Mono` / `JetBrains Mono` (`tabular-nums`, right-aligned) for numbers | Django Templates + **Vanilla HTML5, CSS3 & JS** (no frameworks on migrated views): `tokens.css`, `layout.css`, `components.css`, `views/<view>.css`, `chartTheme.js` |

Key **Analytics Portal** UX rules (see [DESIGN.md](DESIGN.md) Section 3):
- Fixed **60px left Icon Rail** on desktop (`>= 768px`), converting to a **56px bottom bar** on mobile.
- Fluid `max-width: 1600px` container, single-level header, and true BI **cross-filtering** with dismissible `.filter-chip` pills.
- Unified charts via `static/js/chartTheme.js` (horizontal gridlines only, horizontal X-axis labels, abbreviated Y-axis ticks, thin 72%-cutout donuts, no permanent line dots).
- Strict "Anti-AI Slop" checklist: no neon/indigo glow gradients, no bordered mini-card clutter, no decorative KPI corner icons, no raw DB category strings (`Patio_Lawn_and_Garden` → `Patio, Lawn & Garden`).

*Note: Legacy Analytics views (`Scenario Lab`, `Synthetic Data Simulator`, `AI Copilot`) keep Bootstrap 5 compatibility intact until each view finishes migrating to the modular Vanilla CSS/JS system.*

---

## Architecture

```mermaid
flowchart TB
    subgraph Clients ["Client Layer (Dual Surface)"]
        Shopper["Consumer Storefront<br/>(Light Theme: Catalog, Cart, Checkout)"]
        Manager["Analytics Portal<br/>(Charcoal BI: Dashboard, Forecast, Simulator, Chat)"]
        Widget["Storefront AI Widget<br/>(Shadow DOM Web Component)"]
    end

    subgraph Edge ["Edge & Static Serving"]
        Render["Render PaaS (Gunicorn / HTTPS)"]
        WhiteNoise["WhiteNoise (Compressed Manifest)"]
    end

    subgraph Django ["Django 5.2 LTS Monolith (apps/*)"]
        Core["apps.core<br/>InternalSecretMiddleware, JWT Validation, SQL Sandbox"]
        Catalog["apps.catalog<br/>Fuzzy Search, RAG/pgvector, Attributes, Reviews, Inventory"]
        Orders["apps.orders<br/>Cart, Coupons, Checkout Stock Locking, Customer Insights"]
        Analytics["apps.analytics<br/>KPIs, OLS Forecast, Margins, Funnel, Simulator, Excel ETL"]
    end

    subgraph External ["External Services"]
        Gateway["AI Agent Gateway<br/>(FastAPI + Google Gemini, SSE)"]
        Cloudinary["Cloudinary<br/>(Production Media Storage)"]
    end

    subgraph DB ["Data Layer"]
        Postgres[("Neon Serverless PostgreSQL + pgvector<br/>(Default RW + chatbot_readonly_role)")]
    end

    Shopper --> Render
    Manager --> Render
    Render --> WhiteNoise
    Render --> Core

    Widget -->|SSE / JSON| Gateway
    Manager -->|SSE / JSON| Gateway
    Gateway -->|X-Internal-Secret| Core

    Core --> Catalog
    Core --> Orders
    Core --> Analytics

    Catalog --> Postgres
    Orders --> Postgres
    Analytics --> Postgres
    Catalog -.->|media in prod| Cloudinary
```

---

## Project Structure

```text
ecommerce_Django/
├── apps/
│   ├── core/                # Middleware (X-Internal-Secret), HS256 JWT auth, SQL sandbox, internal URL dispatcher, storage
│   ├── catalog/             # Models (Category, Brand, Supplier, Item, Comments, EmbeddingSyncTask), fuzzy search, RAG/pgvector, signals
│   ├── orders/              # Cart, coupons, checkout stock locking, profiles, customer RFM insights
│   └── analytics/           # KPI, forecast, margins, funnel, query engine, simulator, Excel ETL, management commands
│       ├── data/            # cached Amazon metadata & simulator weight config
│       ├── management/      # generate_data.py, audit_dataset.py
│       └── services/        # decoupled BI service layer
├── config/
│   ├── urls.py              # Root URL routing
│   ├── wsgi.py / asgi.py    # Production entrypoints
│   └── settings/            # base.py, local.py, production.py, testing.py
├── static/
│   ├── css/                 # tokens.css, layout.css, components.css, views/dashboard.css (+ legacy storefront/Bootstrap assets)
│   └── js/                  # chartTheme.js, analytics_dashboard.js, chat-widget.js
├── templates/
│   ├── catalog/             # Storefront catalog & product templates
│   ├── orders/              # Cart, checkout, auth & profile templates
│   └── analytics/           # base_analytics.html, dashboard.html, forecast.html, simulator.html, ai_chat.html
├── docs/sql/                # Least-privilege PostgreSQL role script (create_chatbot_readonly_role.sql)
├── tests/                   # Consolidated pytest security, contract, integration & guardrail test suites
├── AGENTS.md                # Team working agreement & frontend/QA workflow rules
├── DEVELOPMENT.md           # Live status, active issues & read-only ecosystem snapshot
├── DESIGN.md                # Storefront & Analytics Portal UI specification
├── build.sh                 # Render build script (install, collectstatic, migrate)
├── .env.example             # Environment variable template
├── requirements.txt         # Pinned dependencies
└── manage.py
```

---

## Internal API Endpoints (21 Routes)

All routes under `/api/v1/internal/` (defined in [apps/core/internal_urls.py](apps/core/internal_urls.py)) require the `X-Internal-Secret` header and are exempt from CSRF checks because they use explicit service-to-service authentication.

| Group | Route | Method | Purpose |
|---|---|:---:|---|
| System | `/api/v1/internal/health/` | `GET` | Service health check |
| Auth | `/api/v1/internal/auth/login/` | `POST` | Authenticate active staff user & mint short-lived HS256 JWT (for automated live evals) |
| Auth | `/api/v1/internal/auth/validate-token/` | `POST` | Validate staff HS256 JWT token |
| Catalog | `/api/v1/internal/catalog/search/` | `GET` | Multi-token fuzzy search with relevance ranking |
| Catalog | `/api/v1/internal/catalog/semantic-search/` | `POST` | Semantic catalog search endpoint |
| Catalog | `/api/v1/internal/catalog/reviews-summary/` | `GET` | Star rating breakdowns & top/low-rated items |
| Inventory | `/api/v1/internal/inventory/health/` | `GET` | Out-of-stock SKUs, safety-stock deficits & valuation |
| Analytics | `/api/v1/internal/analytics/metrics/` | `GET` | Overview KPIs, trends, categories & forecast payloads with `revenue_basis` reconciliation |
| Analytics | `/api/v1/internal/analytics/query/` | `GET` | Multidimensional sales aggregation (`day`/`week`/`month`/`quarter`/`product`/`category`/etc.) with `sort_by` & `revenue_reconciliation` |
| Analytics | `/api/v1/internal/analytics/margins/` | `GET` | Gross profit, margin & unit-volume rankings (`order_by`/`sort_by`) by product/category/brand/supplier |
| Analytics | `/api/v1/internal/analytics/funnel/` | `GET` | Conversion funnel, abandoned carts, coupons & payment mix |
| Customers | `/api/v1/internal/customers/insights/` | `GET` | RFM customer segmentation & churn metrics |
| SQL Sandbox | `/api/v1/internal/query/raw-read/` | `POST` | Guarded read-only SQL sandbox (uses `chatbot_readonly_role` in prod) |
| RAG / pgvector | `/api/v1/internal/catalog/vector-search/` | `POST` | Vector similarity product search |
| RAG / pgvector | `/api/v1/internal/catalog/embeddings/similar/` | `POST` | Similar-item lookup by embedding |
| RAG / pgvector | `/api/v1/internal/catalog/embeddings/pending/` | `GET` | Claim pending embedding sync outbox tasks |
| RAG / pgvector | `/api/v1/internal/catalog/embeddings/upsert/` | `POST` | Store/update computed item embeddings |
| RAG / pgvector | `/api/v1/internal/catalog/embeddings/mark-error/` | `POST` | Record failed embedding generation task |
| RAG / pgvector | `/api/v1/internal/catalog/items/verify/` | `POST` | Verify live stock & price for candidate items |
| RAG / pgvector | `/api/v1/internal/catalog/facets/` | `GET` | Category & brand facets for retrieval filtering |
| Store Policies | `/api/v1/internal/store/policies/` | `GET` | Versioned store policies Markdown with `ETag` / conditional `304` support |

### Store Policies Contract (`GET /api/v1/internal/store/policies/`)

- **Source file:** `apps/core/data/store_policies.md` (served via `apps.core.services.store_policies_service.get_store_policies_payload`).
- **Response (`200 OK`):** JSON payload `{"content": "<markdown>", "updated_at": "<ISO-8601 UTC>", "etag": "<sha256 hex>"}` with HTTP header `ETag: "<sha256 hex>"`.
- **Conditional GET:** Sending `If-None-Match` matching the current ETag (quoted, unquoted, weak `W/"..."`, comma-separated list, or `*`) returns `304 Not Modified` with an empty body and the same `ETag` header.
- **Policy alignment:** Harmonized with live `PaymentMethod` choices in `apps/orders/models.py` (includes PayPal) and USD shipping settings (`$0.00` customer free shipping; internal carrier costs `DOMESTIC_SHIPPING_COST=$9.99`, `INTERNATIONAL_SHIPPING_COST=$29.99`).

- **Revenue semantics contract:** Existing JSON keys (`monthly_revenue`, `revenue`, `total_revenue`) are preserved for backward compatibility. Every internal analytics payload explicitly declares `revenue_basis` (`"product_subtotal"` for `OrderItem.subtotal` aggregations vs. `"order_total"` for `Order.total` forecast series) alongside additive `product_revenue`, `order_revenue`, and `total_discounts` (and `revenue_reconciliation` on `/analytics/query/`); see [DEVELOPMENT.md](DEVELOPMENT.md).

---

## Technical Stack & Configuration

Core pinned dependencies from [requirements.txt](requirements.txt):

- **Framework & API:** `Django==5.2.17`, `djangorestframework==3.18.0`, `PyJWT==2.13.0`, `asgiref==3.12.1`
- **Database & Vector:** `psycopg2-binary==2.9.9`, `dj-database-url==2.1.0`, `pgvector==0.5.0` (Neon PostgreSQL in prod; SQLite fallback locally and in tests)
- **Data & Export:** `pandas==2.2.0`, `openpyxl==3.1.2`, `datasets==2.21.0`, `Faker==22.5.1`
- **HTTP & Config:** `httpx==0.28.1`, `python-dotenv==1.2.2`, `python-decouple==3.8`
- **Media & Hosting:** `Pillow==10.4.0`, `django-cloudinary-storage==0.3.0`, `cloudinary==1.45.0`, `gunicorn==21.2.0`, `whitenoise==6.6.0`

### Multi-Environment Settings (`config/settings/`)
- `local.py` — Development (`DEBUG=True`, SQLite fallback if `DATABASE_URL` is blank, `StaticFilesStorage` with `WHITENOISE_AUTOREFRESH=True` for uncached static edits).
- `production.py` — Fail-fast validation for required secrets/services, SSL redirect, secure cookies, WhiteNoise manifest storage, Cloudinary media backend, and dedicated read-only DB connection.
- `testing.py` — Fast SQLite test configuration with `DummyCache` (prevents cross-test cache pollution), used automatically by `pytest`.

### Environment Variables (`.env.example`)
| Variable | Local | Production | Purpose |
|---|:---:|:---:|---|
| `DJANGO_SECRET_KEY` | Recommended | **Required** | Django cryptographic signing key |
| `DJANGO_DEBUG` | `True` | `False` | Debug mode toggle |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` | **Required** | Allowed hostnames |
| `DATABASE_URL` | Optional (SQLite) | **Required** | Primary Neon PostgreSQL connection string |
| `INTERNAL_API_SECRET` | Recommended | **Required** | Shared secret for `/api/v1/internal/` |
| `JWT_SECRET_KEY` | Optional fallback | **Required** | Dedicated HS256 secret for staff JWTs |
| `CHATBOT_READONLY_DATABASE_URL` | Optional (SQLite) | **Required** | Least-privilege Postgres role for the SQL sandbox |
| `CLOUDINARY_CLOUD_NAME` / `API_KEY` / `API_SECRET` | Optional (local FS) | **Required** | Persistent media storage on ephemeral cloud disks |
| `AI_AGENT_GATEWAY_URL` | Optional | Recommended | External FastAPI AI Agent Gateway URL |

---

## Testing & QA (431 Tests)

Tests run quickly against SQLite via `config.settings.testing` (no live PostgreSQL required):

```bash
python -m pytest -q
```

Latest verified result:
```text
431 passed, 9 subtests passed in 23.26s
```

Key coverage across `apps/` and `tests/`:
- **Internal API & Security:** `test_database_ai_endpoints.py`, `test_internal_security.py`, `test_internal_csrf_exemption.py`, `test_auth_contract.py`, `test_settings_fail_fast.py`
- **Catalog, Search & RAG:** `apps/catalog/test_rag_service.py`, `apps/catalog/test_attribute_mapping.py`, `apps/catalog/tests.py`, `test_catalog_contract.py`, `test_catalog_signals_wake.py`, `test_requeue_stale_embedding_tasks.py`, `test_product_detail_view.py`
- **Orders & Checkout:** `apps/orders/tests.py`, `test_checkout_stock_locking.py`, `test_frontend_reforms.py`
- **Analytics & AI UI:** `apps/analytics/tests.py`, `test_analytics_contract.py`, `test_analytics_chat.py`, `test_chat_widget_integration.py`
- **Tooling & Infrastructure:** `test_audit_dataset.py`, `test_generate_data_guardrail.py`, `test_admin_form_error_rendering.py`, `test_cloudinary_storage.py`

---

## Local Quickstart

```bash
# 1. Clone and enter the repository
git clone https://github.com/waycold/ecommerce_Django.git
cd ecommerce_Django

# 2. Create and activate a virtual environment
# Windows (PowerShell):
python -m venv venv
.\venv\Scripts\Activate.ps1
# Windows (Git Bash):
# source venv/Scripts/activate
# Linux / macOS:
# python3 -m venv venv && source venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Copy environment template and fill in values
cp .env.example .env

# 5. Migrate database and create a staff superuser
python manage.py migrate
python manage.py createsuperuser

# 6. (Optional, DEV/DEMO ONLY — wipes existing catalog, orders & non-superusers!)
python manage.py generate_data

# 7. Run tests and start the dev server
python -m pytest -q
python manage.py runserver
```

### Main URLs

| Interface | Local URL | Access |
|---|---|---|
| Storefront Home | `http://127.0.0.1:8000/` | Public |
| Cart & Order Summary | `http://127.0.0.1:8000/order-summary/` | Authenticated |
| Checkout | `http://127.0.0.1:8000/checkout/` | Authenticated |
| Management Dashboard | `http://127.0.0.1:8000/analytics/dashboard/` | Staff |
| Scenario Lab / Forecast | `http://127.0.0.1:8000/analytics/forecast/` | Staff |
| Synthetic Data Simulator | `http://127.0.0.1:8000/analytics/simulator/` | Staff |
| BI Copilot Chat | `http://127.0.0.1:8000/analytics/chat/` | Staff |
| Django Admin | `http://127.0.0.1:8000/admin/` | Staff |

---

## Deployment (Render, Neon & Cloudinary)

1. **Build command (`build.sh`):**
   ```bash
   pip install -r requirements.txt
   python manage.py collectstatic --no-input --settings=config.settings.production
   python manage.py migrate --settings=config.settings.production
   ```
2. **Start command:**
   ```bash
   gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 120
   ```
3. **Production infrastructure:**
   - **Neon Serverless PostgreSQL** with `sslmode=require` and `pgvector`, plus a dedicated `chatbot_readonly_role` for the SQL sandbox.
   - **Cloudinary** for persistent user/product images (Render's disk is ephemeral).
   - **WhiteNoise** (`CompressedManifestStaticFilesStorage`) for compressed, content-hashed static assets.
   - **HTTPS hardening** (`SECURE_SSL_REDIRECT`, secure session/CSRF cookies, fail-fast env checks).

---

## Related Documentation

- [AGENTS.md](AGENTS.md) — Team working agreement, verification protocol, and frontend/backend invariants.
- [DEVELOPMENT.md](DEVELOPMENT.md) — Live engineering status, open issues, and read-only ecosystem snapshot.
- [DESIGN.md](DESIGN.md) — Local Storefront and Analytics Portal design system specification (UI tokens, chart standards, anti-patterns).
- [bruno/README.md](bruno/README.md) — Scoped CLI/GUI instructions for the `bruno/` API test suite.

---

## Author

Built by **Facundo Rizzato** — Full-Stack Software Engineer & Solutions Architect.

- **LinkedIn:** [linkedin.com/in/facundo-rizzato-63a055259](https://www.linkedin.com/in/facundo-rizzato-63a055259/)
- **GitHub:** [@waycold](https://github.com/waycold)
