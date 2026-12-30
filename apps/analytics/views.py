"""
apps/analytics/views.py

Web Presentation Layer & API Endpoints for the Analytics module.
Contains distinct views for Dashboard, Scenario Lab, Data Simulator, and AI Chat Assistant.
"""

import json
import os
from collections import Counter

from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views import View

from apps.analytics.services import (
    export_sales_to_excel,
    export_scenario_to_excel,
    export_scenario_to_pdf,
    get_dashboard_kpis,
    get_generation_progress,
    get_product_performance_series,
    get_scenario_baseline,
    get_simulator_config,
    is_simulator_execution_allowed,
    save_simulator_config,
    start_async_dataset_generation,
)
from apps.analytics.services.kpi_service import (
    CATEGORICAL_PALETTE,
    _clean_category_label,
)
from apps.catalog.models import Category


@method_decorator(staff_member_required(login_url='login'), name='dispatch')
class DashboardView(View):
    """
    Main Managerial Dashboard view.
    Renders real-time KPIs and Top products, including per-product cost/margin data
    computed directly in the same query that produces the Top 8 list (see kpi_service.py).
    """
    template_name = 'analytics/dashboard.html'

    def get(self, request):
        context = get_dashboard_kpis(
            range_key=request.GET.get('range'),
            start_date=request.GET.get('start'),
            end_date=request.GET.get('end'),
            month=request.GET.get('month'),
            category=request.GET.get('category'),
        )
        if (
            request.GET.get('format') == 'json'
            or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        ):
            payload = {
                'active_range': context['active_range'],
                'active_range_label': context['active_range_label'],
                'active_month_key': context['active_month_key'],
                'is_partial_month': context['is_partial_month'],
                'active_category': context['active_category'],
                'comparison_label': context['comparison_label'],
                'filter_start': context['filter_start'],
                'filter_end': context['filter_end'],
                'available_months': context['available_months'],
                'product_categories': context['product_categories'],
                'total_catalog_skus': context['total_catalog_skus'],
                'total_matching_products': context['total_matching_products'],
                'monthly_revenue': context['monthly_revenue'],
                'monthly_revenue_mom_pct': context['monthly_revenue_mom_pct'],
                'gross_profit': context['gross_profit'],
                'gross_margin_pct': context['gross_margin_pct'],
                'monthly_orders_count': context['monthly_orders_count'],
                'monthly_orders_mom_pct': context['monthly_orders_mom_pct'],
                'active_customers_count': context['active_customers_count'],
                'avg_units_per_order': context['avg_units_per_order'],
                'avg_order_value': context['avg_order_value'],
                'avg_order_value_mom_pct': context['avg_order_value_mom_pct'],
                'prior_aov': context['prior_aov'],
                'historical_avg_aov': context['historical_avg_aov'],
                'abandoned_carts_count': context['abandoned_carts_count'],
                'abandonment_rate_pct': context['abandonment_rate_pct'],
                'abandoned_potential_revenue': context['abandoned_potential_revenue'],
                'abandonment_rate_delta_pp': context['abandonment_rate_delta_pp'],
                'signals': context['signals'],
                'category_breakdown': context['category_breakdown'],
                'trend_data': json.loads(context['trend_data_json']),
                'products_tabs': json.loads(context['products_tabs_json']),
            }
            return JsonResponse(payload)
        return render(request, self.template_name, context)


AnalyticsDashboardView = DashboardView


@method_decorator(staff_member_required(login_url='login'), name='dispatch')
class ProductPerformanceView(View):
    """
    API endpoint powering the Dashboard's Top 8 table row-click detail panel:
    monthly revenue/units time series plus core product data for a single item.
    """
    def get(self, request, item_id):
        data = get_product_performance_series(
            item_id,
            range_key=request.GET.get('range'),
            start_date=request.GET.get('start'),
            end_date=request.GET.get('end'),
            month=request.GET.get('month'),
        )
        if data is None:
            return JsonResponse({'status': 'error', 'message': 'Product not found.'}, status=404)
        return JsonResponse(data)


@method_decorator(staff_member_required(login_url='login'), name='dispatch')
class ScenarioLabView(View):
    """
    Scenario Lab analytics view (replaces legacy Forecast & Trends).
    Renders interactive what-if profit simulations grounded in real DB baselines.
    """
    template_name = 'analytics/scenario_lab.html'

    def get(self, request):
        scope = request.GET.get('scope') or 'all'
        period = request.GET.get('period') or '12m'
        baseline = get_scenario_baseline(scope=scope, period=period)
        context = {
            'baseline': baseline,
            'baseline_json': json.dumps(baseline),
        }
        return render(request, self.template_name, context)


@method_decorator(staff_member_required(login_url='login'), name='dispatch')
class ScenarioBaselineView(View):
    """
    API endpoint returning real database baseline metrics for Scenario Lab scopes and periods.
    """
    def get(self, request):
        scope = request.GET.get('scope') or 'all'
        period = request.GET.get('period') or '12m'
        return JsonResponse(get_scenario_baseline(scope=scope, period=period))


@method_decorator(staff_member_required(login_url='login'), name='dispatch')
class ScenarioExportExcelView(View):
    """
    Exports the active Scenario Lab state (and optional saved comparison scenarios)
    as a formatted multi-sheet Excel (.xlsx) workbook.
    """
    def post(self, request):
        try:
            body = json.loads(request.body.decode('utf-8')) if request.body else {}
            if not isinstance(body, dict):
                return JsonResponse({'status': 'error', 'message': 'Expected JSON object payload.'}, status=400)
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({'status': 'error', 'message': 'Invalid JSON payload.'}, status=400)
        return export_scenario_to_excel(body)


@method_decorator(staff_member_required(login_url='login'), name='dispatch')
class ScenarioExportPdfView(View):
    """
    Exports the active Scenario Lab simulation as a crisp single-page A4
    light-mode executive PDF brief with a vector waterfall chart.
    """
    def post(self, request):
        try:
            body = json.loads(request.body.decode('utf-8')) if request.body else {}
            if not isinstance(body, dict):
                return JsonResponse({'status': 'error', 'message': 'Expected JSON object payload.'}, status=400)
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({'status': 'error', 'message': 'Invalid JSON payload.'}, status=400)
        return export_scenario_to_pdf(body)


ForecastView = ScenarioLabView
AnalyticsForecastView = ScenarioLabView


def _get_populated_category_counts():
    """
    Return [(category_name, product_count), ...] for populated categories,
    preferring the live catalog DB and falling back to amazon_ingest_cache.json
    when the DB catalog is empty (e.g. fresh SQLite dev/test DB).
    """
    db_rows = list(
        Category.objects.annotate(product_count=Count('items'))
        .filter(product_count__gt=0)
        .values_list('name', 'product_count')
    )
    if db_rows:
        return db_rows

    cache_path = os.path.join(
        os.path.dirname(__file__), 'data', 'amazon_ingest_cache.json'
    )
    if os.path.exists(cache_path):
        try:
            with open(cache_path, encoding='utf-8') as fh:
                payload = json.load(fh)
            counts = Counter(
                p.get('category') for p in payload.get('products', []) if p.get('category')
            )
            return [(name, cnt) for name, cnt in counts.items() if cnt > 0]
        except (OSError, ValueError, TypeError):
            return []
    return []


def get_simulator_spotlight_categories(limit: int = None):
    """
    Select populated categories for the Synthetic Data Simulator UI, ordered by
    configured weight desc, product count desc, and name asc, using tokens.css
    colors. Excludes unpopulated categories such as missing
    Beauty_and_Personal_Care. Pass limit=None to return all populated categories.
    """
    sim_config = get_simulator_config()
    cat_weights = sim_config.get('category_weights', {})
    populated = _get_populated_category_counts()

    ranked = sorted(
        populated,
        key=lambda row: (-float(cat_weights.get(row[0], 0.5)), -int(row[1]), row[0]),
    )
    selected = ranked if limit is None else ranked[:limit]
    spotlight = []
    for idx, (cat_key, product_count) in enumerate(selected):
        weight = float(cat_weights.get(cat_key, 0.5))
        weight = max(0.1, min(2.0, round(weight, 1)))
        spotlight.append({
            'key': cat_key,
            'label': _clean_category_label(cat_key),
            'product_count': int(product_count),
            'weight': weight,
            'color': CATEGORICAL_PALETTE[idx % len(CATEGORICAL_PALETTE)],
        })
    return spotlight


@method_decorator(staff_member_required(login_url='login'), name='dispatch')
class SimulatorView(View):
    """
    Synthetic Data Simulator view.
    Renders sliders for JSON configuration attributes and dataset generator control.
    """
    template_name = 'analytics/simulator.html'

    def get(self, request):
        sim_config = get_simulator_config()
        populated_counts = _get_populated_category_counts()
        spotlight_categories = get_simulator_spotlight_categories(limit=None)
        other_categories_count = 0
        context = {
            'simulator_config': sim_config,
            'simulator_config_json': json.dumps(sim_config),
            'spotlight_categories': spotlight_categories,
            'spotlight_categories_json': json.dumps(spotlight_categories),
            'other_categories_count': other_categories_count,
            'total_populated_categories': len(populated_counts),
        }
        return render(request, self.template_name, context)


@method_decorator(staff_member_required(login_url='login'), name='dispatch')
class AnalyticsChatView(View):
    """
    AI Managerial Chat view.
    Renders conversational assistant interface for real-time analytics insights.
    """
    template_name = 'analytics/ai_chat.html'

    def get(self, request):
        return render(request, self.template_name)


@method_decorator(staff_member_required(login_url='login'), name='dispatch')
class ExportSalesExcelView(View):
    """
    ETL data export endpoint to Excel format (.xlsx).
    """
    def get(self, request):
        return export_sales_to_excel()


@method_decorator(staff_member_required(login_url='login'), name='dispatch')
class SimulatorConfigView(View):
    """
    API endpoint for getting and updating dataset generation configuration weights.
    Modifying simulator configuration requires superuser privileges.
    """
    def get(self, request):
        config = get_simulator_config()
        return JsonResponse(config)

    def post(self, request):
        if not request.user.is_superuser:
            return JsonResponse(
                {'status': 'error', 'message': 'Superuser privileges are required to modify simulator configuration.'},
                status=403,
            )
        try:
            body = json.loads(request.body.decode('utf-8'))
            updated = save_simulator_config(body)
            return JsonResponse({'status': 'success', 'config': updated})
        except (ValueError, TypeError, UnicodeDecodeError) as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)


@method_decorator(staff_member_required(login_url='login'), name='dispatch')
class GenerateDatasetView(View):
    """
    API endpoint for initiating asynchronous dataset generation with slider parameters.
    Requires superuser privileges and blocks production runs unless ALLOW_PROD_SIMULATOR=true.
    """
    def post(self, request):
        if not request.user.is_superuser:
            return JsonResponse(
                {'status': 'error', 'message': 'Superuser privileges are required to regenerate the dataset.'},
                status=403,
            )
        if not is_simulator_execution_allowed():
            return JsonResponse(
                {
                    'status': 'error',
                    'message': (
                        'Synthetic dataset regeneration is disabled in production. '
                        'Set ALLOW_PROD_SIMULATOR=true to allow destructive regeneration.'
                    ),
                },
                status=403,
            )
        try:
            body = json.loads(request.body.decode('utf-8')) if request.body else {}
            if not isinstance(body, dict):
                return JsonResponse({'status': 'error', 'message': 'Expected JSON object payload.'}, status=400)
            config = body.get('config')
            seed = body.get('seed')
            if seed is not None:
                if isinstance(seed, bool):
                    return JsonResponse({'status': 'error', 'message': 'seed must be an integer.'}, status=400)
                try:
                    seed = int(seed)
                except (ValueError, TypeError):
                    return JsonResponse({'status': 'error', 'message': 'seed must be an integer.'}, status=400)

            started = start_async_dataset_generation(config_override=config, seed=seed)
            if started:
                return JsonResponse({'status': 'started', 'message': 'Dataset generation engine initiated.'})
            else:
                return JsonResponse({'status': 'running', 'message': 'Dataset generation is already in progress.'}, status=409)
        except PermissionError as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=403)
        except (ValueError, TypeError, UnicodeDecodeError) as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)


@method_decorator(staff_member_required(login_url='login'), name='dispatch')
class GenerationProgressView(View):
    """
    API endpoint for polling live dataset generation progress status and step logs.
    """
    def get(self, request):
        progress = get_generation_progress()
        return JsonResponse(progress)
