"""
tests/test_database_ai_endpoints.py

Consolidated test suite for AI engine internal database endpoints:
1. Transversal Security & Header Authentication:
   - All internal routes in apps.core.internal_urls.urlpatterns reject requests
     missing or with an invalid X-Internal-Secret (HTTP 401), without hitting the DB.
   - Non-allowed HTTP methods return HTTP 405 Method Not Allowed.
2. Module 1: Dynamic Aggregation Query (GET /api/v1/internal/analytics/query/)
   - Grouping across category, brand, and payment_method.
   - Date-range filtering (endpoint and direct service layer) and exact summary math.
   - Invalid limit validation.
3. Module 2.1: Inventory Health (GET /api/v1/internal/inventory/health/)
   - Exact SKU status breakdown, inventory valuation, and critical items.
4. Module 2.2: Margins & Profitability (GET /api/v1/internal/analytics/margins/)
   - Multi-dimensional gross margin aggregations and sorting.
   - Exact date-range filtering (endpoint and direct service layer).
5. Module 3: Funnel & Cart Metrics (GET /api/v1/internal/analytics/funnel/)
   - Exact cart abandonment/conversion rates, abandoned product ranking,
     coupon effectiveness, and payment method breakdown.
6. Module 4: Reviews Summary (GET /api/v1/internal/catalog/reviews-summary/)
   - Exact rating distributions, positive/negative sentiment isolation,
     item_id filter, and max_rating filter.
7. Module 5: Customer Insights & RFM (GET /api/v1/internal/customers/insights/)
   - Exact RFM segmentation, LTV averages, repeat rate, and geography.
8. Module 6: Semantic & Natural-Language Search
   - Intent detection (gaming, audio_music, fashion_clothing), inactive exclusion,
     and Spanish NL synonym search ("dime un libro barato") excluding unrelated items.
9. Module 7: Read-Only SQL Sandbox (POST /api/v1/internal/query/raw-read/)
   - Valid SELECT / CTE / GROUP BY queries, SQL injection and Step-4 keyword blocking,
     and forbidden sensitive tables (including auth_user).
10. Audited December 2025 Top 5 Category Ranking (endpoint & service layer).
11. Dedicated Read-Only Sandbox Database Alias & Atomic Transaction Timeout Mechanics.
"""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from django.conf import settings
from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from apps.catalog.models import Brand, Category, Comments, Item, Supplier
from apps.core import internal_urls
from apps.orders.models import Order, OrderItem, OrderStatus, PaymentMethod, Profile
from tests.conftest import INTERNAL_ENDPOINT_METHODS


@pytest.fixture
def ai_endpoints_dataset(db):
    """
    Sets up a deterministic business dataset for multi-dimensional testing:
    - 3 Categories, 3 Brands, 2 Suppliers
    - 5 Items (4 active with distinct prices/costs/stock levels, 1 inactive)
    - 4 Users with profiles in United States, Spain, and France
    - 5 Orders (4 PAID, 1 PENDING)
    - 3 Reviews (5, 4, and 1 stars)
    """
    now = timezone.now()

    # 1. Categories
    cat_electronics = Category.objects.create(name="Electronics")
    cat_laptops = Category.objects.create(name="Laptops")
    cat_audio = Category.objects.create(name="Digital_Music")

    # 2. Brands
    brand_asus = Brand.objects.create(name="Asus ROG")
    brand_sony = Brand.objects.create(name="Sony")
    brand_apple = Brand.objects.create(name="Apple")

    # 3. Suppliers
    sup_usa = Supplier.objects.create(name="FastShip Logistics", country="United States")
    sup_asia = Supplier.objects.create(name="GlobalTech Supply", country="China")

    # 4. Items
    item_laptop = Item.objects.create(
        title="ROG Strix G16 Gaming Laptop",
        description="High performance gaming laptop with RGB keyboard and RTX 4070",
        price=Decimal("1500.00"),
        cost=Decimal("900.00"),
        stock=15,
        minimum_stock=5,
        category=cat_laptops,
        brand=brand_asus,
        supplier=sup_usa,
        is_active=True,
    )
    item_headphones = Item.objects.create(
        title="Sony WH-1000XM5 Wireless Headphones",
        description="Premium noise cancelling audio headphones for music and podcast",
        price=Decimal("400.00"),
        cost=Decimal("240.00"),
        stock=2,
        minimum_stock=5,
        category=cat_audio,
        brand=brand_sony,
        supplier=sup_asia,
        is_active=True,
    )
    item_mouse = Item.objects.create(
        title="ROG Gladius RGB Gaming Mouse",
        description="Ergonomic optical sensor gaming mouse for esports",
        price=Decimal("80.00"),
        cost=Decimal("30.00"),
        stock=0,
        minimum_stock=10,
        category=cat_electronics,
        brand=brand_asus,
        supplier=sup_usa,
        is_active=True,
    )
    item_keyboard = Item.objects.create(
        title="Apple Magic Keyboard with Touch ID",
        description="Ergonomic wireless office keyboard for developer productivity",
        price=Decimal("180.00"),
        cost=Decimal("110.00"),
        stock=25,
        minimum_stock=5,
        category=cat_electronics,
        brand=brand_apple,
        supplier=sup_usa,
        is_active=True,
    )
    item_inactive = Item.objects.create(
        title="Discontinued Legacy Audio Cable",
        description="Old stereo jack cable",
        price=Decimal("15.00"),
        cost=Decimal("5.00"),
        stock=100,
        minimum_stock=5,
        category=cat_audio,
        brand=brand_sony,
        supplier=sup_asia,
        is_active=False,
    )

    # 5. Users & Profiles
    u_vip = User.objects.create_user(username="alex_vip", email="alex@vip.com", password="password123")
    Profile.objects.create(user=u_vip, country="United States", city="San Francisco", province="California")

    u_loyal = User.objects.create_user(username="carlos_buyer", email="carlos@buyer.es", password="password123")
    Profile.objects.create(user=u_loyal, country="Spain", city="Madrid", province="Madrid")

    u_new = User.objects.create_user(username="sophie_new", email="sophie@france.fr", password="password123")
    Profile.objects.create(user=u_new, country="France", city="Paris", province="Ile-de-France")

    u_abandoner = User.objects.create_user(username="shopper_temp", email="temp@buyer.com", password="password123")
    Profile.objects.create(user=u_abandoner, country="United States", city="New York", province="New York")

    # 6. Orders
    # Order 1 (VIP, Paid, 5 days ago, DESC10 coupon, Credit Card)
    ord_1 = Order.objects.create(
        user=u_vip,
        status=OrderStatus.PAID,
        payment_method=PaymentMethod.CREDIT_CARD,
        discount_code="DESC10",
        discount=Decimal("150.00"),
        shipping_cost=Decimal("0.00"),
        total=Decimal("1350.00"),
        ordered_date=now - timedelta(days=5),
        start_date=now - timedelta(days=5),
    )
    oi_1 = OrderItem.objects.create(
        order=ord_1,
        item=item_laptop,
        quantity=1,
        unit_price=Decimal("1500.00"),
        unit_cost=Decimal("900.00"),
        subtotal=Decimal("1500.00"),
    )
    ord_1.items.add(oi_1)

    # Order 2 (VIP, Paid, 2 days ago, Transfer)
    ord_2 = Order.objects.create(
        user=u_vip,
        status=OrderStatus.PAID,
        payment_method=PaymentMethod.TRANSFER,
        shipping_cost=Decimal("0.00"),
        total=Decimal("800.00"),
        ordered_date=now - timedelta(days=2),
        start_date=now - timedelta(days=2),
    )
    oi_2 = OrderItem.objects.create(
        order=ord_2,
        item=item_headphones,
        quantity=2,
        unit_price=Decimal("400.00"),
        unit_cost=Decimal("240.00"),
        subtotal=Decimal("800.00"),
    )
    ord_2.items.add(oi_2)

    # Order 3 (Loyal, Paid, 12 days ago, OFF500 coupon, Credit Card)
    ord_3 = Order.objects.create(
        user=u_loyal,
        status=OrderStatus.PAID,
        payment_method=PaymentMethod.CREDIT_CARD,
        discount_code="OFF500",
        discount=Decimal("500.00"),
        shipping_cost=Decimal("25.00"),
        total=Decimal("1025.00"),
        ordered_date=now - timedelta(days=12),
        start_date=now - timedelta(days=12),
    )
    oi_3 = OrderItem.objects.create(
        order=ord_3,
        item=item_laptop,
        quantity=1,
        unit_price=Decimal("1500.00"),
        unit_cost=Decimal("900.00"),
        subtotal=Decimal("1500.00"),
    )
    ord_3.items.add(oi_3)

    # Order 4 (New, Paid, 1 day ago, Credit Card)
    ord_4 = Order.objects.create(
        user=u_new,
        status=OrderStatus.PAID,
        payment_method=PaymentMethod.CREDIT_CARD,
        shipping_cost=Decimal("25.00"),
        total=Decimal("205.00"),
        ordered_date=now - timedelta(days=1),
        start_date=now - timedelta(days=1),
    )
    oi_4 = OrderItem.objects.create(
        order=ord_4,
        item=item_keyboard,
        quantity=1,
        unit_price=Decimal("180.00"),
        unit_cost=Decimal("110.00"),
        subtotal=Decimal("180.00"),
    )
    ord_4.items.add(oi_4)

    # Order 5 (Abandoned Cart - PENDING)
    ord_5 = Order.objects.create(
        user=u_abandoner,
        status=OrderStatus.PENDING,
        total=Decimal("1500.00"),
        start_date=now - timedelta(days=3),
    )
    oi_5 = OrderItem.objects.create(
        order=ord_5,
        item=item_laptop,
        quantity=1,
        unit_price=Decimal("1500.00"),
        unit_cost=Decimal("900.00"),
        subtotal=Decimal("1500.00"),
    )
    ord_5.items.add(oi_5)

    # 7. Reviews
    Comments.objects.create(
        user=u_vip,
        item=item_laptop,
        rating=5,
        body="Outstanding gaming laptop! Incredible refresh rate and build quality.",
        likes=12,
    )
    Comments.objects.create(
        user=u_loyal,
        item=item_laptop,
        rating=4,
        body="Very fast computer, but the fans can get a bit loud under load.",
        likes=3,
    )
    Comments.objects.create(
        user=u_new,
        item=item_headphones,
        rating=1,
        body="Disappointed with battery life. Expected much better noise cancellation.",
        likes=1,
    )

    return {
        'now': now,
        'items': {
            'laptop': item_laptop,
            'headphones': item_headphones,
            'mouse': item_mouse,
            'keyboard': item_keyboard,
            'inactive': item_inactive,
        },
        'users': {
            'vip': u_vip,
            'loyal': u_loyal,
            'new': u_new,
            'abandoner': u_abandoner,
        },
    }


@pytest.fixture
def catalog_nl_search_dataset(db):
    """
    Focused catalog fixture for Spanish natural-language synonym search and
    summer fashion semantic intent tests. Includes an expensive Electronics item
    so tests can verify unrelated categories are excluded.
    """
    cat_books = Category.objects.create(name="Books")
    cat_clothing = Category.objects.create(name="Clothing_Shoes_and_Jewelry")
    cat_fashion = Category.objects.create(name="Amazon_Fashion")
    cat_electronics = Category.objects.create(name="Electronics")

    brand_penguin = Brand.objects.create(name="Penguin Classics")
    brand_nike = Brand.objects.create(name="Nike")
    brand_asus = Brand.objects.create(name="Asus ROG")

    supplier = Supplier.objects.create(name="US Express Supply", country="United States")

    book_cheap = Item.objects.create(
        title="Python Data Science Handbook",
        description="Essential tools for working with data and machine learning",
        price=Decimal("25.00"),
        cost=Decimal("12.00"),
        stock=50,
        minimum_stock=10,
        category=cat_books,
        brand=brand_penguin,
        supplier=supplier,
        is_active=True,
    )
    book_mid = Item.objects.create(
        title="Django for Professionals",
        description="Production web development with Python and Django",
        price=Decimal("39.99"),
        cost=Decimal("18.00"),
        stock=30,
        minimum_stock=5,
        category=cat_books,
        brand=brand_penguin,
        supplier=supplier,
        is_active=True,
    )
    shirt = Item.objects.create(
        title="Casual Summer Linen Shirt",
        description="Lightweight comfortable cotton linen shirt for hot summer days",
        price=Decimal("45.00"),
        cost=Decimal("18.00"),
        stock=40,
        minimum_stock=10,
        category=cat_clothing,
        brand=brand_nike,
        supplier=supplier,
        is_active=True,
    )
    sneakers = Item.objects.create(
        title="Breathable Casual Summer Sneakers",
        description="Comfortable walking shoes with cushioned sole",
        price=Decimal("75.00"),
        cost=Decimal("35.00"),
        stock=20,
        minimum_stock=5,
        category=cat_fashion,
        brand=brand_nike,
        supplier=supplier,
        is_active=True,
    )
    laptop = Item.objects.create(
        title="ROG Zephyrus G14 Gaming Laptop",
        description="Ultra-slim high performance gaming laptop with Ryzen 9",
        price=Decimal("1800.00"),
        cost=Decimal("1100.00"),
        stock=8,
        minimum_stock=5,
        category=cat_electronics,
        brand=brand_asus,
        supplier=supplier,
        is_active=True,
    )

    return {
        'book_cheap': book_cheap,
        'book_mid': book_mid,
        'shirt': shirt,
        'sneakers': sneakers,
        'laptop': laptop,
    }


@pytest.fixture
def december_2025_categories_dataset(db):
    """
    Creates a calibrated multi-category dataset covering December 2025
    (2025-12-01 to 2025-12-31) plus out-of-period and unpaid noise orders to
    verify temporal filtering and exact Top 5 category rankings.

    Expected December 2025 Paid Revenue Ranking:
    1. Industrial_and_Scientific: $95,000.00
    2. Cell_Phones_and_Accessories: $78,500.00
    3. Electronics: $54,200.00
    4. Home_and_Kitchen: $36,800.00
    5. Automotive: $22,100.00
    6. Beauty_and_Personal_Care: $9,400.00 (excluded by limit=5)
    7. Sports_and_Outdoors: $4,500.00 (excluded by limit=5)
    """
    user = User.objects.create_user(username="dec_buyer", email="dec@example.com", password="password123")
    supplier = Supplier.objects.create(name="DecSupplyGlobal", country="United States")
    brand = Brand.objects.create(name="UniversalBrand")

    categories_config = [
        ("Industrial_and_Scientific", Decimal("95000.00"), Decimal("50000.00"), datetime(2025, 12, 5, 10, 0, 0, tzinfo=UTC)),
        ("Cell_Phones_and_Accessories", Decimal("78500.00"), Decimal("45000.00"), datetime(2025, 12, 12, 14, 0, 0, tzinfo=UTC)),
        ("Electronics", Decimal("54200.00"), Decimal("32000.00"), datetime(2025, 12, 18, 11, 30, 0, tzinfo=UTC)),
        ("Home_and_Kitchen", Decimal("36800.00"), Decimal("22000.00"), datetime(2025, 12, 22, 16, 15, 0, tzinfo=UTC)),
        ("Automotive", Decimal("22100.00"), Decimal("14000.00"), datetime(2025, 12, 28, 9, 45, 0, tzinfo=UTC)),
        ("Beauty_and_Personal_Care", Decimal("9400.00"), Decimal("5000.00"), datetime(2025, 12, 29, 12, 0, 0, tzinfo=UTC)),
        ("Sports_and_Outdoors", Decimal("4500.00"), Decimal("2500.00"), datetime(2025, 12, 30, 15, 0, 0, tzinfo=UTC)),
    ]

    created_items = {}
    for cat_name, rev, cost, order_dt in categories_config:
        cat_obj = Category.objects.create(name=cat_name)
        item_obj = Item.objects.create(
            title=f"Sample Item for {cat_name}",
            description=f"Product description for {cat_name}",
            price=rev,
            cost=cost,
            stock=100,
            minimum_stock=10,
            category=cat_obj,
            brand=brand,
            supplier=supplier,
            is_active=True,
        )
        created_items[cat_name] = item_obj

        order = Order.objects.create(
            user=user,
            status=OrderStatus.PAID,
            payment_method=PaymentMethod.CREDIT_CARD,
            shipping_cost=Decimal("0.00"),
            total=rev,
            ordered_date=order_dt,
            start_date=order_dt,
        )
        oi = OrderItem.objects.create(
            order=order,
            item=item_obj,
            quantity=1,
            unit_price=rev,
            unit_cost=cost,
            subtotal=rev,
        )
        order.items.add(oi)

    # Out-of-period noise: November 2025 -> Beauty ($150,000)
    dt_nov = datetime(2025, 11, 15, 12, 0, 0, tzinfo=UTC)
    ord_nov = Order.objects.create(
        user=user,
        status=OrderStatus.PAID,
        payment_method=PaymentMethod.CREDIT_CARD,
        shipping_cost=Decimal("0.00"),
        total=Decimal("150000.00"),
        ordered_date=dt_nov,
        start_date=dt_nov,
    )
    oi_nov = OrderItem.objects.create(
        order=ord_nov,
        item=created_items["Beauty_and_Personal_Care"],
        quantity=1,
        unit_price=Decimal("150000.00"),
        unit_cost=Decimal("80000.00"),
        subtotal=Decimal("150000.00"),
    )
    ord_nov.items.add(oi_nov)

    # Out-of-period noise: January 2026 -> Sports ($200,000)
    dt_jan = datetime(2026, 1, 10, 12, 0, 0, tzinfo=UTC)
    ord_jan = Order.objects.create(
        user=user,
        status=OrderStatus.PAID,
        payment_method=PaymentMethod.CREDIT_CARD,
        shipping_cost=Decimal("0.00"),
        total=Decimal("200000.00"),
        ordered_date=dt_jan,
        start_date=dt_jan,
    )
    oi_jan = OrderItem.objects.create(
        order=ord_jan,
        item=created_items["Sports_and_Outdoors"],
        quantity=1,
        unit_price=Decimal("200000.00"),
        unit_cost=Decimal("100000.00"),
        subtotal=Decimal("200000.00"),
    )
    ord_jan.items.add(oi_jan)

    # In-period unpaid noise: December 2025 (PENDING) -> Sports ($500,000)
    dt_pending = datetime(2025, 12, 20, 12, 0, 0, tzinfo=UTC)
    ord_pending = Order.objects.create(
        user=user,
        status=OrderStatus.PENDING,
        total=Decimal("500000.00"),
        ordered_date=dt_pending,
        start_date=dt_pending,
    )
    oi_pending = OrderItem.objects.create(
        order=ord_pending,
        item=created_items["Sports_and_Outdoors"],
        quantity=1,
        unit_price=Decimal("500000.00"),
        unit_cost=Decimal("250000.00"),
        subtotal=Decimal("500000.00"),
    )
    ord_pending.items.add(oi_pending)

    return created_items


# ==============================================================================
# 1. TRANSVERSAL SECURITY & HEADER AUTHENTICATION (NO DB FIXTURE REQUIRED)
# ==============================================================================

class TestDatabaseAIEndpointsSecurity:
    """
    Validates X-Internal-Secret enforcement and HTTP method restrictions across
    every route in apps.core.internal_urls.urlpatterns without requiring DB state.
    """

    def test_endpoints_map_matches_all_internal_urls(self):
        assert set(p.name for p in internal_urls.urlpatterns) == set(INTERNAL_ENDPOINT_METHODS)

    @pytest.mark.parametrize(
        'route_name,method',
        list(INTERNAL_ENDPOINT_METHODS.items()),
        ids=list(INTERNAL_ENDPOINT_METHODS.keys()),
    )
    def test_endpoint_rejects_missing_secret_header(self, client, route_name, method):
        """Requests without X-Internal-Secret must return 401 Unauthorized."""
        path = reverse(f'internal:{route_name}')
        if method == 'GET':
            response = client.get(path)
        else:
            response = client.post(path, data={}, content_type='application/json')
        assert response.status_code == 401, f"Failed at {path}: expected 401 got {response.status_code}"
        assert response.json().get('error') == 'Unauthorized'

    @pytest.mark.parametrize(
        'route_name,method',
        list(INTERNAL_ENDPOINT_METHODS.items()),
        ids=list(INTERNAL_ENDPOINT_METHODS.keys()),
    )
    def test_endpoint_rejects_invalid_secret_header(self, client, route_name, method):
        """Requests with forged/invalid X-Internal-Secret must return 401 Unauthorized."""
        path = reverse(f'internal:{route_name}')
        headers = {'HTTP_X_INTERNAL_SECRET': 'forged-invalid-secret-key'}
        if method == 'GET':
            response = client.get(path, **headers)
        else:
            response = client.post(path, data={}, content_type='application/json', **headers)
        assert response.status_code == 401, f"Failed at {path}: expected 401 got {response.status_code}"

    def test_non_allowed_methods_return_405(self, client, internal_headers):
        """GET-only endpoints reject POST (405) and POST-only endpoints reject GET (405)."""
        res_get_only = client.post('/api/v1/internal/analytics/query/', **internal_headers)
        assert res_get_only.status_code == 405

        res_post_only = client.get('/api/v1/internal/query/raw-read/', **internal_headers)
        assert res_post_only.status_code == 405


# ==============================================================================
# 2. MODULE 1: DYNAMIC AGGREGATION QUERY
# ==============================================================================

@pytest.mark.django_db
class TestModule1DynamicSalesQuery:
    """Validates GET /api/v1/internal/analytics/query/."""

    ENDPOINT = '/api/v1/internal/analytics/query/'

    def test_dynamic_query_grouped_by_category(self, client, internal_headers, ai_endpoints_dataset):
        response = client.get(f'{self.ENDPOINT}?group_by=category', **internal_headers)
        assert response.status_code == 200
        data = response.json()

        assert data['query_metadata']['group_by'] == 'category'
        assert data['summary'] == {
            'total_revenue': 3980.0,
            'total_orders': 4,
            'total_units': 5,
            'avg_order_value': 995.0,
            'total_gross_profit': 1590.0,
            'avg_gross_margin_pct': 39.95,
        }
        assert [(row['dimension'], row['revenue']) for row in data['data']] == [
            ('Laptops', 3000.0),
            ('Digital_Music', 800.0),
            ('Electronics', 180.0),
        ]

    def test_dynamic_query_grouped_by_brand_and_payment_method(
        self, client, internal_headers, ai_endpoints_dataset
    ):
        res_brand = client.get(f'{self.ENDPOINT}?group_by=brand', **internal_headers)
        assert res_brand.status_code == 200
        assert [(r['dimension'], r['revenue']) for r in res_brand.json()['data']] == [
            ('Asus ROG', 3000.0),
            ('Sony', 800.0),
            ('Apple', 180.0),
        ]

        res_pay = client.get(f'{self.ENDPOINT}?group_by=payment_method', **internal_headers)
        assert res_pay.status_code == 200
        assert [(r['dimension'], r['revenue']) for r in res_pay.json()['data']] == [
            ('CREDIT_CARD', 3180.0),
            ('TRANSFER', 800.0),
        ]

    def test_dynamic_query_date_range_filtering_and_metrics(
        self, client, internal_headers, ai_endpoints_dataset
    ):
        now = ai_endpoints_dataset['now']
        date_from = (now - timedelta(days=6)).strftime('%Y-%m-%d')
        date_to = (now - timedelta(days=4)).strftime('%Y-%m-%d')

        url = (
            f'{self.ENDPOINT}?date_from={date_from}&date_to={date_to}'
            f'&group_by=category&metrics=revenue,orders,margin'
        )
        response = client.get(url, **internal_headers)
        assert response.status_code == 200
        data = response.json()

        assert data['query_metadata']['date_from'] == date_from
        assert data['query_metadata']['date_to'] == date_to
        assert data['summary']['total_revenue'] == 1500.0
        assert data['summary']['total_orders'] == 1
        assert data['summary']['total_gross_profit'] == 600.0
        assert [r['dimension'] for r in data['data']] == ['Laptops']

    def test_dynamic_sales_query_service_date_filtering(self, ai_endpoints_dataset):
        """Direct service unit test verifying dynamic_sales_query_service with date ranges."""
        from apps.analytics.services import dynamic_sales_query_service

        now = ai_endpoints_dataset['now']
        date_from = (now - timedelta(days=6)).strftime('%Y-%m-%d')
        date_to = (now - timedelta(days=4)).strftime('%Y-%m-%d')

        result = dynamic_sales_query_service(date_from=date_from, date_to=date_to, group_by='category')
        assert result['query_metadata']['date_from'] == date_from
        assert result['query_metadata']['date_to'] == date_to
        assert result['summary']['total_revenue'] == 1500.0
        assert result['summary']['total_orders'] == 1
        assert len(result['data']) == 1
        assert result['data'][0]['dimension'] == 'Laptops'

    def test_dynamic_query_invalid_limit(self, client, internal_headers, ai_endpoints_dataset):
        response = client.get(f'{self.ENDPOINT}?limit=-5', **internal_headers)
        assert response.status_code == 400
        assert response.json().get('error') == 'Bad Request'

    def test_dynamic_query_revenue_reconciliation_with_discounts(
        self, client, internal_headers, ai_endpoints_dataset
    ):
        """
        Verify P1 #2 additive revenue_basis & revenue_reconciliation in /analytics/query/:
        ai_endpoints_dataset has $3,980 product subtotal, $650 discounts ($150 + $500),
        and $3,380 order total ($1,350 + $800 + $1,025 + $205).
        """
        response = client.get(f'{self.ENDPOINT}?group_by=category', **internal_headers)
        assert response.status_code == 200
        data = response.json()

        assert data['query_metadata']['revenue_basis'] == 'product_subtotal'
        assert data['revenue_reconciliation'] == {
            'revenue_basis': 'product_subtotal',
            'product_revenue': 3980.0,
            'order_revenue': 3380.0,
            'total_discounts': 650.0,
        }

    def test_dynamic_query_grouped_by_product_and_sort_by(
        self, client, internal_headers, ai_endpoints_dataset
    ):
        """
        Verify P1 #3 (hallazgo-D): group_by=product ranks products natively by revenue
        or units/profit without raw SQL fallback.
        Dataset paid items:
          - Laptop: 2 units, $3000 revenue, $1200 profit
          - Headphones: 2 units, $800 revenue, $320 profit
          - Keyboard: 1 unit, $180 revenue, $70 profit
        """
        # Add 2 more units of keyboard in a new paid order so keyboard leads by units (3 vs 2)
        u_new = ai_endpoints_dataset['users']['new']
        keyboard = ai_endpoints_dataset['items']['keyboard']
        now = ai_endpoints_dataset['now']
        extra_order = Order.objects.create(
            user=u_new,
            status=OrderStatus.PAID,
            payment_method=PaymentMethod.CREDIT_CARD,
            shipping_cost=Decimal("0.00"),
            total=Decimal("360.00"),
            ordered_date=now - timedelta(days=1),
            start_date=now - timedelta(days=1),
        )
        OrderItem.objects.create(
            order=extra_order,
            item=keyboard,
            quantity=2,
            unit_price=Decimal("180.00"),
            unit_cost=Decimal("110.00"),
            subtotal=Decimal("360.00"),
        )

        # Default sort by revenue
        res_rev = client.get(f'{self.ENDPOINT}?group_by=product&limit=5', **internal_headers)
        assert res_rev.status_code == 200
        data_rev = res_rev.json()
        assert data_rev['query_metadata']['group_by'] == 'product'
        assert data_rev['query_metadata']['sort_by'] == 'revenue'
        assert [(r['dimension'], r['revenue'], r['units_sold']) for r in data_rev['data']] == [
            ('ROG Strix G16 Gaming Laptop', 3000.0, 2),
            ('Sony WH-1000XM5 Wireless Headphones', 800.0, 2),
            ('Apple Magic Keyboard with Touch ID', 540.0, 3),
        ]
        assert data_rev['data'][0]['item_id'] == ai_endpoints_dataset['items']['laptop'].id
        assert data_rev['data'][0]['category'] == 'Laptops'
        assert data_rev['data'][0]['brand'] == 'Asus ROG'

        # Sort by units -> Keyboard (3 units) takes #1, tie between Laptop & Headphones broken by revenue
        res_units = client.get(
            f'{self.ENDPOINT}?group_by=product&sort_by=units&limit=5', **internal_headers
        )
        assert res_units.status_code == 200
        data_units = res_units.json()
        assert data_units['query_metadata']['sort_by'] == 'units'
        assert [(r['dimension'], r['units_sold']) for r in data_units['data']] == [
            ('Apple Magic Keyboard with Touch ID', 3),
            ('ROG Strix G16 Gaming Laptop', 2),
            ('Sony WH-1000XM5 Wireless Headphones', 2),
        ]

        # Invalid sort_by -> 400 Bad Request
        res_bad = client.get(
            f'{self.ENDPOINT}?group_by=product&sort_by=invalid_metric', **internal_headers
        )
        assert res_bad.status_code == 400
        assert res_bad.json().get('error') == 'Bad Request'


# ==============================================================================
# 3. MODULE 2.1: INVENTORY HEALTH
# ==============================================================================

@pytest.mark.django_db
class TestModule2InventoryHealth:
    """Validates GET /api/v1/internal/inventory/health/."""

    ENDPOINT = '/api/v1/internal/inventory/health/'

    def test_inventory_health_metrics_and_valuation(self, client, internal_headers, ai_endpoints_dataset):
        response = client.get(self.ENDPOINT, **internal_headers)
        assert response.status_code == 200
        data = response.json()

        assert data['metrics'] == {
            'total_active_skus': 4,
            'out_of_stock_count': 1,
            'low_stock_count': 1,
            'healthy_stock_count': 2,
            'stockout_rate_pct': 25.0,
        }

        valuation = data['inventory_valuation']
        assert valuation['total_cost_value'] == 16730.0
        assert valuation['total_retail_value'] == 27800.0
        assert valuation['projected_profit_potential'] == 11070.0
        assert valuation['potential_margin_pct'] == 39.82

        critical_items = data['critical_items']
        assert len(critical_items) == 2
        by_status = {item['stock_status']: item for item in critical_items}
        assert set(by_status) == {'OUT_OF_STOCK', 'CRITICAL'}
        assert by_status['OUT_OF_STOCK']['stock'] == 0
        assert by_status['OUT_OF_STOCK']['estimated_days_to_stockout'] == 0.0
        assert by_status['CRITICAL']['stock'] == 2


# ==============================================================================
# 4. MODULE 2.2: MARGINS & PROFITABILITY
# ==============================================================================

@pytest.mark.django_db
class TestModule2MarginsProfitability:
    """Validates GET /api/v1/internal/analytics/margins/."""

    ENDPOINT = '/api/v1/internal/analytics/margins/'

    def test_margins_by_product_and_sorting(self, client, internal_headers, ai_endpoints_dataset):
        response = client.get(f'{self.ENDPOINT}?dimension=product&order_by=profit_desc', **internal_headers)
        assert response.status_code == 200
        data = response.json()

        assert data['dimension'] == 'product'
        assert data['order_by'] == 'profit_desc'
        assert data['overall_margin'] == {
            'total_revenue': 3980.0,
            'total_cost': 2390.0,
            'total_gross_profit': 1590.0,
            'overall_margin_pct': 39.95,
        }
        assert [(r['title'], r['gross_profit']) for r in data['results']] == [
            ('ROG Strix G16 Gaming Laptop', 1200.0),
            ('Sony WH-1000XM5 Wireless Headphones', 320.0),
            ('Apple Magic Keyboard with Touch ID', 70.0),
        ]

    def test_margins_by_category_and_brand(self, client, internal_headers, ai_endpoints_dataset):
        res_cat = client.get(f'{self.ENDPOINT}?dimension=category&order_by=revenue_desc', **internal_headers)
        assert res_cat.status_code == 200
        assert [r['category'] for r in res_cat.json()['results']] == [
            'Laptops',
            'Digital_Music',
            'Electronics',
        ]

        res_brand = client.get(f'{self.ENDPOINT}?dimension=brand&order_by=revenue_desc', **internal_headers)
        assert res_brand.status_code == 200
        assert [r['brand'] for r in res_brand.json()['results']] == [
            'Asus ROG',
            'Sony',
            'Apple',
        ]

    def test_margins_endpoint_with_date_range(self, client, internal_headers, ai_endpoints_dataset):
        """GET /api/v1/internal/analytics/margins/ filters accurately by date_from and date_to."""
        now = ai_endpoints_dataset['now']
        date_from = (now - timedelta(days=6)).strftime('%Y-%m-%d')
        date_to = (now - timedelta(days=4)).strftime('%Y-%m-%d')

        # Matches only ord_1 (laptop, 5 days ago)
        url = f'{self.ENDPOINT}?dimension=product&date_from={date_from}&date_to={date_to}'
        response = client.get(url, **internal_headers)
        assert response.status_code == 200
        data = response.json()
        assert data['date_from'] == date_from
        assert data['date_to'] == date_to
        assert data['overall_margin'] == {
            'total_revenue': 1500.0,
            'total_cost': 900.0,
            'total_gross_profit': 600.0,
            'overall_margin_pct': 40.0,
        }
        assert len(data['results']) == 1
        assert data['results'][0]['title'] == 'ROG Strix G16 Gaming Laptop'

        # Empty date range
        url_empty = f'{self.ENDPOINT}?dimension=category&date_from=2020-01-01&date_to=2020-01-31'
        response_empty = client.get(url_empty, **internal_headers)
        assert response_empty.status_code == 200
        data_empty = response_empty.json()
        assert data_empty['date_from'] == '2020-01-01'
        assert data_empty['date_to'] == '2020-01-31'
        assert data_empty['overall_margin']['total_revenue'] == 0.0
        assert data_empty['results'] == []

    def test_margins_service_direct_date_filtering(self, ai_endpoints_dataset):
        """Direct service unit test verifying calculate_margins_service with category and date ranges."""
        from apps.analytics.services import calculate_margins_service

        now = ai_endpoints_dataset['now']
        date_from = (now - timedelta(days=13)).strftime('%Y-%m-%d')
        date_to = (now - timedelta(days=11)).strftime('%Y-%m-%d')

        # Matches only ord_3 (laptop, 12 days ago)
        result = calculate_margins_service(dimension='category', date_from=date_from, date_to=date_to)
        assert result['date_from'] == date_from
        assert result['date_to'] == date_to
        assert result['overall_margin']['total_revenue'] == 1500.0
        assert len(result['results']) == 1
        assert result['results'][0]['category'] == 'Laptops'

    def test_margins_units_sorting_and_sort_by_alias(
        self, client, internal_headers, ai_endpoints_dataset
    ):
        """
        Verify P1 #3 (hallazgo-D) and P1 #2 revenue_basis on /analytics/margins/:
        supports order_by=units_desc|units_asc and shorthand sort_by=units|revenue.
        """
        u_new = ai_endpoints_dataset['users']['new']
        keyboard = ai_endpoints_dataset['items']['keyboard']
        now = ai_endpoints_dataset['now']
        extra_order = Order.objects.create(
            user=u_new,
            status=OrderStatus.PAID,
            payment_method=PaymentMethod.CREDIT_CARD,
            shipping_cost=Decimal("0.00"),
            total=Decimal("540.00"),
            ordered_date=now - timedelta(days=1),
            start_date=now - timedelta(days=1),
        )
        OrderItem.objects.create(
            order=extra_order,
            item=keyboard,
            quantity=3,
            unit_price=Decimal("180.00"),
            unit_cost=Decimal("110.00"),
            subtotal=Decimal("540.00"),
        )

        # sort_by=units shorthand maps to units_desc
        res_units = client.get(
            f'{self.ENDPOINT}?dimension=product&sort_by=units', **internal_headers
        )
        assert res_units.status_code == 200
        data_units = res_units.json()
        assert data_units['order_by'] == 'units_desc'
        assert data_units['revenue_basis'] == 'product_subtotal'
        assert [(r['title'], r['units_sold']) for r in data_units['results']] == [
            ('Apple Magic Keyboard with Touch ID', 4),
            ('ROG Strix G16 Gaming Laptop', 2),
            ('Sony WH-1000XM5 Wireless Headphones', 2),
        ]

        # Explicit order_by=units_asc
        res_asc = client.get(
            f'{self.ENDPOINT}?dimension=product&order_by=units_asc', **internal_headers
        )
        assert res_asc.status_code == 200
        assert res_asc.json()['results'][-1]['title'] == 'Apple Magic Keyboard with Touch ID'

        # Invalid sort_by -> 400
        res_bad = client.get(
            f'{self.ENDPOINT}?dimension=product&sort_by=bogus', **internal_headers
        )
        assert res_bad.status_code == 400
        assert res_bad.json().get('error') == 'Bad Request'


# ==============================================================================
# 5. MODULE 3: FUNNEL & CART METRICS
# ==============================================================================

@pytest.mark.django_db
class TestModule3FunnelAndPromotions:
    """Validates GET /api/v1/internal/analytics/funnel/."""

    ENDPOINT = '/api/v1/internal/analytics/funnel/'

    def test_funnel_and_cart_abandonment(self, client, internal_headers, ai_endpoints_dataset):
        response = client.get(f'{self.ENDPOINT}?period=all_time', **internal_headers)
        assert response.status_code == 200
        data = response.json()

        assert data['funnel_metrics'] == {
            'total_orders': 5,
            'completed_orders': 4,
            'pending_orders': 1,
            'canceled_orders': 0,
            'cart_abandonment_rate_pct': 20.0,
            'conversion_rate_pct': 80.0,
            'cancellation_rate_pct': 0.0,
            'completed_revenue': 3380.0,
            'avg_order_value': 845.0,
        }

        abandoned = data['abandoned_products_ranking']
        assert len(abandoned) == 1
        assert abandoned[0]['title'] == 'ROG Strix G16 Gaming Laptop'
        assert abandoned[0]['abandoned_carts_count'] == 1
        assert abandoned[0]['potential_lost_revenue'] == 1500.0

        coupons = {c['discount_code']: c for c in data['coupon_effectiveness']}
        assert set(coupons) == {'DESC10', 'OFF500'}
        assert coupons['DESC10']['total_discount_amount'] == 150.0
        assert coupons['OFF500']['total_discount_amount'] == 500.0

        payments = {p['payment_method']: p for p in data['payment_methods_breakdown']}
        assert set(payments) == {'CREDIT_CARD', 'TRANSFER'}
        assert payments['CREDIT_CARD']['orders_count'] == 3
        assert payments['TRANSFER']['orders_count'] == 1


# ==============================================================================
# 6. MODULE 4: REVIEWS SUMMARY
# ==============================================================================

@pytest.mark.django_db
class TestModule4ReviewsSummary:
    """Validates GET /api/v1/internal/catalog/reviews-summary/."""

    ENDPOINT = '/api/v1/internal/catalog/reviews-summary/'

    def test_reviews_summary_distribution_and_sentiments(
        self, client, internal_headers, ai_endpoints_dataset
    ):
        response = client.get(self.ENDPOINT, **internal_headers)
        assert response.status_code == 200
        data = response.json()

        summary = data['summary']
        assert summary['total_reviews'] == 3
        assert summary['average_rating'] == 3.33
        assert summary['rating_distribution']['5_stars'] == 1
        assert summary['rating_distribution']['4_stars'] == 1
        assert summary['rating_distribution']['3_stars'] == 0
        assert summary['rating_distribution']['2_stars'] == 0
        assert summary['rating_distribution']['1_star'] == 1

        positives = data['recent_positive_feedback']
        assert len(positives) == 2
        assert all(p['rating'] >= 4 for p in positives)

        negatives = data['recent_negative_feedback']
        assert len(negatives) == 1
        assert negatives[0]['rating'] == 1
        assert 'battery life' in negatives[0]['body']

    def test_reviews_filter_by_item(self, client, internal_headers, ai_endpoints_dataset):
        laptop_id = ai_endpoints_dataset['items']['laptop'].id
        response = client.get(f'{self.ENDPOINT}?item_id={laptop_id}', **internal_headers)
        assert response.status_code == 200
        data = response.json()
        assert data['summary']['total_reviews'] == 2
        assert data['summary']['average_rating'] == 4.5

    def test_reviews_filter_by_max_rating(self, client, internal_headers, ai_endpoints_dataset):
        response = client.get(f'{self.ENDPOINT}?max_rating=2', **internal_headers)
        assert response.status_code == 200
        data = response.json()

        reviews = data['reviews']
        assert len(reviews) == 1
        assert reviews[0]['rating'] == 1
        assert 'battery life' in reviews[0]['body']
        assert len(data['recent_negative_feedback']) == 1


# ==============================================================================
# 7. MODULE 5: CUSTOMER INSIGHTS & RFM
# ==============================================================================

@pytest.mark.django_db
class TestModule5CustomerInsights:
    """Validates GET /api/v1/internal/customers/insights/."""

    ENDPOINT = '/api/v1/internal/customers/insights/'

    def test_customer_rfm_segmentation_and_geography(
        self, client, internal_headers, ai_endpoints_dataset
    ):
        response = client.get(self.ENDPOINT, **internal_headers)
        assert response.status_code == 200
        data = response.json()

        assert data['summary'] == {
            'total_customers': 3,
            'repeat_customer_rate_pct': 33.33,
            'avg_customer_ltv': 1126.67,
            'segment_counts': {
                'champions_vip': 0,
                'loyal_customers': 1,
                'new_customers': 2,
                'at_risk': 0,
                'one_time_buyers': 0,
            },
        }

        countries = [c['country'] for c in data['geographic_distribution']['by_country']]
        assert countries == ['United States', 'Spain', 'France']

        top = data['top_customers']
        assert [(c['username'], c['total_spend'], c['segment']) for c in top] == [
            ('alex_vip', 2150.0, 'Loyal Customer'),
            ('carlos_buyer', 1025.0, 'New Customer'),
            ('sophie_new', 205.0, 'New Customer'),
        ]


# ==============================================================================
# 8. MODULE 6: SEMANTIC & NATURAL-LANGUAGE SEARCH
# ==============================================================================

@pytest.mark.django_db
class TestModule6SemanticAndNLSearch:
    """Validates semantic-search and natural-language synonym catalog search."""

    SEMANTIC_ENDPOINT = '/api/v1/internal/catalog/semantic-search/'
    SEARCH_ENDPOINT = '/api/v1/internal/catalog/search/'

    def test_semantic_intent_search_gaming(self, client, internal_headers, ai_endpoints_dataset):
        payload = {'query_text': 'busco una computadora gamer potente', 'limit': 5}
        response = client.post(
            self.SEMANTIC_ENDPOINT,
            data=json.dumps(payload),
            content_type='application/json',
            **internal_headers,
        )
        assert response.status_code == 200
        data = response.json()

        assert 'gaming' in data['intents_detected']
        assert data['total_found'] >= 1
        assert any('ROG Strix' in i['title'] for i in data['items'])
        assert data['items'][0]['relevance_score'] > 0

    def test_semantic_intent_search_music_and_audio(self, client, internal_headers, ai_endpoints_dataset):
        payload = {'query_text': 'auriculares para escuchar musica', 'limit': 5}
        response = client.post(
            self.SEMANTIC_ENDPOINT,
            data=json.dumps(payload),
            content_type='application/json',
            **internal_headers,
        )
        assert response.status_code == 200
        data = response.json()

        assert 'audio_music' in data['intents_detected']
        assert any('WH-1000XM5' in i['title'] for i in data['items'])

    def test_semantic_intent_search_summer_fashion(
        self, client, internal_headers, catalog_nl_search_dataset
    ):
        payload = {'query_text': 'atuendo casual comodo para verano', 'limit': 10}
        response = client.post(
            self.SEMANTIC_ENDPOINT,
            data=json.dumps(payload),
            content_type='application/json',
            **internal_headers,
        )
        assert response.status_code == 200
        data = response.json()

        assert 'fashion_clothing' in data['intents_detected']
        titles = [i['title'] for i in data['items']]
        assert 'Casual Summer Linen Shirt' in titles
        assert 'Breathable Casual Summer Sneakers' in titles
        assert data['items'][0]['relevance_score'] > 0

    def test_inactive_products_excluded_from_semantic_search(
        self, client, internal_headers, ai_endpoints_dataset
    ):
        inactive_id = ai_endpoints_dataset['items']['inactive'].id
        payload = {'query_text': 'Discontinued Legacy Audio Cable'}
        response = client.post(
            self.SEMANTIC_ENDPOINT,
            data=json.dumps(payload),
            content_type='application/json',
            **internal_headers,
        )
        assert response.status_code == 200
        item_ids = [item['id'] for item in response.json()['items']]
        assert inactive_id not in item_ids

    def test_nl_search_cheap_book_excludes_unrelated_expensive_items(
        self, client, internal_headers, catalog_nl_search_dataset
    ):
        response = client.get(f'{self.SEARCH_ENDPOINT}?q=dime+un+libro+barato', **internal_headers)
        assert response.status_code == 200
        data = response.json()

        assert data['mapped_category'] == 'Books'
        assert data['price_intent'] == 'asc'
        assert data['total_found'] == 2

        items = data['items']
        assert [(i['title'], i['price']) for i in items] == [
            ('Python Data Science Handbook', 25.0),
            ('Django for Professionals', 39.99),
        ]
        # Ensure unrelated expensive Electronics item is excluded.
        assert catalog_nl_search_dataset['laptop'].id not in [i['id'] for i in items]


# ==============================================================================
# 9. MODULE 7: READ-ONLY SQL SANDBOX
# ==============================================================================

@pytest.mark.django_db
class TestModule7SQLSandbox:
    """Validates POST /api/v1/internal/query/raw-read/."""

    ENDPOINT = '/api/v1/internal/query/raw-read/'

    def test_valid_select_query_executes_successfully(
        self, client, internal_headers, ai_endpoints_dataset
    ):
        payload = {'query': 'SELECT id, title, price, stock FROM product_item WHERE is_active = 1 ORDER BY price DESC;'}
        response = client.post(
            self.ENDPOINT,
            data=json.dumps(payload),
            content_type='application/json',
            **internal_headers,
        )
        assert response.status_code == 200
        data = response.json()

        assert data['status'] == 'success'
        assert data['columns'] == ['id', 'title', 'price', 'stock']
        assert data['row_count'] == 4
        assert data['execution_time_ms'] >= 0.0

    def test_group_by_orders_by_status_query(self, client, internal_headers, ai_endpoints_dataset):
        payload = {'query': 'SELECT status, count(*) as count FROM product_order GROUP BY status'}
        response = client.post(
            self.ENDPOINT,
            data=json.dumps(payload),
            content_type='application/json',
            **internal_headers,
        )
        assert response.status_code == 200
        data = response.json()

        assert data['status'] == 'success'
        assert data['columns'] == ['status', 'count']
        assert data['row_count'] == 2
        assert {row['status']: row['count'] for row in data['rows']} == {'PAID': 4, 'PENDING': 1}

    def test_sql_injection_mutations_blocked(self, client, internal_headers, ai_endpoints_dataset):
        malicious_queries = [
            "DROP TABLE product_item;",
            "DELETE FROM product_item WHERE id = 1;",
            "INSERT INTO product_item (title, price) VALUES ('Hacked', 999);",
            "UPDATE product_item SET price = 0;",
            "ALTER TABLE product_item ADD COLUMN pwned text;",
            "TRUNCATE TABLE product_item;",
            "SELECT 1; DROP TABLE product_item;",
        ]

        for query in malicious_queries:
            response = client.post(
                self.ENDPOINT,
                data=json.dumps({'query': query}),
                content_type='application/json',
                **internal_headers,
            )
            assert response.status_code == 400, f"Dangerous query was not blocked: {query}"
            assert response.json().get('error') in ('Forbidden SQL Keyword', 'Bad Request')

    @pytest.mark.parametrize(
        'query',
        [
            'WITH d AS (DELETE FROM product_item RETURNING *) SELECT * FROM d',
            'WITH u AS (UPDATE product_item SET price = 0 RETURNING *) SELECT * FROM u',
            'SELECT * FROM product_item FOR UPDATE',
        ],
        ids=['cte_delete', 'cte_update', 'select_for_update'],
    )
    def test_forbidden_sql_keyword_step_blocks_select_and_with_mutations(
        self, client, internal_headers, ai_endpoints_dataset, query
    ):
        """
        Queries starting with SELECT/WITH and containing no internal semicolon
        bypass Steps 2 and 3 in execute_safe_sql_sandbox() and must be rejected
        specifically by Step 4 (FORBIDDEN_SQL_KEYWORDS).
        """
        response = client.post(
            self.ENDPOINT,
            data=json.dumps({'query': query}),
            content_type='application/json',
            **internal_headers,
        )
        assert response.status_code == 400
        assert response.json().get('error') == 'Forbidden SQL Keyword'

    def test_sensitive_tables_blocked(self, client, internal_headers, ai_endpoints_dataset):
        response = client.post(
            self.ENDPOINT,
            data=json.dumps({'query': 'SELECT * FROM django_session;'}),
            content_type='application/json',
            **internal_headers,
        )
        assert response.status_code == 400
        assert response.json().get('error') == 'Forbidden Table Access'

    def test_auth_user_table_blocked(self, client, internal_headers, ai_endpoints_dataset):
        """FORBIDDEN_TABLE_PATTERNS must block auth_user (password hashes)."""
        response = client.post(
            self.ENDPOINT,
            data=json.dumps({'query': 'SELECT username, password FROM auth_user;'}),
            content_type='application/json',
            **internal_headers,
        )
        assert response.status_code == 400
        assert response.json().get('error') == 'Forbidden Table Access'

    def test_auth_user_related_tables_blocked(self, client, internal_headers, ai_endpoints_dataset):
        """Companion tables that expose user identity/permissions must be blocked too."""
        for query in (
            'SELECT * FROM auth_user_groups;',
            'SELECT * FROM auth_user_user_permissions;',
            'SELECT * FROM django_admin_log;',
        ):
            response = client.post(
                self.ENDPOINT,
                data=json.dumps({'query': query}),
                content_type='application/json',
                **internal_headers,
            )
            assert response.status_code == 400, f"Query was not blocked: {query}"
            assert response.json().get('error') == 'Forbidden Table Access'

    def test_empty_sql_query_rejected(self, client, internal_headers):
        response = client.post(
            self.ENDPOINT,
            data=json.dumps({'query': '   '}),
            content_type='application/json',
            **internal_headers,
        )
        assert response.status_code == 400
        assert response.json().get('error') == 'Bad Request'

    def test_cte_with_query_allowed(self, client, internal_headers, ai_endpoints_dataset):
        payload = {
            'query': 'WITH items_cte AS (SELECT id, title, price FROM product_item) SELECT * FROM items_cte LIMIT 10;'
        }
        response = client.post(
            self.ENDPOINT,
            data=json.dumps(payload),
            content_type='application/json',
            **internal_headers,
        )
        assert response.status_code == 200
        data = response.json()
        assert data['status'] == 'success'
        assert len(data['rows']) == 5


# ==============================================================================
# 10. AUDITED DECEMBER 2025 TOP 5 CATEGORY RANKING
# ==============================================================================

@pytest.mark.django_db
class TestDecember2025CategoryRanking:
    """
    Validates audited December 2025 Top 5 category rankings across dynamic sales
    query and margin calculation internal endpoints and services.
    """

    EXPECTED_TOP_5_CATEGORIES = [
        'Industrial_and_Scientific',
        'Cell_Phones_and_Accessories',
        'Electronics',
        'Home_and_Kitchen',
        'Automotive',
    ]

    EXPECTED_REVENUES = [
        95000.0,
        78500.0,
        54200.0,
        36800.0,
        22100.0,
    ]

    def test_dynamic_sales_query_endpoint_december_2025_top_5_categories(
        self, client, internal_headers, december_2025_categories_dataset
    ):
        url = '/api/v1/internal/analytics/query/?date_from=2025-12-01&date_to=2025-12-31&group_by=category&limit=5'
        response = client.get(url, **internal_headers)
        assert response.status_code == 200
        data = response.json()

        assert data['query_metadata']['date_from'] == '2025-12-01'
        assert data['query_metadata']['date_to'] == '2025-12-31'
        assert data['query_metadata']['group_by'] == 'category'
        assert data['query_metadata']['limit'] == 5

        rows = data['data']
        assert len(rows) == 5
        returned_categories = [r['dimension'] for r in rows]
        assert returned_categories == self.EXPECTED_TOP_5_CATEGORIES
        assert [r['revenue'] for r in rows] == self.EXPECTED_REVENUES

        # Total December 2025 paid revenue across all 7 categories = 300,500.0
        assert data['summary']['total_revenue'] == 300500.0
        assert data['summary']['total_orders'] == 7
        assert 'Beauty_and_Personal_Care' not in returned_categories
        assert 'Sports_and_Outdoors' not in returned_categories

    def test_margins_endpoint_december_2025_top_5_categories(
        self, client, internal_headers, december_2025_categories_dataset
    ):
        url = (
            '/api/v1/internal/analytics/margins/?dimension=category'
            '&date_from=2025-12-01&date_to=2025-12-31&order_by=revenue_desc&limit=5'
        )
        response = client.get(url, **internal_headers)
        assert response.status_code == 200
        data = response.json()

        assert data['dimension'] == 'category'
        assert data['order_by'] == 'revenue_desc'
        assert data['date_from'] == '2025-12-01'
        assert data['date_to'] == '2025-12-31'
        assert data['limit'] == 5

        results = data['results']
        assert len(results) == 5
        assert [r['category'] for r in results] == self.EXPECTED_TOP_5_CATEGORIES
        assert [r['revenue'] for r in results] == self.EXPECTED_REVENUES

    def test_services_direct_december_2025_filtering(self, december_2025_categories_dataset):
        from apps.analytics.services import calculate_margins_service, dynamic_sales_query_service

        query_res = dynamic_sales_query_service(
            date_from='2025-12-01',
            date_to='2025-12-31',
            group_by='category',
            limit=5,
        )
        assert [r['dimension'] for r in query_res['data']] == self.EXPECTED_TOP_5_CATEGORIES

        margin_res = calculate_margins_service(
            dimension='category',
            order_by='revenue_desc',
            date_from='2025-12-01',
            date_to='2025-12-31',
            limit=5,
        )
        assert [r['category'] for r in margin_res['results']] == self.EXPECTED_TOP_5_CATEGORIES


# ==============================================================================
# 11. DEDICATED READ-ONLY SANDBOX CONNECTION
# ==============================================================================

class _TrackingConnections:
    """Thin wrapper around django.db.connections that records accessed aliases."""

    def __init__(self, real_connections):
        self._real = real_connections
        self.accessed_aliases = []

    def __getitem__(self, alias):
        self.accessed_aliases.append(alias)
        return self._real[alias]


@pytest.mark.django_db
class TestSandboxDatabaseAlias:
    """
    Validates get_sandbox_db_alias() and that execute_safe_sql_sandbox()
    connects through the returned alias ('chatbot_readonly' when configured,
    'default' otherwise).
    """

    def test_alias_is_default_when_chatbot_readonly_not_configured(self):
        from apps.core.services.sql_sandbox_service import get_sandbox_db_alias

        assert 'chatbot_readonly' not in settings.DATABASES
        assert get_sandbox_db_alias() == 'default'

    def test_alias_is_chatbot_readonly_when_configured(self, monkeypatch):
        from apps.core.services.sql_sandbox_service import get_sandbox_db_alias

        monkeypatch.setitem(
            settings.DATABASES,
            'chatbot_readonly',
            {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'},
        )
        assert get_sandbox_db_alias() == 'chatbot_readonly'

    def test_execute_safe_sql_sandbox_uses_default_alias_when_not_configured(self, monkeypatch):
        from django.db import connections as real_connections

        import apps.core.services.sql_sandbox_service as sandbox_module

        tracker = _TrackingConnections(real_connections)
        monkeypatch.setattr(sandbox_module, 'connections', tracker)

        result, status_code = sandbox_module.execute_safe_sql_sandbox("SELECT 1 AS n")

        assert status_code == 200
        assert tracker.accessed_aliases == ['default']

    def test_execute_safe_sql_sandbox_delegates_alias_choice_to_get_sandbox_db_alias(self, monkeypatch):
        from django.db import connections as real_connections

        import apps.core.services.sql_sandbox_service as sandbox_module

        real_get_alias = sandbox_module.get_sandbox_db_alias
        expected_alias = real_get_alias()
        alias_calls = []

        def _spy_get_alias():
            value = real_get_alias()
            alias_calls.append(value)
            return value

        monkeypatch.setattr(sandbox_module, 'get_sandbox_db_alias', _spy_get_alias)
        tracker = _TrackingConnections(real_connections)
        monkeypatch.setattr(sandbox_module, 'connections', tracker)

        result, status_code = sandbox_module.execute_safe_sql_sandbox("SELECT 1 AS n")

        assert status_code == 200, result
        assert alias_calls == [expected_alias]
        assert tracker.accessed_aliases == [expected_alias]


# ==============================================================================
# 12. SANDBOX TIMEOUT MUST RUN IN A SINGLE TRANSACTION
# ==============================================================================

@pytest.mark.django_db
class TestSandboxAtomicTransaction:
    """
    Verifies that sandboxed queries execute inside a single transaction.atomic()
    block (so `SET LOCAL statement_timeout` applies to the query on PostgreSQL)
    and that failures roll back the savepoint cleanly.
    """

    def test_query_runs_inside_a_savepoint_of_the_sandbox_alias(self):
        from django.db import connections
        from django.test.utils import CaptureQueriesContext

        from apps.core.services.sql_sandbox_service import execute_safe_sql_sandbox, get_sandbox_db_alias

        conn = connections[get_sandbox_db_alias()]
        with CaptureQueriesContext(conn) as ctx:
            result, status_code = execute_safe_sql_sandbox("SELECT 1 AS n")

        assert status_code == 200
        sqls = [q['sql'].upper() for q in ctx.captured_queries]
        assert any('SAVEPOINT' in sql for sql in sqls), sqls
        assert any('SELECT 1 AS N' in sql for sql in sqls), sqls

    def test_atomic_block_rolls_back_savepoint_on_query_failure(self):
        from apps.core.services.sql_sandbox_service import execute_safe_sql_sandbox

        result, status_code = execute_safe_sql_sandbox("SELECT * FROM this_table_does_not_exist")
        assert status_code == 400
        assert result['error'] == 'Database Query Error'
