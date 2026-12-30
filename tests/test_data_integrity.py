"""
Regression tests for the Analytics Portal Data Science & Integrity Audit.

Covers:
1. Price parsing (range strings) & realistic USD fallback (no $50,000 ARS cap).
2. Rescaled USD shipping, coupon, and default monthly inflation constants.
3. Category reconciliation & Top 6 populated categories in SimulatorView.
4. generate_data --users CLI argument & Order.start_date backfilling.
5. Dashboard Abandonment Rate strict period + category scoping.
6. Dashboard AOV delta % vs. prior_aov reference alignment.
7. Scenario Lab shipping split via user profile country.
"""

import json
from datetime import date, datetime, time
from decimal import Decimal
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.analytics.data_ingestion import parse_price
from apps.analytics.services.generator_service import (
    generate_dataset_pipeline,
    get_simulator_config,
)
from apps.analytics.services.kpi_service import (
    CATEGORICAL_PALETTE,
    _shift_months,
    get_dashboard_kpis,
)
from apps.analytics.services.scenario_service import get_scenario_baseline
from apps.analytics.views import get_simulator_spotlight_categories
from apps.catalog.models import Brand, Category, Item, Supplier
from apps.orders.models import Order, OrderItem, OrderStatus, Profile


def _aware_dt(y, m, d, hour=12):
    return timezone.make_aware(
        datetime.combine(date(y, m, d), time(hour, 0)),
        timezone.get_current_timezone(),
    )


class UsdConstantsAndParsingTests(TestCase):
    def test_usd_shipping_and_inflation_defaults(self):
        self.assertEqual(settings.DOMESTIC_SHIPPING_COST, Decimal('9.99'))
        self.assertEqual(settings.INTERNATIONAL_SHIPPING_COST, Decimal('29.99'))
        cfg = get_simulator_config()
        self.assertAlmostEqual(
            float(cfg['simulation_params']['monthly_inflation']),
            0.005,
            places=4,
        )

    def test_price_parser_handles_ranges_commas_and_invalid(self):
        self.assertEqual(parse_price("$12.99 - $24.99"), 12.99)
        self.assertEqual(parse_price("$1,249.50"), 1249.50)
        self.assertEqual(parse_price("19.99"), 19.99)
        self.assertIsNone(parse_price("None"))
        self.assertIsNone(parse_price(""))
        self.assertIsNone(parse_price(None))

    def test_off10_coupon_applies_ten_dollars(self):
        user = User.objects.create_user(username="couponuser", password="pw")
        cat = Category.objects.create(name="Electronics")
        brand = Brand.objects.create(name="TestBrand")
        sup = Supplier.objects.create(name="TestSup", country="United States")
        item = Item.objects.create(
            title="Cable", price=Decimal('25.00'), cost=Decimal('10.00'),
            stock=10, category=cat, brand=brand, supplier=sup,
        )
        order = Order.objects.create(user=user, status=OrderStatus.PENDING)
        OrderItem.objects.create(order=order, item=item, quantity=2)
        order.discount_code = 'OFF10'
        total = order.calculate_total()
        self.assertEqual(order.discount, Decimal('10.00'))
        # Option 2 Global Free Shipping: customer total excludes carrier cost while shipping_cost stays populated
        self.assertEqual(order.shipping_cost, Decimal('9.99'))
        self.assertEqual(total, Decimal('50.00') - Decimal('10.00'))


class GeneratorPriceAndCategoryIntegrityTests(TestCase):
    @override_settings(DEBUG=True)
    def test_generator_realistic_usd_prices_and_start_date_backfill(self):
        fake_amazon_data = {
            "products": [
                {
                    "parent_asin": f"ASIN{i:04d}",
                    "title": f"Product {i}",
                    "brand": "Acme",
                    "description": "Test description",
                    "price": None if i % 2 == 0 else 29.99 + (i % 20),
                    "category": "Electronics" if i < 15 else "Books",
                    "details": {},
                    "features": [],
                }
                for i in range(30)
            ],
            "reviews": [],
        }

        with patch.dict('os.environ', {'ALLOW_PROD_SIMULATOR': 'true'}), patch(
            'apps.analytics.services.generator_service.get_amazon_data',
            return_value=fake_amazon_data,
        ), patch(
            'apps.analytics.services.generator_service.save_simulator_config',
            side_effect=lambda cfg: cfg,
        ):
            generate_dataset_pipeline(
                config_override={
                    "simulation_params": {
                        "num_users": 15,
                        "monthly_inflation": 0.005,
                        "foreign_ratio": 0.2,
                        "seed": 42,
                    },
                    "product_tiers": {
                        "tier_1_best_sellers": {"percentage_of_catalog": 0.1, "sales_weight": 0.5},
                        "tier_2_steady_sellers": {"percentage_of_catalog": 0.2, "sales_weight": 0.3},
                        "tier_3_slow_sellers": {"percentage_of_catalog": 0.3, "sales_weight": 0.15},
                        "tier_4_long_tail": {"percentage_of_catalog": 0.4, "sales_weight": 0.05},
                    },
                    "category_weights": {
                        "Electronics": 1.5,
                        "Books": 1.0,
                    },
                },
                seed=42,
                num_users=15,
            )

        items = list(Item.objects.all())
        self.assertEqual(len(items), 30)
        for itm in items:
            self.assertGreater(itm.price, Decimal('0.00'))
            self.assertLessEqual(itm.price, Decimal('250.00'))
            self.assertGreater(itm.cost, Decimal('0.00'))
            self.assertLess(itm.cost, itm.price)

        # Synthetic orders must backfill start_date == ordered_date
        orders = list(Order.objects.filter(ordered_date__isnull=False))
        self.assertGreater(len(orders), 0)
        for ord_obj in orders:
            self.assertEqual(ord_obj.start_date, ord_obj.ordered_date)

    def test_generate_data_cli_accepts_users_flag(self):
        with patch('apps.analytics.management.commands.generate_data.generate_dataset_pipeline') as mock_gen:
            call_command('generate_data', '--seed', '123', '--users', '250', '--noinput')
            mock_gen.assert_called_once()
            _, kwargs = mock_gen.call_args
            self.assertEqual(kwargs.get('seed'), 123)
            self.assertEqual(kwargs.get('num_users'), 250)


class SimulatorTop6CategoriesTests(TestCase):
    def test_spotlight_categories_returns_top_6_populated_only(self):
        categories = get_simulator_spotlight_categories(limit=6)
        self.assertEqual(len(categories), 6)
        keys = [c['key'] for c in categories]
        # Empty Beauty_and_Personal_Care must never appear
        self.assertNotIn('Beauty_and_Personal_Care', keys)
        for cat in categories:
            self.assertGreater(cat['product_count'], 0)
            self.assertNotIn('_', cat['label'])
            self.assertTrue(cat['color'].startswith('#'))

    def test_simulator_view_passes_all_populated_categories_context(self):
        staff = User.objects.create_user(username="simstaff", password="pw", is_staff=True)
        self.client.force_login(staff)
        res = self.client.get('/analytics/simulator/')
        self.assertEqual(res.status_code, 200)
        spotlight = res.context['spotlight_categories']
        total_populated = res.context['total_populated_categories']
        self.assertEqual(len(spotlight), total_populated)
        self.assertGreater(len(spotlight), 6)
        self.assertEqual(res.context['other_categories_count'], 0)
        self.assertNotIn('Beauty_and_Personal_Care', [c['key'] for c in spotlight])
        parsed = json.loads(res.context['spotlight_categories_json'])
        self.assertEqual(len(parsed), total_populated)


class DashboardKpiReconciliationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="reconcile_u", password="pw")
        cls.cat_tech = Category.objects.create(name="Electronics")
        cls.cat_home = Category.objects.create(name="Home_and_Kitchen")
        cls.brand = Brand.objects.create(name="B1")
        cls.sup = Supplier.objects.create(name="S1", country="United States")
        cls.item_tech = Item.objects.create(
            title="Headphones", price=Decimal('100.00'), cost=Decimal('50.00'),
            stock=50, category=cls.cat_tech, brand=cls.brand, supplier=cls.sup,
        )
        cls.item_home = Item.objects.create(
            title="Kettle", price=Decimal('50.00'), cost=Decimal('25.00'),
            stock=50, category=cls.cat_home, brand=cls.brand, supplier=cls.sup,
        )

    def test_abandonment_rate_scopes_pending_to_period_and_category(self):
        now_local = timezone.localtime(timezone.now())
        prev_y, prev_m = _shift_months(now_local.year, now_local.month, -1)
        old_y, old_m = _shift_months(now_local.year, now_local.month, -3)

        # Latest complete month (prev): 3 paid Electronics, 1 pending Electronics, 1 pending Home
        for d in (5, 10, 15):
            o = Order.objects.create(
                user=self.user, status=OrderStatus.PAID, total=100.00,
                ordered_date=_aware_dt(prev_y, prev_m, d),
            )
            OrderItem.objects.create(
                order=o, item=self.item_tech, quantity=1,
                unit_price=100.00, unit_cost=50.00, subtotal=100.00,
            )

        pend_tech = Order.objects.create(
            user=self.user, status=OrderStatus.PENDING, total=100.00,
            ordered_date=_aware_dt(prev_y, prev_m, 16),
        )
        OrderItem.objects.create(
            order=pend_tech, item=self.item_tech, quantity=1,
            unit_price=100.00, unit_cost=50.00, subtotal=100.00,
        )

        pend_home = Order.objects.create(
            user=self.user, status=OrderStatus.PENDING, total=50.00,
            ordered_date=_aware_dt(prev_y, prev_m, 17),
        )
        OrderItem.objects.create(
            order=pend_home, item=self.item_home, quantity=1,
            unit_price=50.00, unit_cost=25.00, subtotal=50.00,
        )

        # Older month (3 months ago): 5 pending orders — MUST NOT pollute latest month's abandonment rate
        for d in range(1, 6):
            old_p = Order.objects.create(
                user=self.user, status=OrderStatus.PENDING, total=100.00,
                ordered_date=_aware_dt(old_y, old_m, d),
            )
            OrderItem.objects.create(
                order=old_p, item=self.item_tech, quantity=1,
                unit_price=100.00, unit_cost=50.00, subtotal=100.00,
            )

        # Default 'latest': 3 paid, 2 pending in prev month -> 2 / 5 = 40.0%
        kpis_all = get_dashboard_kpis(range_key='latest', use_cache=False)
        self.assertEqual(kpis_all['abandoned_carts_count'], 2)
        self.assertEqual(kpis_all['abandonment_rate_pct'], 40.0)

        # Category cross-filter 'Electronics': 3 paid, 1 pending -> 1 / 4 = 25.0%
        kpis_tech = get_dashboard_kpis(
            range_key='latest', category='Electronics', use_cache=False
        )
        self.assertEqual(kpis_tech['abandoned_carts_count'], 1)
        self.assertEqual(kpis_tech['abandonment_rate_pct'], 25.0)

    def test_aov_delta_matches_prior_aov_reference(self):
        now_local = timezone.localtime(timezone.now())
        prev_y, prev_m = _shift_months(now_local.year, now_local.month, -1)
        prev2_y, prev2_m = _shift_months(now_local.year, now_local.month, -2)

        # Prior month (prev2): AOV = 100.00
        o_p2 = Order.objects.create(
            user=self.user, status=OrderStatus.PAID, total=100.00,
            ordered_date=_aware_dt(prev2_y, prev2_m, 10),
        )
        OrderItem.objects.create(
            order=o_p2, item=self.item_tech, quantity=1,
            unit_price=100.00, unit_cost=50.00, subtotal=100.00,
        )

        # Current month (prev): AOV = 120.00 (+20.0% vs prior_aov 100.00)
        o_p1 = Order.objects.create(
            user=self.user, status=OrderStatus.PAID, total=120.00,
            ordered_date=_aware_dt(prev_y, prev_m, 10),
        )
        OrderItem.objects.create(
            order=o_p1, item=self.item_tech, quantity=1,
            unit_price=120.00, unit_cost=60.00, subtotal=120.00,
        )

        kpis = get_dashboard_kpis(range_key='latest', use_cache=False)
        self.assertEqual(kpis['avg_order_value'], 120.0)
        self.assertEqual(kpis['prior_aov'], 100.0)
        self.assertEqual(kpis['avg_order_value_mom_pct'], 20.0)

    def test_categorical_palette_uses_new_tokens(self):
        self.assertEqual(CATEGORICAL_PALETTE[0], '#26A69A')
        self.assertNotIn('#5B8DEF', CATEGORICAL_PALETTE)


class ScenarioShippingProfileClassificationTests(TestCase):
    def test_shipping_split_uses_profile_country_not_hardcoded_threshold(self):
        u_us = User.objects.create_user(username="us_buyer", password="pw")
        u_de = User.objects.create_user(username="de_buyer", password="pw")
        Profile.objects.create(user=u_us, country="United States")
        Profile.objects.create(user=u_de, country="Germany")

        cat = Category.objects.create(name="Electronics")
        brand = Brand.objects.create(name="B1")
        sup = Supplier.objects.create(name="S1", country="United States")
        item = Item.objects.create(
            title="Speaker", price=Decimal('100.00'), cost=Decimal('50.00'),
            stock=10, category=cat, brand=brand, supplier=sup,
        )

        # Even if a legacy US order had shipping_cost=500.00 (>= new $29.99 intl threshold),
        # user profile country='United States' must classify it as DOMESTIC.
        o_us = Order.objects.create(
            user=u_us, status=OrderStatus.PAID,
            shipping_cost=Decimal('500.00'), total=Decimal('600.00'),
            ordered_date=_aware_dt(2026, 4, 15),
        )
        OrderItem.objects.create(
            order=o_us, item=item, quantity=1,
            unit_price=Decimal('100.00'), unit_cost=Decimal('50.00'), subtotal=Decimal('100.00'),
        )

        o_de = Order.objects.create(
            user=u_de, status=OrderStatus.PAID,
            shipping_cost=Decimal('29.99'), total=Decimal('129.99'),
            ordered_date=_aware_dt(2026, 4, 16),
        )
        OrderItem.objects.create(
            order=o_de, item=item, quantity=1,
            unit_price=Decimal('100.00'), unit_cost=Decimal('50.00'), subtotal=Decimal('100.00'),
        )

        baseline = get_scenario_baseline(scope='all', period='all', use_cache=False)
        self.assertEqual(baseline['domestic_shipping_total'], 500.0)
        self.assertEqual(baseline['international_shipping_total'], 29.99)
