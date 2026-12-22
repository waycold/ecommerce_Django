"""
apps/analytics/views.py

Web Presentation Layer & API Endpoints for the Analytics module.
Contains distinct views for Dashboard, Forecast & Trends, Data Simulator, and AI Chat Assistant.
"""

import json
from django.views import View
from django.shortcuts import render
from django.http import JsonResponse, HttpResponseBadRequest
from django.utils.decorators import method_decorator
from django.contrib.admin.views.decorators import staff_member_required

from apps.analytics.services import (
    get_dashboard_kpis,
    get_product_performance_series,
    export_sales_to_excel,
    get_forecast_data,
    get_simulator_config,
    save_simulator_config,
    start_async_dataset_generation,
    get_generation_progress,
)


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
class ForecastView(View):
    """
    Forecast & Trends analytics view.
    Renders time-series sales predictions, seasonality, and category distribution.
    """
    template_name = 'analytics/forecast.html'

    def get(self, request):
        forecast_data = get_forecast_data()
        context = {
            'forecast_data': forecast_data,
            'forecast_data_json': json.dumps(forecast_data),
        }
        return render(request, self.template_name, context)


AnalyticsForecastView = ForecastView


@method_decorator(staff_member_required(login_url='login'), name='dispatch')
class SimulatorView(View):
    """
    Synthetic Data Simulator view.
    Renders sliders for JSON configuration attributes and dataset generator control.
    """
    template_name = 'analytics/simulator.html'

    def get(self, request):
        sim_config = get_simulator_config()
        context = {
            'simulator_config': sim_config,
            'simulator_config_json': json.dumps(sim_config),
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
    """
    def get(self, request):
        config = get_simulator_config()
        return JsonResponse(config)

    def post(self, request):
        try:
            body = json.loads(request.body.decode('utf-8'))
            updated = save_simulator_config(body)
            return JsonResponse({'status': 'success', 'config': updated})
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)


@method_decorator(staff_member_required(login_url='login'), name='dispatch')
class GenerateDatasetView(View):
    """
    API endpoint for initiating asynchronous dataset generation with slider parameters.
    """
    def post(self, request):
        try:
            body = json.loads(request.body.decode('utf-8')) if request.body else {}
            config = body.get('config')
            seed = body.get('seed')
            if seed is not None:
                try:
                    seed = int(seed)
                except ValueError:
                    seed = None

            started = start_async_dataset_generation(config_override=config, seed=seed)
            if started:
                return JsonResponse({'status': 'started', 'message': 'Dataset generation engine initiated.'})
            else:
                return JsonResponse({'status': 'running', 'message': 'Dataset generation is already in progress.'}, status=409)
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
