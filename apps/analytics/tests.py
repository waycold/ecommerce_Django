import io
import json
import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from openpyxl import load_workbook

from apps.analytics.services import (
    get_dashboard_kpis,
    get_forecast_data,
    get_product_performance_series,
    get_scenario_baseline,
)
from apps.analytics.services.generator_service import get_simulator_config
from apps.analytics.services.kpi_service import (
    CATEGORICAL_PALETTE,
    CATEGORY_OTHER_COLOR,
    DASHBOARD_CACHE_VERSION_KEY,
    _clean_category_label,
    _shift_months,
    invalidate_dashboard_cache,
)
from apps.catalog.models import Brand, Category, Item, Supplier
from apps.orders.models import Order, OrderItem, OrderStatus, Profile


def _aware_dt(y, m, d, hour=12):
    dt = datetime.combine(date(y, m, d), time(hour, 0))
    return timezone.make_aware(dt, timezone.get_current_timezone())


class AnalyticsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        # Create static users and catalog data shared across tests
        cls.user = User.objects.create_user(username="normaluser", password="password123")
        cls.staff = User.objects.create_user(username="staffuser", password="password123", is_staff=True)

        cls.category = Category.objects.create(name="Tech")
        cls.brand = Brand.objects.create(name="BrandA")
        cls.supplier = Supplier.objects.create(name="SupA", country="Argentina")

        cls.item1 = Item.objects.create(
            title="Laptop Pro", price=1000.00, cost=600.00, stock=10,
            category=cls.category, brand=cls.brand, supplier=cls.supplier
        )
        cls.item2 = Item.objects.create(
            title="Wireless Mouse", price=50.00, cost=20.00, stock=50,
            category=cls.category, brand=cls.brand, supplier=cls.supplier
        )

    def _create_default_orders(self, ordered_date=None):
        paid_order = Order.objects.create(
            user=self.user,
            status=OrderStatus.PAID,
            total=1050.00,
            ordered_date=ordered_date,
        )
        OrderItem.objects.create(
            order=paid_order, item=self.item1, quantity=1,
            unit_price=1000.00, unit_cost=600.00, subtotal=1000.00,
        )
        OrderItem.objects.create(
            order=paid_order, item=self.item2, quantity=1,
            unit_price=50.00, unit_cost=20.00, subtotal=50.00,
        )

        pending_order = Order.objects.create(user=self.user, status=OrderStatus.PENDING, total=50.00)
        OrderItem.objects.create(
            order=pending_order, item=self.item2, quantity=1,
            unit_price=50.00, unit_cost=20.00, subtotal=50.00,
        )
        return paid_order, pending_order

    def test_security_access_restriction(self):
        # Anonymous user redirect to login
        response_anon = self.client.get('/analytics/dashboard/')
        self.assertEqual(response_anon.status_code, 302)
        self.assertIn('/login/', response_anon['Location'])

        # Non-staff user redirect to login
        self.client.force_login(self.user)
        response_user = self.client.get('/analytics/dashboard/')
        self.assertEqual(response_user.status_code, 302)
        self.assertIn('/login/', response_user['Location'])

        # Staff user allowed on Dashboard
        self.client.force_login(self.staff)
        response_staff = self.client.get('/analytics/dashboard/')
        self.assertEqual(response_staff.status_code, 200)
        self.assertContains(response_staff, "Management Dashboard")
        self.assertContains(response_staff, "Scenario Lab")
        self.assertContains(response_staff, "Data Simulator")

    def test_forecast_view(self):
        self.client.force_login(self.staff)
        response = self.client.get('/analytics/forecast/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Scenario Lab")
        self.assertContains(response, "Contribution Profit Bridge")
        self.assertNotContains(response, "Projected Next Month Revenue")

    def test_simulator_view(self):
        self.client.force_login(self.staff)
        response = self.client.get('/analytics/simulator/')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Synthetic Data Simulator")
        self.assertContains(response, "Generate Dataset")

    def test_simulator_redesign_markup_and_default_weights(self):
        self.client.force_login(self.staff)
        response = self.client.get('/analytics/simulator/')
        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')

        # Scoped assets loaded with version parameter
        self.assertIn('static/css/views/simulator.css?v=2.0', html)
        self.assertIn('static/js/simulator.js?v=2.0', html)

        # All 4 preset labels
        for preset_label in (
            'Balanced E-Commerce',
            'Heavy Pareto (80/20)',
            'High Inflation Stress',
            'Global Expansion',
        ):
            self.assertIn(preset_label, html)

        # 4-segment Sales Weight Distribution bar container and helper buttons
        self.assertIn('Sales Weight Distribution', html)
        self.assertIn('Fill Long Tail', html)
        self.assertIn('Normalize to 100%', html)

        # CLI command block
        self.assertIn('python manage.py generate_data --seed', html)

        # Exactly 6 info-tip buttons/elements
        info_tip_matches = re.findall(r'class="[^"]*\binfo-tip\b[^"]*"', html)
        self.assertEqual(len(info_tip_matches), 6)

        # Legacy patterns absent from the Simulator view markup (base_analytics.html
        # intentionally retains legacy CSS for unmigrated views like ai_chat.html).
        sim_start = html.find('<div class="sim-view"')
        sim_end = html.find('</main>', sim_start)
        self.assertGreater(sim_start, -1)
        self.assertGreater(sim_end, sim_start)
        sim_markup = html[sim_start:sim_end]
        for legacy in ('analytics-card', '<style', 'form-range', 'sim-sticky-panel'):
            self.assertNotIn(legacy, sim_markup)

        # Stored product tier weights sum to 1.00
        tiers = get_simulator_config()['product_tiers']
        weight_sum = sum(float(tier['sales_weight']) for tier in tiers.values())
        self.assertAlmostEqual(weight_sum, 1.0, places=4)

    @override_settings(
        CACHES={
            'default': {
                'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                'LOCATION': 'sim-cache-invalidation-test',
            }
        }
    )
    def test_invalidate_dashboard_cache_clears_dashboard_and_scenario_lab(self):
        cache.clear()
        try:
            now = timezone.now()
            self._create_default_orders(ordered_date=now)

            # Warm both caches
            kpis_initial = get_dashboard_kpis(use_cache=True)
            scenario_initial = get_scenario_baseline(scope='all', period='all', use_cache=True)
            self.assertEqual(kpis_initial['monthly_revenue'], 1050.0)
            self.assertEqual(kpis_initial['monthly_orders_count'], 1)
            self.assertEqual(scenario_initial['revenue'], 1050.0)
            self.assertEqual(scenario_initial['orders_count'], 1)

            initial_version = cache.get(DASHBOARD_CACHE_VERSION_KEY) or 0

            # Add a second paid order; cached reads must remain stale
            extra_order = Order.objects.create(
                user=self.user,
                status=OrderStatus.PAID,
                total=200.00,
                ordered_date=now,
            )
            OrderItem.objects.create(
                order=extra_order,
                item=self.item2,
                quantity=4,
                unit_price=50.00,
                unit_cost=20.00,
                subtotal=200.00,
            )

            kpis_stale = get_dashboard_kpis(use_cache=True)
            scenario_stale = get_scenario_baseline(scope='all', period='all', use_cache=True)
            self.assertEqual(kpis_stale['monthly_revenue'], 1050.0)
            self.assertEqual(kpis_stale['monthly_orders_count'], 1)
            self.assertEqual(scenario_stale['revenue'], 1050.0)
            self.assertEqual(scenario_stale['orders_count'], 1)

            # Invalidate bumps shared cache version and forces fresh reads
            bumped_version = invalidate_dashboard_cache()
            self.assertGreater(bumped_version, initial_version)
            self.assertEqual(cache.get(DASHBOARD_CACHE_VERSION_KEY), bumped_version)

            kpis_fresh = get_dashboard_kpis(use_cache=True)
            scenario_fresh = get_scenario_baseline(scope='all', period='all', use_cache=True)
            self.assertEqual(kpis_fresh['monthly_revenue'], 1250.0)
            self.assertEqual(kpis_fresh['monthly_orders_count'], 2)
            self.assertEqual(scenario_fresh['revenue'], 1250.0)
            self.assertEqual(scenario_fresh['orders_count'], 2)
        finally:
            cache.clear()

    def test_export_excel_endpoint(self):
        self._create_default_orders()
        self.client.force_login(self.staff)
        response = self.client.get('/analytics/export/excel/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )

        wb = load_workbook(io.BytesIO(response.content))
        self.assertIn('Sales_Report_ETL', wb.sheetnames)
        ws = wb['Sales_Report_ETL']
        rows = list(ws.iter_rows(values_only=True))
        expected_headers = (
            'Order ID', 'Order Date', 'Order Status', 'Payment Method', 'Customer',
            'Product', 'Category', 'Quantity', 'Historical Unit Price',
            'Historical Unit Cost', 'Subtotal ($)', 'Net Profit ($)', 'Margin (%)',
        )
        self.assertEqual(rows[0], expected_headers)

        data_rows = rows[1:]
        # 2 items in paid_order + 1 item in pending_order = 3 exported OrderItem rows
        self.assertEqual(len(data_rows), 3)
        laptop_row = next(r for r in data_rows if r[5] == 'Laptop Pro')
        self.assertEqual(laptop_row[2], OrderStatus.PAID)
        self.assertEqual(laptop_row[4], 'normaluser')
        self.assertEqual(laptop_row[6], 'Tech')
        self.assertEqual(laptop_row[7], 1)
        self.assertEqual(float(laptop_row[10]), 1000.0)
        self.assertEqual(float(laptop_row[11]), 400.0)
        self.assertEqual(float(laptop_row[12]), 40.0)

    def test_kpi_service(self):
        # Assign ordered_date so the paid order is indexed into the monthly KPI window.
        self._create_default_orders(ordered_date=timezone.now())

        kpis = get_dashboard_kpis()
        self.assertEqual(kpis['monthly_revenue'], 1050.0)
        self.assertEqual(kpis['monthly_orders_count'], 1)
        self.assertEqual(kpis['avg_order_value'], 1050.0)
        self.assertEqual(kpis['active_customers_count'], 1)
        self.assertEqual(kpis['abandoned_carts_count'], 1)
        self.assertEqual(len(kpis['top_products']), 2)
        self.assertEqual(kpis['top_products'][0]['item__id'], self.item1.id)
        self.assertEqual(kpis['top_products'][0]['item__title'], 'Laptop Pro')
        self.assertEqual(kpis['top_products'][0]['total_units_sold'], 1)
        self.assertEqual(kpis['top_products'][0]['total_revenue_generated'], 1000.0)
        self.assertEqual(kpis['top_products'][1]['item__id'], self.item2.id)
        self.assertEqual(kpis['top_products'][1]['total_units_sold'], 1)
        self.assertEqual(kpis['top_products'][1]['total_revenue_generated'], 50.0)

    def test_forecast_service(self):
        # Seed 3 distinct complete past months (slightly non-collinear so OLS
        # regression produces a non-zero residual margin as well as slope).
        now_local = timezone.localtime(timezone.now())
        for months_back, amount in ((3, 100.00), (2, 180.00), (1, 300.00)):
            y, m = _shift_months(now_local.year, now_local.month, -months_back)
            order = Order.objects.create(
                user=self.user,
                status=OrderStatus.PAID,
                total=amount,
                ordered_date=_aware_dt(y, m, 15),
            )
            OrderItem.objects.create(
                order=order,
                item=self.item1,
                quantity=1,
                unit_price=amount,
                unit_cost=amount * 0.5,
                subtotal=amount,
            )

        forecast = get_forecast_data()
        self.assertEqual(len(forecast['months_labels']), 3)
        self.assertEqual(forecast['historical_revenue'], [100.0, 180.0, 300.0])
        self.assertEqual(len(forecast['forecast_revenue']), 3)
        self.assertEqual(forecast['category_labels'], ['Tech'])
        self.assertGreater(forecast['next_month_projected'], 0.0)
        self.assertEqual(forecast['next_month_projected'], forecast['forecast_revenue'][0])
        self.assertGreater(forecast['confidence_margin'], 0.0)
        for lower, projected, upper in zip(
            forecast['forecast_lower'],
            forecast['forecast_revenue'],
            forecast['forecast_upper'],
            strict=True,
        ):
            self.assertGreater(projected, 0.0)
            self.assertLess(lower, projected)
            self.assertLess(projected, upper)

    def test_simulator_config_api(self):
        self.client.force_login(self.staff)
        response = self.client.get('/analytics/api/simulator-config/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn('simulation_params', data)
        self.assertIn('product_tiers', data)

    def test_generation_progress_api(self):
        self.client.force_login(self.staff)
        response = self.client.get('/analytics/api/generation-progress/')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn('progress_pct', data)
        self.assertIn('is_running', data)

    def test_clean_category_label(self):
        self.assertEqual(_clean_category_label('Patio_Lawn_and_Garden'), 'Patio, Lawn & Garden')
        self.assertEqual(_clean_category_label('Arts_Crafts_and_Sewing'), 'Arts, Crafts & Sewing')
        self.assertEqual(_clean_category_label('Clothing_Shoes_and_Jewelry'), 'Clothing, Shoes & Jewelry')
        self.assertEqual(_clean_category_label('Home_and_Garden'), 'Home & Garden')
        self.assertEqual(_clean_category_label('Video_Games'), 'Video Games')
        self.assertEqual(_clean_category_label('Electronics'), 'Electronics')
        self.assertEqual(_clean_category_label(None), 'Uncategorized')
        self.assertEqual(_clean_category_label('   '), 'Uncategorized')

    def test_kpi_service_falls_back_to_latest_month_when_current_month_empty(self):
        two_months_ago = timezone.now() - timedelta(days=65)
        order = Order.objects.create(
            user=self.user,
            status=OrderStatus.PAID,
            total=750.00,
            ordered_date=two_months_ago,
        )
        OrderItem.objects.create(
            order=order,
            item=self.item1,
            quantity=1,
            unit_price=750.00,
            unit_cost=400.00,
            subtotal=750.00,
        )

        kpis = get_dashboard_kpis()
        self.assertEqual(kpis['active_range'], 'latest')
        self.assertFalse(kpis['is_partial_month'])
        self.assertEqual(kpis['monthly_revenue'], 750.0)
        self.assertEqual(kpis['monthly_orders_count'], 1)
        self.assertEqual(kpis['avg_order_value'], 750.0)
        self.assertIn('(Latest Complete)', kpis['active_range_label'])
        self.assertEqual(len(kpis['top_products']), 1)
        self.assertEqual(kpis['top_products'][0]['item__id'], self.item1.id)

    def test_latest_complete_month_default_and_explicit_partial_month(self):
        now_local = timezone.localtime(timezone.now())
        cur_y, cur_m = now_local.year, now_local.month
        prev_y, prev_m = _shift_months(cur_y, cur_m, -1)

        # 10 complete orders in M-1
        for i in range(10):
            o = Order.objects.create(
                user=self.user,
                status=OrderStatus.PAID,
                total=100.00,
                ordered_date=_aware_dt(prev_y, prev_m, min(i + 1, 28)),
            )
            OrderItem.objects.create(
                order=o,
                item=self.item2,
                quantity=2,
                unit_price=50.00,
                unit_cost=20.00,
                subtotal=100.00,
            )

        # 1 partial order in current month M
        partial_order = Order.objects.create(
            user=self.user,
            status=OrderStatus.PAID,
            total=1000.00,
            ordered_date=_aware_dt(cur_y, cur_m, 1),
        )
        OrderItem.objects.create(
            order=partial_order,
            item=self.item1,
            quantity=1,
            unit_price=1000.00,
            unit_cost=600.00,
            subtotal=1000.00,
        )

        # Default picks M-1 (latest complete)
        kpis_default = get_dashboard_kpis()
        self.assertEqual(kpis_default['active_range'], 'latest')
        self.assertEqual(kpis_default['active_month_key'], f'{prev_y:04d}-{prev_m:02d}')
        self.assertFalse(kpis_default['is_partial_month'])
        self.assertEqual(kpis_default['monthly_orders_count'], 10)
        self.assertEqual(kpis_default['monthly_revenue'], 1000.0)
        self.assertIn('(Latest Complete)', kpis_default['active_range_label'])

        # available_months lists current month first with is_partial=True and (MTD)
        self.assertEqual(kpis_default['available_months'][0]['value'], f'{cur_y:04d}-{cur_m:02d}')
        self.assertTrue(kpis_default['available_months'][0]['is_partial'])
        self.assertIn('(MTD)', kpis_default['available_months'][0]['label'])
        self.assertFalse(kpis_default['available_months'][1]['is_partial'])

        # Explicit ?range=month&month=<current_ym> selects partial current month
        self.client.force_login(self.staff)
        cur_ym_str = f'{cur_y:04d}-{cur_m:02d}'
        res_cur = self.client.get(f'/analytics/dashboard/?range=month&month={cur_ym_str}')
        self.assertEqual(res_cur.status_code, 200)
        self.assertEqual(res_cur.context['active_range'], 'month')
        self.assertEqual(res_cur.context['active_month_key'], cur_ym_str)
        self.assertTrue(res_cur.context['is_partial_month'])
        self.assertEqual(res_cur.context['monthly_orders_count'], 1)
        self.assertEqual(res_cur.context['monthly_revenue'], 1000.0)

        # Trend marks active_index for the selected month
        trend = json.loads(res_cur.context['trend_data_json'])
        self.assertEqual(trend['granularity'], 'month')
        self.assertEqual(trend['month_keys'][trend['active_index']], cur_ym_str)

        # Invalid month string falls back safely to 'latest'
        res_bad = self.client.get('/analytics/dashboard/?range=month&month=not-a-month')
        self.assertEqual(res_bad.status_code, 200)
        self.assertEqual(res_bad.context['active_range'], 'latest')
        self.assertEqual(res_bad.context['active_month_key'], f'{prev_y:04d}-{prev_m:02d}')

    def test_kpi_revenue_reconciles_with_donut_ignoring_shipping_and_discount(self):
        now_local = timezone.localtime(timezone.now())
        prev_y, prev_m = _shift_months(now_local.year, now_local.month, -1)

        home_cat = Category.objects.create(name="Home_and_Garden")
        lamp = Item.objects.create(
            title="Desk Lamp", price=200.00, cost=80.00, stock=10,
            category=home_cat, brand=self.brand, supplier=self.supplier,
        )

        # Order.total includes +500 shipping and -50 discount, but KPI Net Revenue must
        # match OrderItem.subtotal sum (1000 + 200 = 1200) to reconcile with Donut.
        o = Order.objects.create(
            user=self.user,
            status=OrderStatus.PAID,
            shipping_cost=500.00,
            discount=50.00,
            total=1650.00,
            ordered_date=_aware_dt(prev_y, prev_m, 15),
        )
        OrderItem.objects.create(
            order=o, item=self.item1, quantity=1,
            unit_price=1000.00, unit_cost=600.00, subtotal=1000.00,
        )
        OrderItem.objects.create(
            order=o, item=lamp, quantity=1,
            unit_price=200.00, unit_cost=80.00, subtotal=200.00,
        )

        kpis = get_dashboard_kpis()
        donut_total = round(sum(c['revenue'] for c in kpis['category_breakdown']), 2)
        self.assertEqual(kpis['monthly_revenue'], 1200.0)
        self.assertEqual(donut_total, 1200.0)
        self.assertEqual(kpis['monthly_revenue'], donut_total)
        self.assertEqual(kpis['avg_order_value'], 1200.0)
        self.assertEqual(kpis['gross_cost'], 680.0)
        self.assertEqual(kpis['gross_profit'], 520.0)
        self.assertEqual(kpis['gross_margin_pct'], round((520.0 / 1200.0) * 100, 1))
        self.assertEqual(kpis['total_units_sold'], 2)
        self.assertEqual(kpis['avg_units_per_order'], 2.0)

    def test_dashboard_server_side_date_range_filters(self):
        now = timezone.now()
        home_cat = Category.objects.create(name="Home_and_Garden")
        home_item = Item.objects.create(
            title="Desk Lamp", price=200.00, cost=80.00, stock=20,
            category=home_cat, brand=self.brand, supplier=self.supplier,
        )

        specs = [
            (now - timedelta(days=5), 100.00, self.item1),
            (now - timedelta(days=90), 200.00, home_item),
            (now - timedelta(days=250), 400.00, self.item2),
            (now - timedelta(days=500), 800.00, self.item1),
        ]
        for dt, amount, item in specs:
            o = Order.objects.create(
                user=self.user,
                status=OrderStatus.PAID,
                total=amount,
                ordered_date=dt,
            )
            OrderItem.objects.create(
                order=o,
                item=item,
                quantity=1,
                unit_price=amount,
                unit_cost=amount * 0.5,
                subtotal=amount,
            )

        self.client.force_login(self.staff)

        res_30d = self.client.get('/analytics/dashboard/?range=30d')
        self.assertEqual(res_30d.status_code, 200)
        self.assertEqual(res_30d.context['active_range'], '30d')
        self.assertEqual(res_30d.context['monthly_revenue'], 100.0)
        self.assertEqual(res_30d.context['monthly_orders_count'], 1)
        trend_30d = json.loads(res_30d.context['trend_data_json'])
        self.assertEqual(trend_30d['granularity'], 'day')
        self.assertEqual(len(trend_30d['labels']), 30)

        res_6m = self.client.get('/analytics/dashboard/?range=6m')
        self.assertEqual(res_6m.status_code, 200)
        self.assertEqual(res_6m.context['active_range'], '6m')
        self.assertEqual(res_6m.context['monthly_revenue'], 300.0)
        self.assertEqual(res_6m.context['monthly_orders_count'], 2)
        trend_6m = json.loads(res_6m.context['trend_data_json'])
        self.assertEqual(len(trend_6m['labels']), 6)

        res_1y = self.client.get('/analytics/dashboard/?range=1y')
        self.assertEqual(res_1y.status_code, 200)
        self.assertEqual(res_1y.context['active_range'], '1y')
        self.assertEqual(res_1y.context['monthly_revenue'], 700.0)
        self.assertEqual(res_1y.context['monthly_orders_count'], 3)
        trend_1y = json.loads(res_1y.context['trend_data_json'])
        self.assertEqual(len(trend_1y['labels']), 12)

        res_all = self.client.get('/analytics/dashboard/?range=all')
        self.assertEqual(res_all.status_code, 200)
        self.assertEqual(res_all.context['active_range'], 'all')
        self.assertEqual(res_all.context['monthly_revenue'], 1500.0)
        self.assertEqual(res_all.context['monthly_orders_count'], 4)
        self.assertIsNone(res_all.context['monthly_revenue_mom_pct'])

        custom_start = (now - timedelta(days=100)).date().isoformat()
        custom_end = (now - timedelta(days=80)).date().isoformat()
        res_custom = self.client.get(
            f'/analytics/dashboard/?range=custom&start={custom_start}&end={custom_end}'
        )
        self.assertEqual(res_custom.status_code, 200)
        self.assertEqual(res_custom.context['active_range'], 'custom')
        self.assertEqual(res_custom.context['monthly_revenue'], 200.0)
        self.assertEqual(res_custom.context['category_breakdown'][0]['label'], 'Home & Garden')
        self.assertEqual(res_custom.context['category_breakdown'][0]['color'], '#26A69A')

        # Invalid custom range falls back safely to 'latest'.
        res_invalid = self.client.get('/analytics/dashboard/?range=custom&start=bad&end=date')
        self.assertEqual(res_invalid.status_code, 200)
        self.assertEqual(res_invalid.context['active_range'], 'latest')

        # Swapped custom bounds still filter cleanly.
        res_swapped = self.client.get(
            f'/analytics/dashboard/?range=custom&start={custom_end}&end={custom_start}'
        )
        self.assertEqual(res_swapped.status_code, 200)
        self.assertEqual(res_swapped.context['active_range'], 'custom')
        self.assertEqual(res_swapped.context['monthly_revenue'], 200.0)

    def test_category_cross_filtering_preserves_full_donut(self):
        now_local = timezone.localtime(timezone.now())
        prev_y, prev_m = _shift_months(now_local.year, now_local.month, -1)

        patio_cat = Category.objects.create(name="Patio_Lawn_and_Garden")
        patio_item = Item.objects.create(
            title="Garden Hose", price=200.00, cost=100.00, stock=15,
            category=patio_cat, brand=self.brand, supplier=self.supplier,
        )

        o1 = Order.objects.create(
            user=self.user, status=OrderStatus.PAID, total=1000.00,
            ordered_date=_aware_dt(prev_y, prev_m, 10),
        )
        OrderItem.objects.create(
            order=o1, item=self.item1, quantity=1,
            unit_price=1000.00, unit_cost=600.00, subtotal=1000.00,
        )
        o2 = Order.objects.create(
            user=self.user, status=OrderStatus.PAID, total=200.00,
            ordered_date=_aware_dt(prev_y, prev_m, 12),
        )
        OrderItem.objects.create(
            order=o2, item=patio_item, quantity=1,
            unit_price=200.00, unit_cost=100.00, subtotal=200.00,
        )

        self.client.force_login(self.staff)
        res = self.client.get('/analytics/dashboard/?category=Patio%2C+Lawn+%26+Garden')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.context['active_category'], 'Patio, Lawn & Garden')
        self.assertEqual(res.context['monthly_revenue'], 200.0)
        self.assertEqual(res.context['monthly_orders_count'], 1)
        self.assertEqual(res.context['gross_profit'], 100.0)

        # Donut keeps BOTH categories and marks only the selected slice active
        breakdown = res.context['category_breakdown']
        self.assertEqual(len(breakdown), 2)
        active_flags = {c['label']: c['is_active'] for c in breakdown}
        self.assertEqual(active_flags, {'Tech': False, 'Patio, Lawn & Garden': True})

        # Colors match DESIGN.md §3.3 palette in rank order
        self.assertEqual(breakdown[0]['color'], '#26A69A')
        self.assertEqual(breakdown[1]['color'], '#E09F3E')

        # Trend and products respect the active category filter
        trend = json.loads(res.context['trend_data_json'])
        self.assertEqual(trend['revenue'][trend['active_index']], 200.0)
        self.assertEqual(trend['orders'][trend['active_index']], 1)
        self.assertEqual(trend['gross_profit'][trend['active_index']], 100.0)

        tabs = json.loads(res.context['products_tabs_json'])
        self.assertEqual(tabs['totals']['top_revenue'], 1)
        self.assertEqual(tabs['top_revenue'][0]['item_id'], patio_item.id)
        self.assertEqual(tabs['top_revenue'][0]['category_color'], '#E09F3E')

    def test_categorical_palette_and_other_rollup(self):
        now_local = timezone.localtime(timezone.now())
        prev_y, prev_m = _shift_months(now_local.year, now_local.month, -1)

        order = Order.objects.create(
            user=self.user, status=OrderStatus.PAID, total=0.00,
            ordered_date=_aware_dt(prev_y, prev_m, 10),
        )
        # Create 10 distinct categories so top 8 + Other rollup (9 slices) happens
        for idx in range(10):
            cat = Category.objects.create(name=f"Cat_{idx}")
            item = Item.objects.create(
                title=f"Product {idx}", price=100.00, cost=50.00, stock=10,
                category=cat, brand=self.brand, supplier=self.supplier,
            )
            rev = (10 - idx) * 100.00
            OrderItem.objects.create(
                order=order, item=item, quantity=1,
                unit_price=rev, unit_cost=rev * 0.5, subtotal=rev,
            )

        kpis = get_dashboard_kpis()
        breakdown = kpis['category_breakdown']
        self.assertEqual(len(CATEGORICAL_PALETTE), 8)
        self.assertEqual(len(breakdown), 9)
        self.assertEqual([c['color'] for c in breakdown[:8]], CATEGORICAL_PALETTE[:8])
        self.assertEqual(breakdown[8]['label'], 'Other')
        self.assertEqual(breakdown[8]['color'], CATEGORY_OTHER_COLOR)
        self.assertEqual(breakdown[8]['revenue'], 300.0)  # 200 + 100

        # Products belonging to rolled-up categories reuse #6E7385
        tabs = json.loads(kpis['products_tabs_json'])
        tail_prod = next(p for p in tabs['top_revenue'] if p['category_label'] == 'Cat 8')
        self.assertEqual(tail_prod['category_color'], CATEGORY_OTHER_COLOR)

    def test_business_signals_and_tabbed_products(self):
        now_local = timezone.localtime(timezone.now())
        prev_y, prev_m = _shift_months(now_local.year, now_local.month, -1)

        cat_other = Category.objects.create(name="Home_and_Garden")
        low_margin_item = Item.objects.create(
            title="Low Margin Gadget", price=100.00, cost=90.00, stock=5,
            category=cat_other, brand=self.brand, supplier=self.supplier,
        )
        unsold_item = Item.objects.create(
            title="Dusty Shelf Item", price=40.00, cost=20.00, stock=5,
            category=cat_other, brand=self.brand, supplier=self.supplier,
        )

        order = Order.objects.create(
            user=self.user, status=OrderStatus.PAID, total=1100.00,
            ordered_date=_aware_dt(prev_y, prev_m, 11),
        )
        OrderItem.objects.create(
            order=order, item=self.item1, quantity=1,
            unit_price=1000.00, unit_cost=600.00, subtotal=1000.00,  # 40% margin
        )
        OrderItem.objects.create(
            order=order, item=low_margin_item, quantity=1,
            unit_price=100.00, unit_cost=90.00, subtotal=100.00,  # 10% margin (< 20% and < 25%)
        )

        kpis = get_dashboard_kpis()
        signals = kpis['signals']
        self.assertEqual(signals['active_catalog']['sold_skus'], 2)
        self.assertEqual(signals['active_catalog']['total_skus'], 4)
        self.assertEqual(signals['active_catalog']['sell_through_pct'], 50.0)
        self.assertEqual(signals['concentration_risk']['top_category'], 'Tech')
        self.assertTrue(signals['concentration_risk']['is_warning'])
        self.assertEqual(signals['margin_alert']['low_margin_count'], 1)
        self.assertEqual(signals['margin_alert']['threshold_pct'], 20)
        self.assertTrue(signals['margin_alert']['is_warning'])

        tabs = json.loads(kpis['products_tabs_json'])
        self.assertEqual(tabs['totals']['top_revenue'], 2)
        self.assertEqual(tabs['totals']['low_margin'], 1)
        self.assertEqual(tabs['totals']['slow_movers'], 4)
        self.assertEqual(tabs['low_margin'][0]['item_id'], low_margin_item.id)
        # Slow movers start with 0-unit unsold items alphabetically
        self.assertEqual(tabs['slow_movers'][0]['total_units_sold'], 0)
        self.assertIn(unsold_item.id, [p['item_id'] for p in tabs['slow_movers'][:2]])

    def test_abandonment_rate_and_delta_pp(self):
        now_local = timezone.localtime(timezone.now())
        cur_y, cur_m = now_local.year, now_local.month
        prev_y, prev_m = _shift_months(cur_y, cur_m, -1)
        prev2_y, prev2_m = _shift_months(cur_y, cur_m, -2)

        # Month prev2: 1 paid, 1 pending -> 50.0%
        o_p2 = Order.objects.create(
            user=self.user, status=OrderStatus.PAID, total=100.00,
            ordered_date=_aware_dt(prev2_y, prev2_m, 10),
        )
        OrderItem.objects.create(order=o_p2, item=self.item2, quantity=2, unit_price=50.00, unit_cost=20.00, subtotal=100.00)
        pend_p2 = Order.objects.create(
            user=self.user, status=OrderStatus.PENDING, total=50.00,
            ordered_date=_aware_dt(prev2_y, prev2_m, 11),
        )
        OrderItem.objects.create(order=pend_p2, item=self.item2, quantity=1, unit_price=50.00, unit_cost=20.00, subtotal=50.00)

        # Month prev: 3 paid, 1 pending -> 25.0% (delta = -25.0 pp)
        for d in (5, 10, 15):
            o = Order.objects.create(
                user=self.user, status=OrderStatus.PAID, total=100.00,
                ordered_date=_aware_dt(prev_y, prev_m, d),
            )
            OrderItem.objects.create(order=o, item=self.item2, quantity=2, unit_price=50.00, unit_cost=20.00, subtotal=100.00)
        pend_p1 = Order.objects.create(
            user=self.user, status=OrderStatus.PENDING, total=200.00,
            ordered_date=_aware_dt(prev_y, prev_m, 20),
        )
        OrderItem.objects.create(order=pend_p1, item=self.item2, quantity=3, unit_price=50.00, unit_cost=20.00, subtotal=150.00)

        kpis = get_dashboard_kpis(range_key='month', month=f'{prev_y:04d}-{prev_m:02d}')
        self.assertEqual(kpis['abandonment_rate_pct'], 25.0)
        self.assertEqual(kpis['abandoned_potential_revenue'], 150.0)
        self.assertEqual(kpis['abandonment_rate_delta_pp'], -25.0)

    def test_product_performance_series_drawer_enrichment(self):
        patio_cat = Category.objects.create(name="Patio_Lawn_and_Garden")
        item = Item.objects.create(
            title="Patio Table", price=200.00, cost=120.00, stock=10,
            category=patio_cat, brand=self.brand, supplier=self.supplier,
        )

        # Zero-paid-orders fallback returns unit margin and empty locations/profile
        empty_series = get_product_performance_series(item.id)
        self.assertEqual(empty_series['category'], 'Patio, Lawn & Garden')
        self.assertEqual(empty_series['gross_cost'], 120.0)
        self.assertEqual(empty_series['gross_profit'], 80.0)
        self.assertEqual(empty_series['gross_margin_pct'], 40.0)
        self.assertEqual(empty_series['top_locations'], [])
        self.assertEqual(empty_series['month_keys'], [])

        # Create buyers with profiles (>90% same country -> drill down to province)
        u_ret = User.objects.create_user(username="returning_buyer", password="password123")
        u_new = User.objects.create_user(username="new_buyer", password="password123")
        Profile.objects.create(user=u_ret, country="United States", province="California", city="LA")
        Profile.objects.create(user=u_new, country="United States", province="Texas", city="Austin")

        now_local = timezone.localtime(timezone.now())
        prev_y, prev_m = _shift_months(now_local.year, now_local.month, -1)
        o1 = Order.objects.create(user=u_ret, status=OrderStatus.PAID, total=400.00, ordered_date=_aware_dt(prev_y, prev_m, 5))
        OrderItem.objects.create(order=o1, item=item, quantity=2, unit_price=200.00, unit_cost=120.00, subtotal=400.00)
        o2 = Order.objects.create(user=u_ret, status=OrderStatus.PAID, total=200.00, ordered_date=_aware_dt(now_local.year, now_local.month, 5))
        OrderItem.objects.create(order=o2, item=item, quantity=1, unit_price=200.00, unit_cost=120.00, subtotal=200.00)
        o3 = Order.objects.create(user=u_new, status=OrderStatus.PAID, total=200.00, ordered_date=_aware_dt(now_local.year, now_local.month, 6))
        OrderItem.objects.create(order=o3, item=item, quantity=1, unit_price=200.00, unit_cost=120.00, subtotal=200.00)

        series = get_product_performance_series(item.id)
        self.assertEqual(series['category'], 'Patio, Lawn & Garden')
        self.assertEqual(len(series['month_keys']), 2)
        self.assertEqual(series['total_revenue'], 800.0)
        self.assertEqual(series['total_units'], 4)
        self.assertEqual(series['total_orders'], 3)
        self.assertEqual(series['gross_cost'], 480.0)
        self.assertEqual(series['gross_profit'], 320.0)
        self.assertEqual(series['gross_margin_pct'], 40.0)

        # >90% US -> groups by province
        loc_map = {loc['label']: loc['orders'] for loc in series['top_locations']}
        self.assertEqual(loc_map, {'California': 2, 'Texas': 1})

        profile = series['purchase_profile']
        self.assertEqual(profile['returning_buyers_count'], 1)
        self.assertEqual(profile['new_buyers_count'], 1)
        self.assertEqual(profile['returning_buyers_pct'], 50.0)
        self.assertEqual(profile['new_buyers_pct'], 50.0)
        self.assertEqual(profile['avg_units_per_order'], round(4 / 3, 1))

    def test_dashboard_additive_context_keys(self):
        now = timezone.now()
        order = Order.objects.create(
            user=self.user,
            status=OrderStatus.PAID,
            total=1050.00,
            ordered_date=now,
        )
        OrderItem.objects.create(
            order=order,
            item=self.item1,
            quantity=1,
            unit_price=1000.00,
            unit_cost=600.00,
            subtotal=1000.00,
        )
        OrderItem.objects.create(
            order=order,
            item=self.item2,
            quantity=1,
            unit_price=50.00,
            unit_cost=20.00,
            subtotal=50.00,
        )

        self.client.force_login(self.staff)
        response = self.client.get('/analytics/dashboard/')
        self.assertEqual(response.status_code, 200)

        for key in (
            'trend_data_json',
            'category_breakdown_json',
            'kpi_sparklines_json',
            'products_tabs_json',
            'signals',
            'available_months',
            'active_month_key',
            'is_partial_month',
            'active_category',
            'product_categories',
            'active_range',
            'active_range_label',
            'comparison_label',
            'filter_start',
            'filter_end',
            'abandoned_carts_mom_pct',
            'abandonment_rate_pct',
            'abandoned_potential_revenue',
            'abandonment_rate_delta_pp',
            'historical_avg_aov',
            'gross_cost',
            'gross_profit',
            'gross_margin_pct',
            'total_units_sold',
            'avg_units_per_order',
        ):
            self.assertIn(key, response.context)

        trend = json.loads(response.context['trend_data_json'])
        self.assertEqual(trend['granularity'], 'month')
        self.assertEqual(len(trend['labels']), 12)
        self.assertEqual(len(trend['month_keys']), 12)
        self.assertEqual(len(trend['revenue']), 12)
        self.assertEqual(len(trend['orders']), 12)
        self.assertEqual(len(trend['gross_profit']), 12)
        self.assertIsNotNone(trend['active_index'])

        categories = json.loads(response.context['category_breakdown_json'])
        self.assertEqual(len(categories), 1)
        self.assertEqual(categories[0]['pct'], 100.0)
        self.assertEqual(categories[0]['color'], '#26A69A')

        sparklines = json.loads(response.context['kpi_sparklines_json'])
        for sp_key in ('revenue', 'orders', 'aov', 'pending'):
            self.assertIn(sp_key, sparklines)
            self.assertEqual(sparklines[sp_key], [])

        top_products = response.context['top_products']
        self.assertEqual(len(top_products), 2)
        self.assertEqual(top_products[0]['rank_padded'], '01')
        self.assertEqual(top_products[0]['revenue_bar_pct'], 100.0)
        self.assertEqual(top_products[1]['rank_padded'], '02')
        self.assertEqual(top_products[1]['revenue_bar_pct'], 5.0)
        self.assertIn('category_label', top_products[0])
        self.assertEqual(top_products[0]['category_color'], '#26A69A')
        self.assertEqual(response.context['product_categories'], ['Tech'])

    def test_dashboard_all_time_labels_footer_count_and_versioned_assets(self):
        Order.objects.all().delete()
        now = timezone.now()
        order = Order.objects.create(
            user=self.user,
            status=OrderStatus.PAID,
            total=1050.00,
            ordered_date=now,
        )
        OrderItem.objects.create(
            order=order, item=self.item1, quantity=1,
            unit_price=1000.00, unit_cost=600.00, subtotal=1000.00,
        )
        OrderItem.objects.create(
            order=order, item=self.item2, quantity=1,
            unit_price=50.00, unit_cost=20.00, subtotal=50.00,
        )

        self.client.login(username="staffuser", password="password123")
        response = self.client.get('/analytics/dashboard/?range=all')
        self.assertEqual(response.status_code, 200)
        html = response.content.decode('utf-8')

        self.assertContains(response, 'All-time')
        self.assertNotContains(response, '>New</span>')
        normalized_html = ' '.join(html.split())
        self.assertIn('Showing 2 of 2 products', normalized_html)
        self.assertIn('Across 1 paid orders', normalized_html)
        self.assertNotIn('vs. $', normalized_html)

        for asset in (
            'css/tokens.css?v=3.1',
            'css/layout.css?v=3.1',
            'css/components.css?v=3.1',
            'css/views/dashboard.css?v=2.4',
            'js/chartTheme.js?v=3.1',
            'js/analytics_dashboard.js?v=2.4',
        ):
            self.assertIn(asset, html)

    def test_trend_incomplete_month_run_rate_projection(self):
        # Case 1: Pure run-rate projection (no prior-year month data).
        # Freeze at day 10 of 30-day Sep 2026 -> scale factor = 3.0.
        frozen_now = _aware_dt(2026, 9, 10, 12)
        for day in (2, 8):
            o = Order.objects.create(
                user=self.user,
                status=OrderStatus.PAID,
                total=100.00,
                ordered_date=_aware_dt(2026, 9, day, 12),
            )
            OrderItem.objects.create(
                order=o,
                item=self.item1,
                quantity=1,
                unit_price=100.00,
                unit_cost=60.00,
                subtotal=100.00,
            )

        with patch('apps.analytics.services.kpi_service.timezone.now', return_value=frozen_now):
            kpis_pure = get_dashboard_kpis(range_key='month', month='2026-09', use_cache=False)

        trend_pure = json.loads(kpis_pure['trend_data_json'])
        last_idx = len(trend_pure['labels']) - 1
        self.assertEqual(trend_pure['partial_index'], last_idx)
        self.assertEqual(trend_pure['partial_days_elapsed'], 10)
        self.assertEqual(trend_pure['partial_days_in_month'], 30)
        self.assertEqual(trend_pure['labels'][last_idx], "Sep '26*")
        self.assertEqual(trend_pure['revenue'][last_idx], 200.0)
        self.assertEqual(trend_pure['orders'][last_idx], 2)
        self.assertEqual(trend_pure['gross_profit'][last_idx], 80.0)
        self.assertEqual(trend_pure['projected_total'], {
            'revenue': 600.0,
            'orders': 6,
            'gross_profit': 240.0,
        })
        self.assertEqual(trend_pure['projected_remaining']['revenue'][last_idx], 400.0)
        self.assertEqual(trend_pure['projected_remaining']['orders'][last_idx], 4)
        self.assertEqual(trend_pure['projected_remaining']['gross_profit'][last_idx], 160.0)
        self.assertEqual(sum(trend_pure['projected_remaining']['revenue'][:-1]), 0.0)
        self.assertEqual(sum(trend_pure['projected_remaining']['orders'][:-1]), 0)
        self.assertEqual(sum(trend_pure['projected_remaining']['gross_profit'][:-1]), 0.0)

        # Case 2: Prior-year blended projection (Sep 2025 exists).
        # w = min(0.75, 10 / 30) = 1/3; run_rate_rev = 600, py_rev = 900 -> 1/3*600 + 2/3*900 = 800.
        py_order = Order.objects.create(
            user=self.user,
            status=OrderStatus.PAID,
            total=900.00,
            ordered_date=_aware_dt(2025, 9, 15, 12),
        )
        OrderItem.objects.create(
            order=py_order,
            item=self.item1,
            quantity=1,
            unit_price=900.00,
            unit_cost=450.00,
            subtotal=900.00,
        )
        # Ensure 3 orders in Sep 2025 -> blended orders = 1/3*6 + 2/3*3 = 4.
        for d in (16, 17):
            extra = Order.objects.create(
                user=self.user,
                status=OrderStatus.PAID,
                total=0.00,
                ordered_date=_aware_dt(2025, 9, d, 12),
            )
            OrderItem.objects.create(
                order=extra,
                item=self.item2,
                quantity=0,
                unit_price=0.00,
                unit_cost=0.00,
                subtotal=0.00,
            )

        with patch('apps.analytics.services.kpi_service.timezone.now', return_value=frozen_now):
            kpis_blend = get_dashboard_kpis(range_key='month', month='2026-09', use_cache=False)

        trend_blend = json.loads(kpis_blend['trend_data_json'])
        self.assertEqual(trend_blend['partial_index'], last_idx)
        self.assertEqual(trend_blend['labels'][last_idx], "Sep '26*")
        # revenue: (1/3)*600 + (2/3)*900 = 800.0, remaining = 600.0
        self.assertEqual(trend_blend['projected_total']['revenue'], 800.0)
        self.assertEqual(trend_blend['projected_remaining']['revenue'][last_idx], 600.0)
        # gross_profit: (1/3)*240 + (2/3)*450 = 380.0, remaining = 300.0
        self.assertEqual(trend_blend['projected_total']['gross_profit'], 380.0)
        self.assertEqual(trend_blend['projected_remaining']['gross_profit'][last_idx], 300.0)
        # orders: (1/3)*6 + (2/3)*3 = 4, remaining = 2
        self.assertEqual(trend_blend['projected_total']['orders'], 4)
        self.assertEqual(trend_blend['projected_remaining']['orders'][last_idx], 2)

        # Case 3: Negative gross profit does not project positive remaining GP.
        loss_order = Order.objects.create(
            user=self.user,
            status=OrderStatus.PAID,
            total=100.00,
            ordered_date=_aware_dt(2026, 9, 9, 12),
        )
        OrderItem.objects.create(
            order=loss_order,
            item=self.item1,
            quantity=1,
            unit_price=100.00,
            unit_cost=500.00,
            subtotal=100.00,
        )
        with patch('apps.analytics.services.kpi_service.timezone.now', return_value=frozen_now):
            kpis_loss = get_dashboard_kpis(range_key='month', month='2026-09', use_cache=False)
        trend_loss = json.loads(kpis_loss['trend_data_json'])
        self.assertLess(trend_loss['gross_profit'][last_idx], 0.0)
        self.assertEqual(trend_loss['projected_remaining']['gross_profit'][last_idx], 0.0)
        self.assertEqual(
            trend_loss['projected_total']['gross_profit'],
            trend_loss['gross_profit'][last_idx],
        )

    @override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
    def test_dashboard_cache_hit_and_invalidation(self):
        cache.clear()
        now = timezone.now()
        o1 = Order.objects.create(
            user=self.user, status=OrderStatus.PAID, total=100.00, ordered_date=now,
        )
        OrderItem.objects.create(
            order=o1, item=self.item1, quantity=1,
            unit_price=100.00, unit_cost=50.00, subtotal=100.00,
        )

        # Populate cache on first call.
        first = get_dashboard_kpis(range_key='all')
        self.assertEqual(first['monthly_revenue'], 100.0)

        # Add a second order in DB; cached result stays stale until invalidated.
        o2 = Order.objects.create(
            user=self.user, status=OrderStatus.PAID, total=250.00, ordered_date=now,
        )
        OrderItem.objects.create(
            order=o2, item=self.item2, quantity=1,
            unit_price=250.00, unit_cost=100.00, subtotal=250.00,
        )
        second_cached = get_dashboard_kpis(range_key='all')
        self.assertEqual(second_cached['monthly_revenue'], 100.0)

        # Invalidate cache version and verify fresh computation runs.
        v_next = invalidate_dashboard_cache()
        self.assertEqual(v_next, 1)
        third_fresh = get_dashboard_kpis(range_key='all')
        self.assertEqual(third_fresh['monthly_revenue'], 350.0)
        self.assertEqual(third_fresh['monthly_orders_count'], 2)

        # Category with spaces/punctuation caches cleanly without key errors.
        patio_cat = Category.objects.create(name="Patio_Lawn_and_Garden")
        patio_item = Item.objects.create(
            title="Patio Chair", price=75.00, cost=30.00, stock=5,
            category=patio_cat, brand=self.brand, supplier=self.supplier,
        )
        o3 = Order.objects.create(
            user=self.user, status=OrderStatus.PAID, total=75.00, ordered_date=now,
        )
        OrderItem.objects.create(
            order=o3, item=patio_item, quantity=1,
            unit_price=75.00, unit_cost=30.00, subtotal=75.00,
        )
        invalidate_dashboard_cache()
        cat_res = get_dashboard_kpis(range_key='all', category='Patio, Lawn & Garden')
        self.assertEqual(cat_res['active_category'], 'Patio, Lawn & Garden')
        self.assertEqual(cat_res['monthly_revenue'], 75.0)

    def test_dashboard_json_endpoint(self):
        now = timezone.now()
        order = Order.objects.create(
            user=self.user, status=OrderStatus.PAID, total=1050.00, ordered_date=now,
        )
        OrderItem.objects.create(
            order=order, item=self.item1, quantity=1,
            unit_price=1000.00, unit_cost=600.00, subtotal=1000.00,
        )
        OrderItem.objects.create(
            order=order, item=self.item2, quantity=1,
            unit_price=50.00, unit_cost=20.00, subtotal=50.00,
        )

        self.client.force_login(self.staff)
        html_res = self.client.get('/analytics/dashboard/')
        json_res = self.client.get('/analytics/dashboard/?format=json')
        xhr_res = self.client.get(
            '/analytics/dashboard/',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(html_res.status_code, 200)
        self.assertEqual(json_res.status_code, 200)
        self.assertEqual(xhr_res.status_code, 200)
        self.assertEqual(json_res['Content-Type'], 'application/json')

        data = json_res.json()
        expected_keys = (
            'active_range', 'active_range_label', 'active_month_key',
            'is_partial_month', 'active_category', 'comparison_label',
            'filter_start', 'filter_end', 'available_months',
            'product_categories', 'total_catalog_skus', 'total_matching_products',
            'monthly_revenue', 'monthly_revenue_mom_pct', 'gross_profit',
            'gross_margin_pct', 'monthly_orders_count', 'monthly_orders_mom_pct',
            'active_customers_count', 'avg_units_per_order', 'avg_order_value',
            'avg_order_value_mom_pct', 'historical_avg_aov',
            'abandoned_carts_count', 'abandonment_rate_pct',
            'abandoned_potential_revenue', 'abandonment_rate_delta_pp',
            'signals', 'category_breakdown', 'trend_data', 'products_tabs',
        )
        for key in expected_keys:
            self.assertIn(key, data)

        self.assertIsInstance(data['trend_data'], dict)
        self.assertIsInstance(data['category_breakdown'], list)
        self.assertIsInstance(data['products_tabs'], dict)
        self.assertIsInstance(data['signals'], dict)
        self.assertEqual(data['monthly_revenue'], html_res.context['monthly_revenue'])
        self.assertEqual(data['monthly_orders_count'], html_res.context['monthly_orders_count'])
        self.assertEqual(data['trend_data'], json.loads(html_res.context['trend_data_json']))
        self.assertEqual(data['products_tabs'], json.loads(html_res.context['products_tabs_json']))
        self.assertEqual(data['category_breakdown'], html_res.context['category_breakdown'])
        self.assertEqual(data['signals'], html_res.context['signals'])
        self.assertEqual(xhr_res.json(), data)

    def test_product_performance_partial_last_month(self):
        frozen_now = _aware_dt(2026, 9, 10, 12)
        item_empty = Item.objects.create(
            title="Empty Drawer Item", price=25.00, cost=10.00, stock=5,
            category=self.category, brand=self.brand, supplier=self.supplier,
        )
        with patch('apps.analytics.services.kpi_service.timezone.now', return_value=frozen_now):
            empty_res = get_product_performance_series(item_empty.id)
        self.assertFalse(empty_res['is_partial_last_month'])
        self.assertIsNone(empty_res['partial_index'])

        # Complete past month (Aug 2026, max day 28 >= 25) -> not partial.
        item_complete = Item.objects.create(
            title="Complete Month Item", price=50.00, cost=20.00, stock=10,
            category=self.category, brand=self.brand, supplier=self.supplier,
        )
        o_comp = Order.objects.create(
            user=self.user, status=OrderStatus.PAID, total=50.00,
            ordered_date=_aware_dt(2026, 8, 28, 12),
        )
        OrderItem.objects.create(
            order=o_comp, item=item_complete, quantity=1,
            unit_price=50.00, unit_cost=20.00, subtotal=50.00,
        )
        with patch('apps.analytics.services.kpi_service.timezone.now', return_value=frozen_now):
            comp_res = get_product_performance_series(item_complete.id)
        self.assertFalse(comp_res['is_partial_last_month'])
        self.assertIsNone(comp_res['partial_index'])

        # Early-day past month (Aug 2026, max day 12 < 25) -> partial.
        item_early = Item.objects.create(
            title="Early Cutoff Item", price=50.00, cost=20.00, stock=10,
            category=self.category, brand=self.brand, supplier=self.supplier,
        )
        o_early = Order.objects.create(
            user=self.user, status=OrderStatus.PAID, total=50.00,
            ordered_date=_aware_dt(2026, 8, 12, 12),
        )
        OrderItem.objects.create(
            order=o_early, item=item_early, quantity=1,
            unit_price=50.00, unit_cost=20.00, subtotal=50.00,
        )
        with patch('apps.analytics.services.kpi_service.timezone.now', return_value=frozen_now):
            early_res = get_product_performance_series(item_early.id)
        self.assertTrue(early_res['is_partial_last_month'])
        self.assertEqual(early_res['partial_index'], 0)

        # Current ongoing month (Sep 2026) -> partial at last index.
        o_cur = Order.objects.create(
            user=self.user, status=OrderStatus.PAID, total=100.00,
            ordered_date=_aware_dt(2026, 9, 5, 12),
        )
        OrderItem.objects.create(
            order=o_cur, item=item_complete, quantity=2,
            unit_price=50.00, unit_cost=20.00, subtotal=100.00,
        )
        with patch('apps.analytics.services.kpi_service.timezone.now', return_value=frozen_now):
            cur_res = get_product_performance_series(item_complete.id)
        self.assertTrue(cur_res['is_partial_last_month'])
        self.assertEqual(cur_res['partial_index'], 1)

    def test_other_category_special_filter(self):
        now_local = timezone.localtime(timezone.now())
        prev_y, prev_m = _shift_months(now_local.year, now_local.month, -1)

        order = Order.objects.create(
            user=self.user, status=OrderStatus.PAID, total=0.00,
            ordered_date=_aware_dt(prev_y, prev_m, 10),
        )
        # Seed 10 distinct categories: top 8 = 1000..300; tail = 200 + 100 = 300.
        for idx in range(10):
            cat = Category.objects.create(name=f"SpecialCat_{idx}")
            item = Item.objects.create(
                title=f"Special Product {idx}", price=100.00, cost=50.00, stock=10,
                category=cat, brand=self.brand, supplier=self.supplier,
            )
            rev = (10 - idx) * 100.00
            OrderItem.objects.create(
                order=order, item=item, quantity=1,
                unit_price=rev, unit_cost=rev * 0.5, subtotal=rev,
            )

        kpis = get_dashboard_kpis(category='__other__', use_cache=False)
        self.assertEqual(kpis['active_category'], 'Other')
        self.assertEqual(kpis['monthly_revenue'], 300.0)
        self.assertEqual(kpis['gross_profit'], 150.0)

        # Donut keeps all 9 entries (8 top + Other) and marks only Other active.
        breakdown = kpis['category_breakdown']
        self.assertEqual(len(breakdown), 9)
        other_entry = breakdown[8]
        self.assertEqual(other_entry['label'], 'Other')
        self.assertEqual(other_entry['revenue'], 300.0)
        self.assertTrue(other_entry['is_active'])
        self.assertTrue(all(not c['is_active'] for c in breakdown[:8]))

        # HTTP view also supports category=__other__ query param.
        self.client.force_login(self.staff)
        res = self.client.get('/analytics/dashboard/?category=__other__&format=json')
        self.assertEqual(res.status_code, 200)
        payload = res.json()
        self.assertEqual(payload['active_category'], 'Other')
        self.assertEqual(payload['monthly_revenue'], 300.0)
        self.assertEqual(len(payload['category_breakdown']), 9)

    def test_unit_cost_margin_and_placeholder_title_sanitization(self):
        now_local = timezone.localtime(timezone.now())
        prev_y, prev_m = _shift_months(now_local.year, now_local.month, -1)

        # Unsold valid item: should expose catalog unit_cost & unit_margin_pct
        unsold = Item.objects.create(
            title="Slow Widget", price=Decimal("200.00"), cost=Decimal("90.00"), stock=5,
            category=self.category, brand=self.brand, supplier=self.supplier,
        )
        # Placeholder / blank title items: must never appear in products or slow movers
        blank_item = Item.objects.create(
            title="", price=Decimal("50.00"), cost=Decimal("20.00"), stock=5,
            category=self.category, brand=self.brand, supplier=self.supplier,
        )
        untitled_item = Item.objects.create(
            title="  Untitled Product  ", price=Decimal("50.00"), cost=Decimal("20.00"), stock=5,
            category=self.category, brand=self.brand, supplier=self.supplier,
        )
        no_title_item = Item.objects.create(
            title="No Title", price=Decimal("50.00"), cost=Decimal("20.00"), stock=5,
            category=self.category, brand=self.brand, supplier=self.supplier,
        )

        # Sold item: catalog price=1000, cost=600 -> unit_cost=600.0, unit_margin_pct=40.0
        order = Order.objects.create(
            user=self.user, status=OrderStatus.PAID, total=Decimal("1050.00"),
            ordered_date=_aware_dt(prev_y, prev_m, 10),
        )
        OrderItem.objects.create(
            order=order, item=self.item1, quantity=2,
            unit_price=Decimal("1000.00"), unit_cost=Decimal("550.00"), subtotal=Decimal("2000.00"),
        )
        # Attach a sale to a placeholder title item too so all_sold_qs filtering is exercised.
        OrderItem.objects.create(
            order=order, item=blank_item, quantity=1,
            unit_price=Decimal("50.00"), unit_cost=Decimal("20.00"), subtotal=Decimal("50.00"),
        )

        kpis = get_dashboard_kpis(use_cache=False)
        tabs = json.loads(kpis['products_tabs_json'])

        sold_ids = {p['item_id'] for p in tabs['top_revenue']}
        slow_ids = {p['item_id'] for p in tabs['slow_movers']}
        excluded_ids = {blank_item.id, untitled_item.id, no_title_item.id}

        self.assertTrue(sold_ids.isdisjoint(excluded_ids))
        self.assertTrue(slow_ids.isdisjoint(excluded_ids))

        sold_laptop = next(p for p in tabs['top_revenue'] if p['item_id'] == self.item1.id)
        self.assertEqual(sold_laptop['unit_cost'], 600.0)
        self.assertEqual(sold_laptop['unit_margin_pct'], 40.0)
        # Historical cost and gross_margin_pct stay intact
        self.assertEqual(sold_laptop['cost'], 1100.0)
        self.assertEqual(sold_laptop['gross_margin_pct'], 45.0)

        unsold_row = next(p for p in tabs['slow_movers'] if p['item_id'] == unsold.id)
        self.assertEqual(unsold_row['unit_cost'], 90.0)
        self.assertEqual(unsold_row['unit_margin_pct'], 55.0)
        self.assertEqual(unsold_row['cost'], 0.0)
        self.assertIsNone(unsold_row['gross_margin_pct'])

    def test_simulator_view_returns_all_populated_categories(self):
        # Seed 8 populated categories in the catalog DB (>6).
        for idx in range(8):
            cat = Category.objects.create(name=f"SimCat_{idx}")
            Item.objects.create(
                title=f"Sim Item {idx}", price=Decimal("25.00"), cost=Decimal("10.00"),
                stock=10, category=cat, brand=self.brand, supplier=self.supplier,
            )

        self.client.force_login(self.staff)
        res = self.client.get('/analytics/simulator/')
        self.assertEqual(res.status_code, 200)
        # Existing cls.category ("Tech") has 2 items + 8 SimCat_* = 9 populated categories
        self.assertGreater(len(res.context['spotlight_categories']), 6)
        self.assertEqual(len(res.context['spotlight_categories']), res.context['total_populated_categories'])
        self.assertEqual(res.context['other_categories_count'], 0)

    def test_product_performance_compact_labels_projection_and_slicing(self):
        # Freeze at day 10 of 30-day Sep 2026 so w = min(0.75, 10/30) = 1/3.
        frozen_now = _aware_dt(2026, 9, 10, 12)
        item = Item.objects.create(
            title="Sliced Series Widget", price=100.00, cost=50.00, stock=50,
            category=self.category, brand=self.brand, supplier=self.supplier,
        )

        # Seed 14 consecutive months: Aug 2025 .. Sep 2026.
        # Sep 2025 (prior year for Sep 2026) has revenue=900, units=6.
        # Sep 2026 (incomplete current month) has revenue=200, units=2.
        # Other months have revenue=100, units=1.
        total_expected_rev = 0.0
        total_expected_units = 0
        for offset in range(-13, 1):
            y, m = _shift_months(2026, 9, offset)
            if (y, m) == (2025, 9):
                rev, qty, day = 900.0, 6, 15
            elif (y, m) == (2026, 9):
                rev, qty, day = 200.0, 2, 8
            else:
                rev, qty, day = 100.0, 1, 15
            total_expected_rev += rev
            total_expected_units += qty
            o = Order.objects.create(
                user=self.user, status=OrderStatus.PAID, total=rev,
                ordered_date=_aware_dt(y, m, day, 12),
            )
            OrderItem.objects.create(
                order=o, item=item, quantity=qty,
                unit_price=rev / qty, unit_cost=(rev / qty) * 0.5, subtotal=rev,
            )

        with patch('apps.analytics.services.kpi_service.timezone.now', return_value=frozen_now):
            res_all = get_product_performance_series(item.id, range_key='all')
            res_1y = get_product_performance_series(item.id, range_key='1y')
            res_6m = get_product_performance_series(item.id, range_key='6m')
            res_custom = get_product_performance_series(
                item.id, range_key='custom', start_date='2026-01-01', end_date='2026-04-30'
            )

        # Full history (14 months): compact %b '%y labels and '*' on incomplete Sep '26*.
        self.assertEqual(len(res_all['months']), 14)
        self.assertEqual(res_all['months'][0], "Aug '25")
        self.assertEqual(res_all['months'][-1], "Sep '26*")
        self.assertTrue(res_all['is_partial_last_month'])
        self.assertEqual(res_all['partial_index'], 13)
        self.assertEqual(res_all['partial_days_elapsed'], 10)
        self.assertEqual(res_all['partial_days_in_month'], 30)

        # Blended run-rate projection (w = 1/3):
        # Revenue: rr = 200*3 = 600, py = 900 -> 1/3*600 + 2/3*900 = 800.0, rem = 600.0
        # Units:   rr = 2*3 = 6, py = 6     -> 1/3*6 + 2/3*6 = 6, rem = 4
        self.assertEqual(res_all['projected_total'], {'revenue': 800.0, 'units': 6})
        self.assertEqual(res_all['projected_remaining']['revenue'][-1], 600.0)
        self.assertEqual(res_all['projected_remaining']['units'][-1], 4)
        self.assertEqual(sum(res_all['projected_remaining']['revenue'][:-1]), 0.0)
        self.assertEqual(sum(res_all['projected_remaining']['units'][:-1]), 0)

        # 1y slice -> 12 months, still preserves full-history totals & blended projection.
        self.assertEqual(len(res_1y['months']), 12)
        self.assertEqual(res_1y['months'][0], "Oct '25")
        self.assertEqual(res_1y['months'][-1], "Sep '26*")
        self.assertEqual(res_1y['partial_index'], 11)
        self.assertEqual(res_1y['projected_total'], {'revenue': 800.0, 'units': 6})
        self.assertEqual(res_1y['projected_remaining']['revenue'][-1], 600.0)
        self.assertEqual(res_1y['projected_remaining']['units'][-1], 4)
        self.assertEqual(res_1y['total_revenue'], total_expected_rev)
        self.assertEqual(res_1y['total_units'], total_expected_units)
        self.assertEqual(res_1y['total_orders'], 14)

        # 6m slice -> 6 months, still preserves full-history totals & blended projection.
        self.assertEqual(len(res_6m['months']), 6)
        self.assertEqual(res_6m['months'][0], "Apr '26")
        self.assertEqual(res_6m['months'][-1], "Sep '26*")
        self.assertEqual(res_6m['partial_index'], 5)
        self.assertEqual(res_6m['projected_total'], {'revenue': 800.0, 'units': 6})
        self.assertEqual(res_6m['projected_remaining']['revenue'][-1], 600.0)
        self.assertEqual(res_6m['projected_remaining']['units'][-1], 4)
        self.assertEqual(res_6m['total_revenue'], total_expected_rev)
        self.assertEqual(res_6m['total_units'], total_expected_units)
        self.assertEqual(res_6m['total_orders'], 14)

        # Custom slice excluding the partial month clears partial metadata.
        self.assertEqual(len(res_custom['months']), 4)
        self.assertEqual(res_custom['months'], ["Jan '26", "Feb '26", "Mar '26", "Apr '26"])
        self.assertFalse(res_custom['is_partial_last_month'])
        self.assertIsNone(res_custom['partial_index'])
        self.assertIsNone(res_custom['projected_total'])
        self.assertIsNone(res_custom['partial_days_elapsed'])
        self.assertIsNone(res_custom['partial_days_in_month'])
        self.assertEqual(res_custom['total_revenue'], total_expected_rev)

        # Endpoint forwards query params cleanly.
        self.client.force_login(self.staff)
        with patch('apps.analytics.services.kpi_service.timezone.now', return_value=frozen_now):
            api_res = self.client.get(f'/analytics/api/product-performance/{item.id}/?range=6m')
        self.assertEqual(api_res.status_code, 200)
        api_data = api_res.json()
        self.assertEqual(len(api_data['months']), 6)
        self.assertEqual(api_data['projected_total'], {'revenue': 800.0, 'units': 6})


class TestForecastPartialMonthAndDiagnostics(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="forecast_user", password="password123")

    def test_forecast_returns_diagnostics_structure(self):
        """get_forecast_data returns all expected diagnostic and partial-month keys."""
        data = get_forecast_data()
        self.assertIn('cumulative_3m_projected', data)
        self.assertIn('confidence_margin', data)
        self.assertIn('peak_seasonality_month', data)
        self.assertIn('current_month_is_partial', data)
        self.assertIn('current_month_prorated_revenue', data)
        self.assertIsInstance(data['current_month_is_partial'], bool)

    def test_forecast_service_prorates_ongoing_month_and_excludes_from_slope(self):
        """
        With timezone.now() frozen mid-month (day 15 of 30-day April 2026):
        - Ongoing month revenue of $150.00 is prorated to exact $300.00.
        - Because 3 complete months exist before it (100, 200, 300), the partial
          month is excluded from OLS regression, projecting [500.0, 600.0, 700.0].
        """
        frozen_now = _aware_dt(2026, 4, 15, 12)
        for year, month, day, amount in (
            (2026, 1, 15, Decimal("100.00")),
            (2026, 2, 15, Decimal("200.00")),
            (2026, 3, 15, Decimal("300.00")),
            (2026, 4, 10, Decimal("150.00")),
        ):
            Order.objects.create(
                user=self.user,
                status=OrderStatus.PAID,
                total=amount,
                ordered_date=_aware_dt(year, month, day, 12),
            )

        with patch('apps.analytics.services.forecast_service.timezone.now', return_value=frozen_now):
            data = get_forecast_data()

        self.assertTrue(data['current_month_is_partial'])
        self.assertEqual(data['current_month_days_elapsed'], 15)
        self.assertEqual(data['current_month_total_days'], 30)
        self.assertEqual(data['current_month_prorated_revenue'], 300.0)
        self.assertEqual(data['months_labels'], ['Jan 2026', 'Feb 2026', 'Mar 2026', 'Apr 2026 (MTD)'])
        self.assertEqual(data['historical_revenue'], [100.0, 200.0, 300.0, 150.0])
        # Exact OLS fit on [100, 200, 300] (slope=100, intercept=100, base_step_offset=3)
        self.assertEqual(data['forecast_revenue'], [500.0, 600.0, 700.0])
        self.assertEqual(data['next_month_projected'], 500.0)
        self.assertEqual(data['cumulative_3m_projected'], 1800.0)
        self.assertEqual(data['confidence_margin'], 0.0)
        self.assertEqual(data['peak_seasonality_month'], 'Mar 2026')


class TestScenarioLabBackend(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user1 = User.objects.create_user(username="scenario_buyer_1", password="password123")
        cls.user2 = User.objects.create_user(username="scenario_buyer_2", password="password123")
        cls.staff = User.objects.create_user(username="scenario_staff", password="password123", is_staff=True)

        cls.cat_tech = Category.objects.create(name="Electronics")
        cls.cat_home = Category.objects.create(name="Home_and_Garden")
        cls.brand = Brand.objects.create(name="ScenarioBrand")
        cls.supplier = Supplier.objects.create(name="ScenarioSupplier", country="United States")

        cls.item_laptop = Item.objects.create(
            title="Laptop Ultra", price=Decimal("600.00"), cost=Decimal("300.00"), stock=20,
            category=cls.cat_tech, brand=cls.brand, supplier=cls.supplier,
        )
        cls.item_monitor = Item.objects.create(
            title="Studio Monitor", price=Decimal("200.00"), cost=Decimal("100.00"), stock=20,
            category=cls.cat_tech, brand=cls.brand, supplier=cls.supplier,
        )
        cls.item_lamp = Item.objects.create(
            title="Desk Lamp", price=Decimal("200.00"), cost=Decimal("80.00"), stock=20,
            category=cls.cat_home, brand=cls.brand, supplier=cls.supplier,
        )

    def test_scenario_lab_view_and_baseline_api(self):
        # Anonymous and non-staff rejected.
        for url in ('/analytics/scenario-lab/', '/analytics/api/scenario-baseline/'):
            res_anon = self.client.get(url)
            self.assertEqual(res_anon.status_code, 302)
            self.assertIn('/login/', res_anon['Location'])

        self.client.force_login(self.user1)
        for url in ('/analytics/scenario-lab/', '/analytics/api/scenario-baseline/'):
            res_user = self.client.get(url)
            self.assertEqual(res_user.status_code, 302)
            self.assertIn('/login/', res_user['Location'])

        # Staff access succeeds and returns all 20 frozen contract keys.
        self.client.force_login(self.staff)
        res_html = self.client.get('/analytics/scenario-lab/')
        self.assertEqual(res_html.status_code, 200)
        self.assertContains(res_html, 'Scenario Lab')

        res_api = self.client.get('/analytics/api/scenario-baseline/?scope=all&period=12m')
        self.assertEqual(res_api.status_code, 200)
        self.assertEqual(res_api['Content-Type'], 'application/json')
        data = res_api.json()
        expected_keys = (
            'revenue',
            'cogs',
            'gross_profit',
            'gross_margin_pct',
            'contribution_profit',
            'contribution_margin_pct',
            'orders_count',
            'aov',
            'shipping_total',
            'domestic_shipping_total',
            'international_shipping_total',
            'domestic_shipping',
            'international_shipping',
            'has_shipping_data',
            'has_domestic_shipping',
            'has_international_shipping',
            'abandoned_carts_count',
            'abandoned_revenue',
            'first_time_buyers_count',
            'star_products_count',
            'active_scope',
            'active_scope_label',
            'active_period',
            'active_period_label',
            'scope_options',
            'period_options',
        )
        self.assertEqual(len(expected_keys), 26)
        for key in expected_keys:
            self.assertIn(key, data)
        self.assertEqual(set(data.keys()), set(expected_keys))
        self.assertEqual(data['active_scope'], 'all')
        self.assertEqual(data['active_period'], '12m')
        self.assertEqual(
            [opt['value'] for opt in data['period_options']],
            ['latest', '6m', '12m', 'all'],
        )

    def test_scenario_baseline_scopes_stars_and_prorated_shipping(self):
        frozen_now = _aware_dt(2026, 5, 15, 12)
        Profile.objects.update_or_create(user=self.user1, defaults={'country': 'United States'})
        Profile.objects.update_or_create(user=self.user2, defaults={'country': 'Germany'})
        # Complete month April 2026: one multi-category domestic order (total item rev = 1000.00).
        # Electronics: Laptop (600) + Monitor (200) = 800 (80% -> shipping 400.00)
        # Home & Garden: Lamp (200) = 200 (20% -> shipping 100.00)
        o_dom = Order.objects.create(
            user=self.user1,
            status=OrderStatus.PAID,
            shipping_cost=Decimal("500.00"),
            total=Decimal("1500.00"),
            ordered_date=_aware_dt(2026, 4, 26, 12),
        )
        OrderItem.objects.create(
            order=o_dom, item=self.item_laptop, quantity=1,
            unit_price=Decimal("600.00"), unit_cost=Decimal("300.00"), subtotal=Decimal("600.00"),
        )
        OrderItem.objects.create(
            order=o_dom, item=self.item_monitor, quantity=1,
            unit_price=Decimal("200.00"), unit_cost=Decimal("100.00"), subtotal=Decimal("200.00"),
        )
        OrderItem.objects.create(
            order=o_dom, item=self.item_lamp, quantity=1,
            unit_price=Decimal("200.00"), unit_cost=Decimal("80.00"), subtotal=Decimal("200.00"),
        )

        # Pending cart containing only Home & Garden lamp.
        o_pend = Order.objects.create(
            user=self.user2,
            status=OrderStatus.PENDING,
            total=Decimal("200.00"),
            ordered_date=_aware_dt(2026, 4, 27, 12),
        )
        OrderItem.objects.create(
            order=o_pend, item=self.item_lamp, quantity=1,
            unit_price=Decimal("200.00"), unit_cost=Decimal("80.00"), subtotal=Decimal("200.00"),
        )

        with patch('apps.analytics.services.scenario_service.timezone.now', return_value=frozen_now):
            res_all = get_scenario_baseline(scope='all', period='12m', use_cache=False)
            res_tech = get_scenario_baseline(scope='electronics', period='12m', use_cache=False)
            res_home = get_scenario_baseline(scope='Home & Garden', period='12m', use_cache=False)
            res_stars = get_scenario_baseline(scope='stars', period='12m', use_cache=False)

        # All store gets full shipping_cost = 500.00.
        self.assertEqual(res_all['revenue'], 1000.0)
        self.assertEqual(res_all['cogs'], 480.0)
        self.assertEqual(res_all['gross_profit'], 520.0)
        self.assertEqual(res_all['contribution_profit'], 20.0)
        self.assertEqual(res_all['contribution_margin_pct'], 2.0)
        self.assertEqual(res_all['shipping_total'], 500.0)
        self.assertEqual(res_all['domestic_shipping_total'], 500.0)
        self.assertEqual(res_all['international_shipping_total'], 0.0)
        self.assertTrue(res_all['has_shipping_data'])
        self.assertEqual(res_all['abandoned_carts_count'], 1)
        self.assertEqual(res_all['abandoned_revenue'], 200.0)
        self.assertEqual(res_all['star_products_count'], 1)

        # Electronics gets 80% of shipping = 400.00 and 0 abandoned carts.
        self.assertEqual(res_tech['active_scope'], 'Electronics')
        self.assertEqual(res_tech['revenue'], 800.0)
        self.assertEqual(res_tech['cogs'], 400.0)
        self.assertEqual(res_tech['shipping_total'], 400.0)
        self.assertEqual(res_tech['domestic_shipping_total'], 400.0)
        self.assertEqual(res_tech['contribution_profit'], 0.0)
        self.assertEqual(res_tech['contribution_margin_pct'], 0.0)
        self.assertEqual(res_tech['abandoned_carts_count'], 0)
        self.assertEqual(res_tech['abandoned_revenue'], 0.0)

        # Home & Garden gets 20% of shipping = 100.00 and 1 abandoned cart.
        self.assertEqual(res_home['active_scope'], 'Home & Garden')
        self.assertEqual(res_home['revenue'], 200.0)
        self.assertEqual(res_home['cogs'], 80.0)
        self.assertEqual(res_home['shipping_total'], 100.0)
        self.assertEqual(res_home['contribution_profit'], 20.0)
        self.assertEqual(res_home['contribution_margin_pct'], 10.0)
        self.assertEqual(res_home['abandoned_carts_count'], 1)
        self.assertEqual(res_home['abandoned_revenue'], 200.0)

        # Star Products selects Laptop Ultra (600 >= 20% of 1000 = 200) -> 60% of shipping = 300.00.
        self.assertEqual(res_stars['active_scope'], 'stars')
        self.assertEqual(res_stars['star_products_count'], 1)
        self.assertEqual(res_stars['revenue'], 600.0)
        self.assertEqual(res_stars['cogs'], 300.0)
        self.assertEqual(res_stars['gross_profit'], 300.0)
        self.assertEqual(res_stars['contribution_profit'], 0.0)
        self.assertEqual(res_stars['contribution_margin_pct'], 0.0)
        self.assertEqual(res_stars['shipping_total'], 300.0)

    def test_scenario_baseline_high_margin_scope(self):
        frozen_now = _aware_dt(2026, 5, 15, 12)
        Profile.objects.update_or_create(user=self.user1, defaults={'country': 'United States'})
        Profile.objects.update_or_create(user=self.user2, defaults={'country': 'Germany'})

        # Boundary SKU: price=100, cost=55 -> margin is exactly 45.0% (must be EXCLUDED).
        item_boundary = Item.objects.create(
            title="Boundary 45pct Item", price=Decimal("100.00"), cost=Decimal("55.00"), stock=10,
            category=self.cat_tech, brand=self.brand, supplier=self.supplier,
        )
        # item_lamp has price=200, cost=80 -> 60% margin (>45%, INCLUDED).
        # item_laptop has price=600, cost=300 -> 50% margin (>45%, INCLUDED).
        # item_monitor has price=200, cost=100 -> 50% margin (>45%, INCLUDED).
        # Add a low-margin SKU (20% margin, EXCLUDED).
        item_low = Item.objects.create(
            title="Low Margin Bulk", price=Decimal("200.00"), cost=Decimal("160.00"), stock=10,
            category=self.cat_home, brand=self.brand, supplier=self.supplier,
        )

        # Single domestic order with 1000 total subtotal:
        # item_lamp (200, >45%) + item_boundary (100, =45%) + item_low (200, <45%) = 500
        # High-margin revenue share = 200 / 500 = 40% -> prorated carrier cost = 40% * 100 = 40.00
        o_dom = Order.objects.create(
            user=self.user1,
            status=OrderStatus.PAID,
            shipping_cost=Decimal("100.00"),
            total=Decimal("500.00"),
            ordered_date=_aware_dt(2026, 4, 26, 12),
        )
        OrderItem.objects.create(
            order=o_dom, item=self.item_lamp, quantity=1,
            unit_price=Decimal("200.00"), unit_cost=Decimal("80.00"), subtotal=Decimal("200.00"),
        )
        OrderItem.objects.create(
            order=o_dom, item=item_boundary, quantity=1,
            unit_price=Decimal("100.00"), unit_cost=Decimal("55.00"), subtotal=Decimal("100.00"),
        )
        OrderItem.objects.create(
            order=o_dom, item=item_low, quantity=1,
            unit_price=Decimal("200.00"), unit_cost=Decimal("160.00"), subtotal=Decimal("200.00"),
        )

        # Pending cart with high-margin item_lamp (included) and another with item_low (excluded)
        o_pend_hm = Order.objects.create(
            user=self.user2, status=OrderStatus.PENDING, total=Decimal("200.00"),
            ordered_date=_aware_dt(2026, 4, 27, 12),
        )
        OrderItem.objects.create(
            order=o_pend_hm, item=self.item_lamp, quantity=1,
            unit_price=Decimal("200.00"), unit_cost=Decimal("80.00"), subtotal=Decimal("200.00"),
        )
        o_pend_low = Order.objects.create(
            user=self.user2, status=OrderStatus.PENDING, total=Decimal("200.00"),
            ordered_date=_aware_dt(2026, 4, 27, 12),
        )
        OrderItem.objects.create(
            order=o_pend_low, item=item_low, quantity=1,
            unit_price=Decimal("200.00"), unit_cost=Decimal("160.00"), subtotal=Decimal("200.00"),
        )

        with patch('apps.analytics.services.scenario_service.timezone.now', return_value=frozen_now):
            res_hm = get_scenario_baseline(scope='high_margin', period='12m', use_cache=False)

        scope_values = [opt['value'] for opt in res_hm['scope_options']]
        self.assertEqual(scope_values[:3], ['all', 'stars', 'high_margin'])
        self.assertEqual(res_hm['scope_options'][2]['label'], 'High-Margin SKUs (>45%)')
        self.assertEqual(res_hm['active_scope'], 'high_margin')
        self.assertEqual(res_hm['active_scope_label'], 'High-Margin SKUs (>45%)')
        self.assertEqual(res_hm['revenue'], 200.0)
        self.assertEqual(res_hm['cogs'], 80.0)
        self.assertEqual(res_hm['domestic_shipping_total'], 40.0)
        self.assertEqual(res_hm['international_shipping_total'], 0.0)
        self.assertEqual(res_hm['shipping_total'], 40.0)
        self.assertEqual(res_hm['contribution_profit'], 80.0)
        self.assertEqual(res_hm['abandoned_carts_count'], 1)
        self.assertEqual(res_hm['abandoned_revenue'], 200.0)
        self.assertEqual(res_hm['first_time_buyers_count'], 1)
        self.assertEqual(res_hm['aov'], 200.0)

    def test_scenario_baseline_excludes_partial_latest_month_and_counts_first_time_buyers(self):
        frozen_now = _aware_dt(2026, 6, 10, 12)
        # Repeat buyer (user1): 1 domestic order in May 2026 (complete) + 1 intl order in June 2026 (partial).
        # Uses current USD shipping constants (no Profile country override on user1 so threshold fallback applies).
        for y, m, d, amount, ship in (
            (2026, 5, 26, Decimal("300.00"), Decimal("9.99")),
            (2026, 6, 3, Decimal("900.00"), Decimal("29.99")),
        ):
            o = Order.objects.create(
                user=self.user1,
                status=OrderStatus.PAID,
                shipping_cost=ship,
                total=amount + ship,
                ordered_date=_aware_dt(y, m, d, 12),
            )
            OrderItem.objects.create(
                order=o, item=self.item_laptop, quantity=1,
                unit_price=amount, unit_cost=Decimal("100.00"), subtotal=amount,
            )

        # First-time buyer (user2): 1 lifetime paid order in May 2026.
        o_first = Order.objects.create(
            user=self.user2,
            status=OrderStatus.PAID,
            shipping_cost=Decimal("29.99"),
            total=Decimal("229.99"),
            ordered_date=_aware_dt(2026, 5, 27, 12),
        )
        OrderItem.objects.create(
            order=o_first, item=self.item_lamp, quantity=1,
            unit_price=Decimal("200.00"), unit_cost=Decimal("80.00"), subtotal=Decimal("200.00"),
        )

        with patch('apps.analytics.services.scenario_service.timezone.now', return_value=frozen_now):
            res_latest = get_scenario_baseline(scope='all', period='latest', use_cache=False)
            res_all = get_scenario_baseline(scope='all', period='all', use_cache=False)

        # 'latest' excludes partial June 2026 and picks complete May 2026.
        self.assertEqual(res_latest['active_period_label'], 'May 2026 (Latest Complete)')
        self.assertEqual(res_latest['revenue'], 500.0)
        self.assertEqual(res_latest['orders_count'], 2)
        self.assertEqual(res_latest['domestic_shipping_total'], 9.99)
        self.assertEqual(res_latest['international_shipping_total'], 29.99)
        self.assertEqual(res_latest['shipping_total'], 39.98)
        self.assertEqual(res_latest['contribution_profit'], 280.02)
        self.assertEqual(res_latest['contribution_margin_pct'], 56.0)
        # user1 has 2 lifetime paid orders (excluded), user2 has 1 (included).
        self.assertEqual(res_latest['first_time_buyers_count'], 1)

        # 'all' includes both May and June orders; user1 still excluded as repeat buyer.
        self.assertEqual(res_all['active_period_label'], 'All Time')
        self.assertEqual(res_all['revenue'], 1400.0)
        self.assertEqual(res_all['orders_count'], 3)
        self.assertEqual(res_all['international_shipping_total'], 59.98)
        self.assertEqual(res_all['first_time_buyers_count'], 1)

    @override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
    def test_scenario_baseline_cache_hit_and_invalidation(self):
        cache.clear()
        now = timezone.now()
        o1 = Order.objects.create(
            user=self.user1, status=OrderStatus.PAID, total=200.00, ordered_date=now,
        )
        OrderItem.objects.create(
            order=o1, item=self.item_monitor, quantity=1,
            unit_price=Decimal("200.00"), unit_cost=Decimal("100.00"), subtotal=Decimal("200.00"),
        )

        first = get_scenario_baseline(scope='all', period='all')
        self.assertEqual(first['revenue'], 200.0)

        # Insert a second order; cached payload remains stale until version bump.
        o2 = Order.objects.create(
            user=self.user2, status=OrderStatus.PAID, total=600.00, ordered_date=now,
        )
        OrderItem.objects.create(
            order=o2, item=self.item_laptop, quantity=1,
            unit_price=Decimal("600.00"), unit_cost=Decimal("300.00"), subtotal=Decimal("600.00"),
        )
        second_cached = get_scenario_baseline(scope='all', period='all')
        self.assertEqual(second_cached['revenue'], 200.0)

        invalidate_dashboard_cache()
        third_fresh = get_scenario_baseline(scope='all', period='all')
        self.assertEqual(third_fresh['revenue'], 800.0)
        self.assertEqual(third_fresh['orders_count'], 2)

    def test_scenario_baseline_exposes_split_shipping_keys(self):
        frozen_now = _aware_dt(2026, 5, 15, 12)
        Profile.objects.update_or_create(user=self.user1, defaults={'country': 'United States'})
        Profile.objects.update_or_create(user=self.user2, defaults={'country': 'Germany'})
        o_dom = Order.objects.create(
            user=self.user1,
            status=OrderStatus.PAID,
            shipping_cost=Decimal("500.00"),
            total=Decimal("1100.00"),
            ordered_date=_aware_dt(2026, 4, 26, 12),
        )
        OrderItem.objects.create(
            order=o_dom, item=self.item_laptop, quantity=1,
            unit_price=Decimal("600.00"), unit_cost=Decimal("300.00"), subtotal=Decimal("600.00"),
        )

        with patch('apps.analytics.services.scenario_service.timezone.now', return_value=frozen_now):
            res_dom_only = get_scenario_baseline(scope='all', period='12m', use_cache=False)

        self.assertEqual(res_dom_only['domestic_shipping'], 500.0)
        self.assertEqual(res_dom_only['domestic_shipping_total'], 500.0)
        self.assertEqual(res_dom_only['international_shipping'], 0.0)
        self.assertEqual(res_dom_only['international_shipping_total'], 0.0)
        self.assertTrue(res_dom_only['has_domestic_shipping'])
        self.assertFalse(res_dom_only['has_international_shipping'])

        o_intl = Order.objects.create(
            user=self.user2,
            status=OrderStatus.PAID,
            shipping_cost=Decimal("2500.00"),
            total=Decimal("2700.00"),
            ordered_date=_aware_dt(2026, 4, 27, 12),
        )
        OrderItem.objects.create(
            order=o_intl, item=self.item_lamp, quantity=1,
            unit_price=Decimal("200.00"), unit_cost=Decimal("80.00"), subtotal=Decimal("200.00"),
        )

        with patch('apps.analytics.services.scenario_service.timezone.now', return_value=frozen_now):
            res_both = get_scenario_baseline(scope='all', period='12m', use_cache=False)

        self.assertEqual(res_both['domestic_shipping'], res_both['domestic_shipping_total'])
        self.assertEqual(res_both['international_shipping'], res_both['international_shipping_total'])
        self.assertEqual(res_both['domestic_shipping'], 500.0)
        self.assertEqual(res_both['international_shipping'], 2500.0)
        self.assertTrue(res_both['has_domestic_shipping'])
        self.assertTrue(res_both['has_international_shipping'])

    def test_scenario_export_excel_endpoint(self):
        url = '/analytics/api/scenario-export/excel/'

        # Anonymous POST rejected.
        res_anon = self.client.post(url, data='{}', content_type='application/json')
        self.assertEqual(res_anon.status_code, 302)
        self.assertIn('/login/', res_anon['Location'])

        # Non-staff POST rejected.
        self.client.force_login(self.user1)
        res_user = self.client.post(url, data='{}', content_type='application/json')
        self.assertEqual(res_user.status_code, 302)
        self.assertIn('/login/', res_user['Location'])

        # Staff invalid JSON / non-object payload rejected with 400.
        self.client.force_login(self.staff)
        res_bad = self.client.post(url, data='{invalid-json', content_type='application/json')
        self.assertEqual(res_bad.status_code, 400)
        res_list = self.client.post(url, data='[1, 2, 3]', content_type='application/json')
        self.assertEqual(res_list.status_code, 400)

        # Staff POST with NO saved scenarios -> single sheet 'Scenario Summary'.
        base_payload = {
            'scenario_name': '=SUM(A1:A2) Promo Plan',
            'scope_label': 'Electronics',
            'period_label': 'Last 12 Months',
            'assumptions': {
                'price': 5.0,
                'volume': -2.0,
                'cogs': -3.0,
                'domestic_shipping': 10.0,
                'international_shipping': 0.0,
                'recovery': 15.0,
                'repeat': 8.0,
            },
            'baseline': {
                'revenue': 10000.0,
                'cogs': 5000.0,
                'domestic_shipping': 400.0,
                'international_shipping': 600.0,
                'gross_profit': 5000.0,
                'gross_margin_pct': 50.0,
            },
            'simulated': {
                'revenue': 10500.0,
                'cogs': 4850.0,
                'domestic_shipping': 440.0,
                'international_shipping': 600.0,
                'gross_profit': 5650.0,
                'gross_margin_pct': 53.8,
            },
            'guardrails': [
                '<b>Margin healthy:</b> +3.8 pp above baseline.',
                '=CMD|danger guardrail check',
            ],
            'saved_scenarios': [],
        }
        res_single = self.client.post(
            url,
            data=json.dumps(base_payload),
            content_type='application/json',
        )
        self.assertEqual(res_single.status_code, 200)
        self.assertEqual(
            res_single['Content-Type'],
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        self.assertIn('scenario_lab_report_', res_single['Content-Disposition'])
        self.assertIn('.xlsx', res_single['Content-Disposition'])

        wb_single = load_workbook(io.BytesIO(res_single.content))
        self.assertEqual(wb_single.sheetnames, ['Scenario Summary'])
        ws_single = wb_single['Scenario Summary']
        flat_vals = [
            cell.value for row in ws_single.iter_rows() for cell in row if cell.value is not None
        ]
        self.assertIn('Scenario Lab — What-If P&L Summary', flat_vals)
        self.assertIn("'=SUM(A1:A2) Promo Plan", flat_vals)
        self.assertIn('Electronics', flat_vals)
        self.assertIn('Last 12 Months', flat_vals)
        self.assertIn('Net Revenue', flat_vals)
        self.assertIn('COGS', flat_vals)
        self.assertIn('Domestic Carrier Cost', flat_vals)
        self.assertIn('International Carrier Cost', flat_vals)
        self.assertIn('Contribution Profit', flat_vals)
        self.assertIn('Contribution Margin (%)', flat_vals)
        self.assertIn(10000.0, flat_vals)
        self.assertIn(10500.0, flat_vals)
        # Strict Option A fallback: 10000 - 5000 - 400 - 600 = 4000; 10500 - 4850 - 440 - 600 = 4610
        self.assertIn(4000.0, flat_vals)
        self.assertIn(4610.0, flat_vals)
        self.assertIn('Margin healthy: +3.8 pp above baseline.', flat_vals)
        self.assertIn("'=CMD|danger guardrail check", flat_vals)

        # Verify P&L Excel number formats and decimal margin storage.
        pnl_by_label = {}
        for r in ws_single.iter_rows():
            if r[0].value in (
                'Net Revenue',
                'COGS',
                'Domestic Carrier Cost',
                'International Carrier Cost',
                'Contribution Profit',
                'Contribution Margin (%)',
            ):
                pnl_by_label[r[0].value] = r
        self.assertEqual(pnl_by_label['Domestic Carrier Cost'][1].value, 400.0)
        self.assertEqual(pnl_by_label['Domestic Carrier Cost'][2].value, 440.0)
        self.assertEqual(pnl_by_label['International Carrier Cost'][1].value, 600.0)
        self.assertEqual(pnl_by_label['Contribution Profit'][1].number_format, '$#,##0.00')
        self.assertEqual(pnl_by_label['Contribution Profit'][3].number_format, '+$#,##0.00;-$#,##0.00;$0.00')
        self.assertAlmostEqual(pnl_by_label['Contribution Margin (%)'][1].value, 0.4, places=4)
        self.assertAlmostEqual(pnl_by_label['Contribution Margin (%)'][2].value, 0.439, places=4)
        self.assertAlmostEqual(pnl_by_label['Contribution Margin (%)'][3].value, 3.9, places=1)
        self.assertEqual(pnl_by_label['Contribution Margin (%)'][1].number_format, '0.0%')
        self.assertEqual(pnl_by_label['Contribution Margin (%)'][2].number_format, '0.0%')
        self.assertEqual(pnl_by_label['Contribution Margin (%)'][3].number_format, '+0.0" pp";-0.0" pp";0.0" pp"')

        # Staff POST WITH 2 saved scenarios -> two sheets.
        payload_with_saved = dict(base_payload)
        payload_with_saved['saved_scenarios'] = [
            {
                'name': 'Conservative Lift',
                'scope_label': 'All Store',
                'period_label': 'Last 12 Months',
                'revenue': 11200.0,
                'contribution_profit': 4800.0,
                'contribution_margin_pct': 42.9,
                'profit_delta': 800.0,
                'profit_delta_pct': 20.0,
                'assumptions': {
                    'price': 3.0,
                    'volume': 1.0,
                    'cogs': -1.0,
                    'domestic_shipping': 0.0,
                    'international_shipping': 0.0,
                    'recovery': 10.0,
                    'repeat': 5.0,
                },
            },
            {
                'name': 'Aggressive Promo',
                'scope_label': 'Electronics',
                'period_label': 'Last 6 Months',
                'revenue': 12500.0,
                'gross_profit': 5400.0,
                'gross_margin_pct': 43.2,
                'profit_delta': 400.0,
                'profit_delta_pct': 8.0,
                'assumptions': {
                    'price': -10.0,
                    'volume': 20.0,
                    'cogs': -4.0,
                    'domestic_shipping': 5.0,
                    'international_shipping': 2.0,
                    'recovery': 20.0,
                    'repeat': 12.0,
                },
            },
        ]
        res_multi = self.client.post(
            url,
            data=json.dumps(payload_with_saved),
            content_type='application/json',
        )
        self.assertEqual(res_multi.status_code, 200)
        wb_multi = load_workbook(io.BytesIO(res_multi.content))
        self.assertEqual(wb_multi.sheetnames, ['Scenario Summary', 'Saved Comparison'])
        ws_cmp = wb_multi['Saved Comparison']
        cmp_rows = list(ws_cmp.iter_rows(values_only=True))
        self.assertEqual(len(cmp_rows), 3)
        self.assertEqual(cmp_rows[0], (
            'Scenario Name',
            'Scope',
            'Period',
            'Net Revenue ($)',
            'Contribution Profit ($)',
            'Contribution Margin (%)',
            'Profit Delta ($)',
            'Profit Delta (%)',
            'Price %',
            'Volume %',
            'COGS %',
            'Dom. Carrier %',
            'Intl. Carrier %',
            'Recovery %',
            'Repeat %',
        ))
        self.assertEqual(cmp_rows[1][0], 'Conservative Lift')
        self.assertEqual(cmp_rows[1][3], 11200.0)
        self.assertEqual(cmp_rows[1][4], 4800.0)
        self.assertAlmostEqual(cmp_rows[1][5], 0.429, places=4)
        self.assertEqual(ws_cmp.cell(row=2, column=6).number_format, '0.0%')
        self.assertEqual(cmp_rows[1][6], 800.0)
        self.assertEqual(ws_cmp.cell(row=2, column=7).number_format, '+$#,##0.00;-$#,##0.00;$0.00')
        self.assertAlmostEqual(cmp_rows[1][7], 0.2, places=4)
        # Legacy gross_profit / gross_margin_pct fallback still supported on Sheet 2.
        self.assertEqual(cmp_rows[2][0], 'Aggressive Promo')
        self.assertEqual(cmp_rows[2][4], 5400.0)
        self.assertAlmostEqual(cmp_rows[2][5], 0.432, places=4)
        self.assertAlmostEqual(cmp_rows[2][8], -0.1, places=4)
        self.assertAlmostEqual(cmp_rows[2][9], 0.2, places=4)

    def test_scenario_export_pdf_endpoint(self):
        url = '/analytics/scenario-lab/export-pdf/'

        # Anonymous POST rejected.
        res_anon = self.client.post(url, data='{}', content_type='application/json')
        self.assertEqual(res_anon.status_code, 302)
        self.assertIn('/login/', res_anon['Location'])

        # Non-staff POST rejected.
        self.client.force_login(self.user1)
        res_user = self.client.post(url, data='{}', content_type='application/json')
        self.assertEqual(res_user.status_code, 302)
        self.assertIn('/login/', res_user['Location'])

        # Invalid JSON / non-object payload rejected with 400.
        self.client.force_login(self.staff)
        res_bad = self.client.post(url, data='{invalid-json', content_type='application/json')
        self.assertEqual(res_bad.status_code, 400)
        res_list = self.client.post(url, data='[1, 2, 3]', content_type='application/json')
        self.assertEqual(res_list.status_code, 400)

        # Full payload with waterfall_steps, negative deltas, HTML tags, '&', and >5 guardrails.
        payload = {
            'scenario_name': 'Q4 Margin Defense & Promo Plan',
            'scope_label': 'Home & Garden',
            'period_label': 'Last 12 Months',
            'levers': {
                'price': -4.0,
                'volume': 12.0,
                'cogs': -2.5,
                'domestic_shipping': 8.0,
                'international_shipping': -5.0,
                'recovery': 10.0,
                'repeat': 4.0,
            },
            'baseline': {
                'revenue': 4100000.0,
                'cogs': 2200000.0,
                'domestic_shipping': 320000.0,
                'international_shipping': 180000.0,
                'contribution_profit': 1400000.0,
                'contribution_margin_pct': 34.1,
            },
            'simulated': {
                'revenue': 4420000.0,
                'cogs': 2410000.0,
                'domestic_shipping': 380000.0,
                'international_shipping': 170000.0,
                'contribution_profit': 1460000.0,
                'contribution_margin_pct': 33.0,
            },
            'waterfall_steps': [
                {'label': 'Baseline', 'value': 1400000.0, 'kind': 'baseline'},
                {'label': 'Price & Promo', 'value': -164000.0, 'kind': 'delta'},
                {'label': 'Volume Lift', 'value': 345000.0, 'kind': 'delta'},
                {'label': 'COGS & Ship', 'value': -121000.0, 'kind': 'delta'},
                {'label': 'Simulated', 'value': 1460000.0, 'kind': 'total'},
            ],
            'guardrails': [
                {'level': 'warning', 'message': '<b>Margin Compression:</b> -1.1 pp vs baseline & below target.'},
                'Volume lift assumes +12% conversion elasticity.',
                'Domestic carrier surcharge exposure remains elevated.',
                'International lane savings depend on Q4 freight lock.',
                'Monitor repeat-buyer cohort retention monthly.',
                'Extra guardrail note that must not push PDF onto page 2.',
                'Second extra guardrail note for single-page stress test.',
            ],
        }
        res_pdf = self.client.post(url, data=json.dumps(payload), content_type='application/json')
        self.assertEqual(res_pdf.status_code, 200)
        self.assertEqual(res_pdf['Content-Type'], 'application/pdf')
        self.assertTrue(res_pdf['Content-Disposition'].startswith('attachment; filename="scenario_lab_brief_'))
        self.assertTrue(res_pdf['Content-Disposition'].endswith('.pdf"'))
        self.assertTrue(res_pdf.content.startswith(b'%PDF-'))
        self.assertGreater(len(res_pdf.content), 1000)
        # Ensure single-page A4 document (ReportLab writes /Count 1 on the Pages dictionary).
        self.assertIn(b'/Count 1', res_pdf.content)

        # Minimal empty payload and negative-profit fallback payload must also succeed on 1 page.
        res_empty = self.client.post(url, data='{}', content_type='application/json')
        self.assertEqual(res_empty.status_code, 200)
        self.assertTrue(res_empty.content.startswith(b'%PDF-'))
        self.assertGreater(len(res_empty.content), 1000)
        self.assertIn(b'/Count 1', res_empty.content)

        neg_payload = {
            'name': 'Downside Stress Test',
            'scope': 'Electronics',
            'period': 'Last 6 Months',
            'baseline': {'revenue': 50000.0, 'cogs': 30000.0, 'shipping': 5000.0},
            'simulated': {'revenue': 40000.0, 'cogs': 32000.0, 'shipping': 12000.0},
        }
        res_neg = self.client.post(url, data=json.dumps(neg_payload), content_type='application/json')
        self.assertEqual(res_neg.status_code, 200)
        self.assertTrue(res_neg.content.startswith(b'%PDF-'))
        self.assertGreater(len(res_neg.content), 1000)
        self.assertIn(b'/Count 1', res_neg.content)


class SimulatorP0P1HardeningTests(TestCase):
    """
    Regression suite covering P0 & P1 Synthetic Data Simulator audit fixes:
    H-01 (prod guardrail & superuser RBAC), H-02 (full transaction atomicity),
    H-03/H-07 (order/cart/active-item/stock invariants), H-04 (Step 3c N+1 fix),
    H-05 (cache-backed distributed lock & status), H-11 (OFF10 parity),
    H-12 (isolated PRNG & reference_date reproducibility), H-13 (config validation & empty cache guard).
    """

    @classmethod
    def setUpTestData(cls):
        cls.staff_only = User.objects.create_user(
            username='sim_staff_only', password='pw', is_staff=True, is_superuser=False,
        )
        cls.superuser = User.objects.create_user(
            username='sim_superuser', password='pw', is_staff=True, is_superuser=True,
        )

    def _build_fake_amazon_data(self, n_products=25, low_price=False):
        return {
            'schema_version': 2,
            'products': [
                {
                    'parent_asin': f'P0P1ASIN{i:04d}',
                    'title': f'Controlled Product {i}',
                    'brand': f'Brand_{i % 7}',
                    'description': f'Controlled description {i}',
                    'price': 5.00 if low_price else round(10.0 + (i % 15) * 2.5, 2),
                    'category': 'Electronics' if i % 2 == 0 else 'Books',
                    'details': {'Color': 'Black'},
                    'features': [],
                }
                for i in range(n_products)
            ],
            'reviews': [],
        }

    def _valid_config(self, num_users=40, seed=42):
        return {
            'simulation_params': {
                'num_users': num_users,
                'monthly_inflation': 0.005,
                'foreign_ratio': 0.20,
                'seed': seed,
            },
            'product_tiers': {
                'tier_1_best_sellers': {'percentage_of_catalog': 0.10, 'sales_weight': 0.50},
                'tier_2_steady_sellers': {'percentage_of_catalog': 0.20, 'sales_weight': 0.30},
                'tier_3_slow_sellers': {'percentage_of_catalog': 0.30, 'sales_weight': 0.15},
                'tier_4_long_tail': {'percentage_of_catalog': 0.40, 'sales_weight': 0.05},
            },
            'category_weights': {
                'Electronics': 1.2,
                'Books': 0.8,
            },
        }

    # --- 1. Security & Production Guardrail (H-01) ---
    def test_h01_staff_non_superuser_forbidden_on_generate_and_config_post(self):
        self.client.force_login(self.staff_only)

        res_gen = self.client.post(
            '/analytics/api/generate-dataset/',
            data=json.dumps({'seed': 42}),
            content_type='application/json',
        )
        self.assertEqual(res_gen.status_code, 403)
        self.assertEqual(res_gen.json()['status'], 'error')

        res_cfg = self.client.post(
            '/analytics/api/simulator-config/',
            data=json.dumps(self._valid_config()),
            content_type='application/json',
        )
        self.assertEqual(res_cfg.status_code, 403)
        self.assertEqual(res_cfg.json()['status'], 'error')

    def test_h01_production_guardrail_blocks_without_allow_flag_and_allows_with_flag(self):
        from apps.analytics.services.generator_service import generate_dataset_pipeline

        self.client.force_login(self.superuser)

        # testing.py has DEBUG=False -> is_production_environment() is True
        with patch.dict('os.environ', {'ALLOW_PROD_SIMULATOR': ''}, clear=False):
            res_blocked = self.client.post(
                '/analytics/api/generate-dataset/',
                data=json.dumps({'seed': 42}),
                content_type='application/json',
            )
            self.assertEqual(res_blocked.status_code, 403)
            self.assertIn('ALLOW_PROD_SIMULATOR', res_blocked.json()['message'])

            with self.assertRaises(PermissionError):
                generate_dataset_pipeline(seed=42, num_users=5)

        # Explicit case-insensitive opt-in allows execution
        with patch.dict('os.environ', {'ALLOW_PROD_SIMULATOR': 'TRUE'}, clear=False), patch(
            'apps.analytics.views.start_async_dataset_generation',
            return_value=True,
        ) as mock_start:
            res_allowed = self.client.post(
                '/analytics/api/generate-dataset/',
                data=json.dumps({'seed': 42}),
                content_type='application/json',
            )
            self.assertEqual(res_allowed.status_code, 200)
            self.assertEqual(res_allowed.json()['status'], 'started')
            mock_start.assert_called_once()

    # --- 2. Order, Cart, Active-Item & Stock Invariants (H-03, H-07) ---
    def test_h03_h07_post_generation_invariants_and_coherent_stock(self):
        from django.db.models import Count, Sum

        from apps.analytics.services.generator_service import generate_dataset_pipeline

        fake_data = self._build_fake_amazon_data(n_products=30)
        ref_dt = _aware_dt(2026, 6, 15, 12)
        captured_pre_sale_stock = {}
        original_bulk_update = Item.objects.bulk_update

        def spy_bulk_update(objs, fields, batch_size=None):
            if fields == ['stock'] and not captured_pre_sale_stock:
                for obj in objs:
                    captured_pre_sale_stock[obj.id] = obj.stock
            return original_bulk_update(objs, fields, batch_size=batch_size)

        with patch.dict('os.environ', {'ALLOW_PROD_SIMULATOR': 'true'}), patch(
            'apps.analytics.services.generator_service.get_amazon_data',
            return_value=fake_data,
        ), patch(
            'apps.analytics.services.generator_service.save_simulator_config',
            side_effect=lambda cfg: cfg,
        ), patch.object(Item.objects, 'bulk_update', side_effect=spy_bulk_update):
            generate_dataset_pipeline(
                config_override=self._valid_config(num_users=80, seed=101),
                seed=101,
                num_users=80,
                reference_date=ref_dt,
            )

        # 0 users with > 1 PENDING order
        dup_pending_users = (
            Order.objects.filter(status=OrderStatus.PENDING)
            .values('user_id')
            .annotate(cnt=Count('id'))
            .filter(cnt__gt=1)
            .count()
        )
        self.assertEqual(dup_pending_users, 0)

        # 0 PENDING orders with ordered_date IS NOT NULL, and historical start_date preserved
        pending_orders = list(Order.objects.filter(status=OrderStatus.PENDING))
        self.assertEqual(
            Order.objects.filter(status=OrderStatus.PENDING, ordered_date__isnull=False).count(),
            0,
        )
        for p_ord in pending_orders:
            self.assertLessEqual(p_ord.start_date, ref_dt)

        # 0 duplicate (order_id, item_id) pairs in OrderItem
        dup_order_items = (
            OrderItem.objects.values('order_id', 'item_id')
            .annotate(cnt=Count('id'))
            .filter(cnt__gt=1)
            .count()
        )
        self.assertEqual(dup_order_items, 0)

        # 0 OrderItems pointing to inactive items
        inactive_order_items = OrderItem.objects.filter(item__is_active=False).count()
        self.assertEqual(inactive_order_items, 0)

        # Stock decremented strictly by PAID/SHIPPED/DELIVERED orders only
        paid_statuses = [OrderStatus.PAID, OrderStatus.SHIPPED, OrderStatus.DELIVERED]
        paid_sold = {
            row['item_id']: row['qty']
            for row in OrderItem.objects.filter(order__status__in=paid_statuses)
            .values('item_id')
            .annotate(qty=Sum('quantity'))
        }
        self.assertGreater(len(captured_pre_sale_stock), 0)
        for item in Item.objects.filter(is_active=True):
            expected_final = max(0, captured_pre_sale_stock[item.id] - paid_sold.get(item.id, 0))
            self.assertEqual(item.stock, expected_final)

    # --- 3. No N+1 Queries in Step 3c (H-04) ---
    def test_h04_no_n_plus_one_brand_queries_in_step_3c(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from apps.analytics.services.generator_service import generate_dataset_pipeline

        fake_data = self._build_fake_amazon_data(n_products=25)
        with patch.dict('os.environ', {'ALLOW_PROD_SIMULATOR': 'true'}), patch(
            'apps.analytics.services.generator_service.get_amazon_data',
            return_value=fake_data,
        ), patch(
            'apps.analytics.services.generator_service.save_simulator_config',
            side_effect=lambda cfg: cfg,
        ), CaptureQueriesContext(connection) as ctx:
            generate_dataset_pipeline(
                config_override=self._valid_config(num_users=5, seed=7),
                seed=7,
                num_users=5,
                reference_date=_aware_dt(2026, 6, 15, 12),
            )

        brand_selects = [
            q['sql']
            for q in ctx.captured_queries
            if 'product_brand' in q['sql'] and q['sql'].lstrip().upper().startswith('SELECT')
        ]
        # Must NOT scale with N=25 products (1 query for brands_db + 1 JOIN on Item select_related)
        self.assertLessEqual(len(brand_selects), 3)

    # --- 4. Full Transaction Atomicity (H-02) ---
    def test_h02_mid_pipeline_failure_rolls_back_entire_database(self):
        from apps.analytics.services.generator_service import generate_dataset_pipeline
        from apps.catalog.models import Comments

        sentinel_cat = Category.objects.create(name='Sentinel_Category_Keep')
        sentinel_item = Item.objects.create(
            title='Sentinel Item Keep',
            price=Decimal('99.99'),
            cost=Decimal('50.00'),
            stock=10,
            category=sentinel_cat,
            slug='sentinel-item-keep',
        )
        sentinel_user = User.objects.create_user(username='sentinel_user_keep', password='pw')

        fake_data = self._build_fake_amazon_data(n_products=10)
        with patch.dict('os.environ', {'ALLOW_PROD_SIMULATOR': 'true'}), patch(
            'apps.analytics.services.generator_service.get_amazon_data',
            return_value=fake_data,
        ), patch(
            'apps.analytics.services.generator_service.save_simulator_config',
            side_effect=lambda cfg: cfg,
        ), patch.object(
            Comments.objects,
            'bulk_create',
            side_effect=RuntimeError('Simulated mid-pipeline failure'),
        ):
            with self.assertRaises(RuntimeError):
                generate_dataset_pipeline(
                    config_override=self._valid_config(num_users=10, seed=11),
                    seed=11,
                    num_users=10,
                    reference_date=_aware_dt(2026, 6, 15, 12),
                )

        # Entire purge + partial inserts must be rolled back
        self.assertTrue(Category.objects.filter(pk=sentinel_cat.pk).exists())
        self.assertTrue(Item.objects.filter(pk=sentinel_item.pk).exists())
        self.assertTrue(User.objects.filter(pk=sentinel_user.pk).exists())

    # --- 5. Reproducibility, Isolated PRNG, Config Validation, OFF10 Parity & Empty Cache (H-11, H-12, H-13) ---
    def test_h12_reproducible_runs_and_global_random_uncontaminated(self):
        import random

        from apps.analytics.services.generator_service import generate_dataset_pipeline

        fake_data = self._build_fake_amazon_data(n_products=15)
        ref_dt = _aware_dt(2026, 5, 20, 14)

        random.seed(987654)
        expected_global_seq = [random.random() for _ in range(5)]  # noqa: S311

        def run_snapshot():
            with patch.dict('os.environ', {'ALLOW_PROD_SIMULATOR': 'true'}), patch(
                'apps.analytics.services.generator_service.get_amazon_data',
                return_value=fake_data,
            ), patch(
                'apps.analytics.services.generator_service.save_simulator_config',
                side_effect=lambda cfg: cfg,
            ):
                generate_dataset_pipeline(
                    config_override=self._valid_config(num_users=25, seed=314),
                    seed=314,
                    num_users=25,
                    reference_date=ref_dt,
                )
            orders = list(
                Order.objects.order_by('id').values_list('status', 'total', 'start_date', 'ordered_date')
            )
            emails = list(
                User.objects.exclude(is_superuser=True).order_by('username').values_list('email', flat=True)
            )
            suppliers = list(Supplier.objects.order_by('id').values_list('name', 'country'))
            return {
                'items': Item.objects.count(),
                'orders': len(orders),
                'order_rows': orders,
                'emails': emails,
                'suppliers': suppliers,
            }

        random.seed(987654)
        snap1 = run_snapshot()
        actual_global_seq = [random.random() for _ in range(5)]  # noqa: S311
        self.assertEqual(actual_global_seq, expected_global_seq)

        snap2 = run_snapshot()
        self.assertEqual(snap1, snap2)

    def test_h13_config_validation_rejects_invalid_payloads_without_corrupting_file(self):
        import tempfile
        from pathlib import Path

        from apps.analytics.services.generator_service import save_simulator_config

        self.client.force_login(self.superuser)

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / 'weights_config.json'
            baseline = self._valid_config()
            cfg_path.write_text(json.dumps(baseline), encoding='utf-8')

            with patch(
                'apps.analytics.services.generator_service.get_config_filepath',
                return_value=str(cfg_path),
            ):
                invalid_payloads = [
                    {'simulation_params': {'monthly_inflation': -1.5}},
                    {'simulation_params': {'num_users': 0}},
                    {'simulation_params': {'foreign_ratio': 1.5}},
                    {'category_weights': {'Electronics': -0.2}},
                    {
                        'product_tiers': {
                            'tier_1_best_sellers': {'percentage_of_catalog': 0.50, 'sales_weight': 0.90},
                            'tier_2_steady_sellers': {'percentage_of_catalog': 0.40, 'sales_weight': 0.30},
                            'tier_3_slow_sellers': {'percentage_of_catalog': 0.30, 'sales_weight': 0.15},
                            'tier_4_long_tail': {'percentage_of_catalog': 0.00, 'sales_weight': 0.05},
                        }
                    },
                ]
                for bad in invalid_payloads:
                    with self.assertRaises(ValueError):
                        save_simulator_config(bad)

                    res = self.client.post(
                        '/analytics/api/simulator-config/',
                        data=json.dumps(bad),
                        content_type='application/json',
                    )
                    self.assertEqual(res.status_code, 400)

                # File on disk must remain untouched
                self.assertEqual(json.loads(cfg_path.read_text(encoding='utf-8')), baseline)

    def test_h11_off10_coupon_parity_for_small_subtotals(self):
        from apps.analytics.services.generator_service import generate_dataset_pipeline

        fake_data = self._build_fake_amazon_data(n_products=12, low_price=True)
        with patch.dict('os.environ', {'ALLOW_PROD_SIMULATOR': 'true'}), patch(
            'apps.analytics.services.generator_service.get_amazon_data',
            return_value=fake_data,
        ), patch(
            'apps.analytics.services.generator_service.save_simulator_config',
            side_effect=lambda cfg: cfg,
        ):
            generate_dataset_pipeline(
                config_override=self._valid_config(num_users=60, seed=55),
                seed=55,
                num_users=60,
                reference_date=_aware_dt(2026, 6, 15, 12),
            )

        small_off10_orders = [
            o for o in Order.objects.filter(discount_code='OFF10').prefetch_related('items')
            if o.get_items_subtotal() < Decimal('25.00')
        ]
        self.assertGreater(len(small_off10_orders), 0)
        for order in small_off10_orders:
            generated_discount = order.discount
            generated_total = order.total
            recalculated_discount = order.recalculate_discount()
            recalculated_total = order.calculate_total()
            self.assertEqual(generated_discount, recalculated_discount)
            self.assertEqual(generated_total, recalculated_total)

    def test_h13_empty_amazon_ingest_does_not_write_cache_file(self):
        import tempfile
        from pathlib import Path

        from apps.analytics.data_ingestion import get_amazon_data

        with tempfile.TemporaryDirectory() as tmpdir:
            cache_path = Path(tmpdir) / 'amazon_ingest_cache.json'
            with patch(
                'apps.analytics.data_ingestion.fetch_category_data',
                side_effect=lambda cat, *a, **kw: (cat, [], []),
            ):
                data = get_amazon_data(tmpdir, limit_meta=5, limit_reviews=5)

            self.assertEqual(data['products'], [])
            self.assertFalse(cache_path.exists())

    # --- 6. Distributed Cache Lock & Status (H-05) ---
    @override_settings(
        CACHES={
            'default': {
                'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                'LOCATION': 'sim-distributed-lock-test',
            }
        }
    )
    def test_h05_cache_lock_prevents_concurrent_runs_and_releases_on_success_and_failure(self):
        from apps.analytics.services.generator_service import (
            SIMULATOR_LOCK_KEY,
            generate_dataset_pipeline,
            get_generation_progress,
        )
        from apps.catalog.models import Comments

        cache.clear()
        self.client.force_login(self.superuser)
        try:
            # Pre-acquired lock triggers 409 Conflict via HTTP and RuntimeError via service
            cache.add(SIMULATOR_LOCK_KEY, 'existing-worker-token', timeout=600)
            with patch.dict('os.environ', {'ALLOW_PROD_SIMULATOR': 'true'}):
                res_conflict = self.client.post(
                    '/analytics/api/generate-dataset/',
                    data=json.dumps({'seed': 42}),
                    content_type='application/json',
                )
                self.assertEqual(res_conflict.status_code, 409)
                self.assertEqual(res_conflict.json()['status'], 'running')

                with self.assertRaises(RuntimeError):
                    generate_dataset_pipeline(seed=42, num_users=5)

            # Release foreign lock and verify normal run releases its own lock & stores status
            cache.delete(SIMULATOR_LOCK_KEY)
            fake_data = self._build_fake_amazon_data(n_products=10)
            with patch.dict('os.environ', {'ALLOW_PROD_SIMULATOR': 'true'}), patch(
                'apps.analytics.services.generator_service.get_amazon_data',
                return_value=fake_data,
            ), patch(
                'apps.analytics.services.generator_service.save_simulator_config',
                side_effect=lambda cfg: cfg,
            ):
                generate_dataset_pipeline(
                    config_override=self._valid_config(num_users=10, seed=42),
                    seed=42,
                    num_users=10,
                    reference_date=_aware_dt(2026, 6, 15, 12),
                )

            self.assertIsNone(cache.get(SIMULATOR_LOCK_KEY))
            progress = get_generation_progress()
            self.assertFalse(progress['is_running'])
            self.assertEqual(progress['progress_pct'], 100)
            self.assertIsNone(progress['error'])

            # Failed run must also release lock and record error in shared cache
            with patch.dict('os.environ', {'ALLOW_PROD_SIMULATOR': 'true'}), patch(
                'apps.analytics.services.generator_service.get_amazon_data',
                return_value=fake_data,
            ), patch(
                'apps.analytics.services.generator_service.save_simulator_config',
                side_effect=lambda cfg: cfg,
            ), patch.object(
                Comments.objects,
                'bulk_create',
                side_effect=RuntimeError('Boom'),
            ):
                with self.assertRaises(RuntimeError):
                    generate_dataset_pipeline(
                        config_override=self._valid_config(num_users=10, seed=42),
                        seed=42,
                        num_users=10,
                        reference_date=_aware_dt(2026, 6, 15, 12),
                    )

            self.assertIsNone(cache.get(SIMULATOR_LOCK_KEY))
            failed_progress = get_generation_progress()
            self.assertFalse(failed_progress['is_running'])
            self.assertIn('Boom', failed_progress['error'])
        finally:
            cache.clear()


