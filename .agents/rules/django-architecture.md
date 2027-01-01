---
trigger: glob
globs: "apps/**/*.py, config/**/*.py, tests/**/*.py"
---

# Django Architecture Invariants

Non-lintable backend rules for `ecommerce_Django`.

- **App dependency DAG:** `apps.core` MUST NOT import from `apps.catalog`, `apps.orders`, or `apps.analytics` (sole exception: `apps/core/internal_urls.py` routing aggregator). `apps.catalog` and `apps.orders` must never import `apps.analytics`.
- **Service-layer separation:** Views handle HTTP parsing, auth/decorators, and serialization only. ORM aggregations, BI calculations, stock locking, and RAG logic belong in `apps/*/services/` packages or `*_service.py` modules.
- **Internal API parity:** Every new `/api/v1/internal/*` route MUST be:
  1. Mounted in `apps/core/internal_urls.py` (`InternalSecretMiddleware` enforces `X-Internal-Secret` and sets `request.csrf_processing_done = True`).
  2. Registered in `tests/conftest.py::INTERNAL_ENDPOINT_METHODS`.
- **Staff auth contract:** Use native Django `is_staff` / `is_superuser` booleans validated and minted via HS256 JWTs (`apps/core/authentication/services.py`, mounted at `POST /api/v1/internal/auth/login/` and `POST /api/v1/internal/auth/validate-token/`). Never introduce custom `role` string contracts without coordinating with `Chatbot-Engine-Gateway`.
- **SQL sandbox:** `/api/v1/internal/query/raw-read/` (`apps/core/services/sql_sandbox_service.py`) enforces read-only `SELECT` execution via `CHATBOT_READONLY_DATABASE_URL` (`chatbot_readonly_role`).
- **Catalog embedding outbox:** Catalog mutations create/update `EmbeddingSyncTask` records and send a non-blocking `/wake` signal to `AI_AGENT_GATEWAY_URL`.
- **Production fail-fast:** `config/settings/production.py` must raise `ValueError` at startup when required secrets or storage settings are missing.
- **Cross-service contract guardrail:** Do NOT rename existing `revenue` JSON keys across `kpi_service.py`, `query_engine_service.py`, and `margins_service.py` without coordinating with `Chatbot-Engine-Gateway`. Preserve additive `revenue_basis` (`product_subtotal` vs. `order_total`) and `product_revenue` / `order_revenue` / `total_discounts` (and `revenue_reconciliation` on `/analytics/query/`) so consumers can disambiguate Order Revenue vs. Product Revenue when coupons apply.
