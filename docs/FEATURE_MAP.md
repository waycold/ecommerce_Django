# FEATURE_MAP.md

Authoritative route-to-code mapping for `ecommerce_Django`, verified against `config/urls.py`, `apps/catalog/urls.py`, `apps/orders/urls.py`, `apps/analytics/urls.py`, and `apps/core/internal_urls.py`.

> Storefront routes are mounted under both `/` (legacy `product` namespace) and `/catalog/` or `/orders/`.

## 1. Storefront Routes (`catalog` & `orders`)

| Route | Namespace / Name | View | Auth | Template / Assets | Tests |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `/` (also `/catalog/`) | `catalog:home` / `product:home` | `apps.catalog.views.HomeView` | Public | `templates/home.html` (`base.html`, `custom_ui.css?v=3`, `catalog_tags.py`, hosted `chat-widget.js`) | `apps/catalog/tests.py`, `tests/test_frontend_reforms.py` |
| `/product/<slug>/` | `catalog:product` | `apps.catalog.views.ProductDetailView` | Public | `templates/product.html` (`custom_ui.css?v=3`, `catalog_tags.py`) | `tests/test_product_detail_view.py`, `apps/catalog/tests.py` |
| `/create_product/` | `catalog:create_product` | `apps.catalog.views.create_product` | Superuser | `templates/create_product.html` (`custom_ui.css?v=3`) | `tests/test_admin_form_error_rendering.py`, `apps/catalog/tests.py` |
| `/edit_product/<slug>/` | `catalog:edit_product` | `apps.catalog.views.edit_product` | Superuser | `templates/edit_product.html` (`custom_ui.css?v=3`) | `tests/test_admin_form_error_rendering.py`, `apps/catalog/tests.py` |
| `/about/` | `catalog:about` | `apps.catalog.views.about` | Public | `templates/about.html` (`custom_ui.css?v=3`) | `apps/catalog/tests.py` |
| `/comments/like/<int:comment_id>/` | `catalog:like_comment` | `apps.catalog.views.like_comment_view` | Auth | JSON response | `apps/catalog/tests.py` |
| `/accounts/login/` | `login` | `apps.orders.views.login_view` | Public | `templates/login.html` (`custom_ui.css?v=3`) | `apps/orders/tests.py` |
| `/login/` (also `/orders/login/`) | `orders:login` | `apps.orders.views.log_in` | Public | `templates/login.html` (`custom_ui.css?v=3`) | `apps/orders/tests.py` |
| `/logout/` | `orders:logout` | `apps.orders.views.log_out` | Auth | Redirect | `apps/orders/tests.py` |
| `/signup/` | `orders:signup` | `apps.orders.views.sign_up` | Public | `templates/signup.html` (`custom_ui.css?v=3`) | `apps/orders/tests.py` |
| `/profile/` | `orders:profile` | `apps.orders.views.profile` | Login | `templates/profile.html` (`custom_ui.css?v=3`, `catalog_tags.py`) | `apps/orders/tests.py` |
| `/edit_profile/<str:username>/` | `orders:edit_profile` | `apps.orders.views.edit_profile` | Login | `templates/edit_profile.html` (`custom_ui.css?v=3`) | `apps/orders/tests.py` |
| `/order-summary/` | `orders:order_summary` | `apps.orders.views.OrderSummaryView` | Login | `templates/order_summary.html` (`custom_ui.css?v=3`, `catalog_tags.py`, `apply_discount_service` / `remove_discount_service`) | `apps/orders/tests.py` |
| `/checkout/` | `orders:checkout` | `apps.orders.views.CheckoutView` | Login | `templates/checkout.html` (`custom_ui.css?v=3`, `catalog_tags.py`, in-place `CheckoutAddressForm`, `0004_order_shipping_address_snapshot`) | `tests/test_checkout_stock_locking.py`, `apps/orders/tests.py` |
| `/add_to_cart/<slug>/` | `orders:add_to_cart` | `apps.orders.views.add_to_cart` | Login | Redirect (`POST` only) | `apps/orders/tests.py` |
| `/remove_single_cart/<slug>/` | `orders:remove_single_from_cart` | `apps.orders.views.remove_single_cart` | Login | Redirect (`POST` only) | `apps/orders/tests.py` |
| `/remove-from-cart/<slug>/` | `orders:remove-from-cart` | `apps.orders.views.remove_from_cart` | Login | Redirect (`POST` only) | `apps/orders/tests.py` |
| `/delete/<slug>/` | `orders:delete` | `apps.orders.views.delete` | Login | Redirect (`POST` only) | `apps/orders/tests.py` |
| `/agregar_imagen` | `orders:agregar_imagen` | `apps.orders.views.agregar_imagen` | Login | `templates/profile.html` | `apps/orders/tests.py` *(Stage-B rename candidate)* |
| `/apply-coupon/` | `orders:apply_coupon` | `apps.orders.views.apply_coupon_view` | Login | Redirect / JSON | `apps/orders/tests.py` |

## 2. Analytics Portal Routes (`/analytics/`, all `@staff_member_required`)

| Route | Name | View (`apps.analytics.views`) | Service (`apps.analytics.services`) | Template / Assets | Tests |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `/analytics/dashboard/` | `analytics:dashboard` | `DashboardView` | `kpi_service.get_dashboard_kpis` | `templates/analytics/dashboard.html` (`tokens.css`, `layout.css`, `components.css`, `views/dashboard.css`, `chartTheme.js`, `analytics_dashboard.js`) | `apps/analytics/tests.py`, `tests/test_frontend_reforms.py` |
| `/analytics/scenario-lab/` | `analytics:scenario_lab` | `ScenarioLabView` | `forecast_service.get_forecast_data`, `scenario_service.get_scenario_baseline` | `templates/analytics/scenario_lab.html` (`views/scenario_lab.css`, `scenario_lab.js`) | `apps/analytics/tests.py` |
| `/analytics/forecast/` | `analytics:forecast` | `ScenarioLabView` | `forecast_service.get_forecast_data`, `scenario_service.get_scenario_baseline` | `templates/analytics/scenario_lab.html` (alias for Scenario Lab) | `apps/analytics/tests.py` |
| `/analytics/api/scenario-baseline/` | `analytics:scenario_baseline` | `ScenarioBaselineView` | `scenario_service.get_scenario_baseline` | JSON | `apps/analytics/tests.py` |
| `/analytics/api/scenario-export/excel/` | `analytics:scenario_export_excel` | `ScenarioExportExcelView` | `scenario_service.export_scenario_to_excel` | `.xlsx` download | `apps/analytics/tests.py` |
| `/analytics/scenario-lab/export-pdf/` | `analytics:scenario_export_pdf` | `ScenarioExportPdfView` | `scenario_service.export_scenario_to_pdf` | `.pdf` download | `apps/analytics/tests.py` |
| `/analytics/simulator/` | `analytics:simulator` | `SimulatorView` | `generator_service.get_simulator_config` | `templates/analytics/simulator.html` (`views/simulator.css`, `simulator.js`, `chartTheme.js`) | `apps/analytics/tests.py` |
| `/analytics/chat/` | `analytics:ai_chat` | `AnalyticsChatView` | External AI Gateway (`chat-widget.js` / SSE) | `templates/analytics/ai_chat.html` (`views/ai_chat.css`) | `tests/test_analytics_chat.py`, `tests/test_chat_widget_integration.py` |
| `/analytics/export/excel/` | `analytics:export_excel` | `ExportSalesExcelView` | `etl_service.export_sales_to_excel` | `.xlsx` download | `apps/analytics/tests.py` |
| `/analytics/api/simulator-config/` | `analytics:simulator_config` | `SimulatorConfigView` | `generator_service.get_simulator_config`, `save_simulator_config` | JSON (`GET`: staff; `POST`: `is_superuser` only) | `apps/analytics/tests.py` |
| `/analytics/api/generate-dataset/` | `analytics:generate_dataset` | `GenerateDatasetView` | `generator_service.start_async_dataset_generation` | JSON (`POST`: `is_superuser` only; requires `ALLOW_PROD_SIMULATOR=true` in production) | `apps/analytics/tests.py`, `tests/test_generate_data_guardrail.py` |
| `/analytics/api/generation-progress/` | `analytics:generation_progress` | `GenerationProgressView` | `generator_service.get_generation_progress` | JSON (`GET`) | `apps/analytics/tests.py` |
| `/analytics/api/product-performance/<int:item_id>/` | `analytics:product_performance` | `ProductPerformanceView` | `kpi_service.get_product_performance_series` | JSON (`GET`) | `apps/analytics/tests.py` |

## 3. Internal Microservice API (`/api/v1/internal/`, 21 routes)

All routes require `X-Internal-Secret` via `InternalSecretMiddleware`, exempt CSRF via `request.csrf_processing_done = True`, accept optional trailing slash, and are registered in `tests/conftest.py::INTERNAL_ENDPOINT_METHODS`.

| # | Route | Method | URL Name | View | Service | Primary Tests |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `health` | `GET` | `internal_health` | `apps.core.views.health_check_view` | — | `tests/test_internal_security.py` |
| 2 | `auth/login` | `POST` | `internal_auth_login` | `apps.core.authentication.views.staff_login_token_view` | `apps.core.authentication.services.authenticate_staff_and_issue_jwt` | `tests/test_auth_contract.py`, `tests/test_internal_csrf_exemption.py` |
| 3 | `auth/validate-token` | `POST` | `internal_auth_validate_token` | `apps.core.authentication.views.validate_token_view` | `apps.core.authentication.services.validate_staff_jwt_token` | `tests/test_auth_contract.py` |
| 4 | `catalog/search` | `GET` | `internal_catalog_search` | `apps.catalog.internal_views.catalog_search_view` | `apps.catalog.services.search_catalog_service` | `tests/test_catalog_contract.py` |
| 5 | `catalog/semantic-search` | `POST` | `internal_catalog_semantic_search` | `apps.catalog.internal_views.catalog_semantic_search_view` | `apps.catalog.services.semantic_catalog_search_service` | `tests/test_catalog_contract.py` |
| 6 | `catalog/reviews-summary` | `GET` | `internal_catalog_reviews_summary` | `apps.catalog.internal_views.catalog_reviews_summary_view` | `apps.catalog.services.get_reviews_summary_service` | `tests/test_catalog_contract.py` |
| 7 | `inventory/health` | `GET` | `internal_inventory_health` | `apps.catalog.internal_views.inventory_health_view` | `apps.catalog.services.get_inventory_health_service` | `tests/test_catalog_contract.py` |
| 8 | `analytics/metrics` | `GET` | `internal_analytics_metrics` | `apps.analytics.internal_views.analytics_metrics_view` | `apps.analytics.services.kpi_service.get_internal_metrics_service` | `tests/test_analytics_contract.py` |
| 9 | `analytics/query` | `GET` | `internal_analytics_query` | `apps.analytics.internal_views.analytics_query_view` | `apps.analytics.services.query_engine_service.dynamic_sales_query_service` | `tests/test_analytics_contract.py`, `tests/test_database_ai_endpoints.py` |
| 10 | `analytics/margins` | `GET` | `internal_analytics_margins` | `apps.analytics.internal_views.analytics_margins_view` | `apps.analytics.services.margins_service.calculate_margins_service` | `tests/test_analytics_contract.py`, `tests/test_database_ai_endpoints.py` |
| 11 | `analytics/funnel` | `GET` | `internal_analytics_funnel` | `apps.analytics.internal_views.analytics_funnel_view` | `apps.analytics.services.funnel_service.calculate_funnel_and_promotions_service` | `tests/test_analytics_contract.py` |
| 12 | `customers/insights` | `GET` | `internal_customers_insights` | `apps.orders.internal_views.customer_insights_view` | `apps.orders.services.get_customer_insights_service` | `tests/test_database_ai_endpoints.py` |
| 13 | `query/raw-read` | `POST` | `internal_raw_sql_sandbox` | `apps.core.internal_views.raw_sql_sandbox_view` | `apps.core.services.sql_sandbox_service.execute_safe_sql_sandbox` | `tests/test_database_ai_endpoints.py`, `tests/test_internal_csrf_exemption.py` |
| 14 | `catalog/vector-search` | `POST` | `internal_catalog_vector_search` | `apps.catalog.internal_views.catalog_vector_search_view` | `apps.catalog.rag_service.vector_search_service` | `apps/catalog/test_rag_service.py` |
| 15 | `catalog/embeddings/similar` | `POST` | `internal_catalog_embeddings_similar` | `apps.catalog.internal_views.catalog_embeddings_similar_view` | `apps.catalog.rag_service.find_similar_items_service` | `apps/catalog/test_rag_service.py` |
| 16 | `catalog/embeddings/pending` | `GET` | `internal_catalog_embeddings_pending` | `apps.catalog.internal_views.catalog_embeddings_pending_view` | `apps.catalog.rag_service.get_pending_embedding_tasks_service` | `apps/catalog/test_rag_service.py`, `tests/test_requeue_stale_embedding_tasks.py` |
| 17 | `catalog/embeddings/upsert` | `POST` | `internal_catalog_embeddings_upsert` | `apps.catalog.internal_views.catalog_embeddings_upsert_view` | `apps.catalog.rag_service.upsert_embedding_service` | `apps/catalog/test_rag_service.py` |
| 18 | `catalog/embeddings/mark-error` | `POST` | `internal_catalog_embeddings_mark_error` | `apps.catalog.internal_views.catalog_embeddings_mark_error_view` | `apps.catalog.rag_service.mark_embedding_error_service` | `apps/catalog/test_rag_service.py` |
| 19 | `catalog/items/verify` | `POST` | `internal_catalog_items_verify` | `apps.catalog.internal_views.catalog_items_verify_view` | `apps.catalog.rag_service.verify_items_service` | `apps/catalog/test_rag_service.py` |
| 20 | `catalog/facets` | `GET` | `internal_catalog_facets` | `apps.catalog.internal_views.catalog_facets_view` | `apps.catalog.rag_service.get_catalog_facets_service` | `apps/catalog/test_rag_service.py` |
| 21 | `store/policies` | `GET` | `internal_store_policies` | `apps.core.internal_views.store_policies_view` | `apps.core.services.store_policies_service.get_store_policies_payload` | `tests/test_store_policies_endpoint.py`, `tests/test_internal_csrf_exemption.py` |

## 4. Known Unused / Legacy Artifacts (Stage-B Cleanup Backlog)

- Unused duplicate templates (12 files): `templates/catalog/{about,create_product,edit_product,home,product,search}.html` and `templates/orders/{checkout,edit_profile,login,order_summary,profile,signup}.html` (active views render root `templates/*.html`).
- Legacy analytics template: `templates/analytics/forecast.html` (both `/analytics/scenario-lab/` and `/analytics/forecast/` now render `scenario_lab.html`).
- Unwired CBVs: `CreateProductView`, `EditProductView`, `AboutView` (`apps/catalog/views.py`); `ProfileView`, `EditProfileView` (`apps/orders/views.py`).
- Empty/legacy module: `apps/analytics/services.py` (shadowed by `apps/analytics/services/` package).
- Legacy local chat widget: `static/js/chat-widget.js` (explicitly marked `LEGACY / DEPRECATED LOCAL IMPLEMENTATION`; `templates/base.html` loads the hosted Gateway bundle instead).
