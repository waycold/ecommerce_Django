"""
tests/test_frontend_reforms.py

Comprehensive test suite validating:
1. In-place profile address confirmation and submission guard on CheckoutView.
2. Mandatory star rating selection (1-5) and comment body retention on validation failure.
3. Conditional 'Remove from Cart' button visibility based on active order membership.
4. Forecast service partial ongoing month (MTD) detection, proration, and regression slope protection.
"""

from decimal import Decimal
import calendar
import pytest
from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from apps.catalog.models import Item, Comments, Category
from apps.orders.models import Order, OrderItem, OrderStatus, Profile, PaymentMethod
from apps.analytics.services.forecast_service import get_forecast_data


@pytest.fixture
def test_user(db):
    user = User.objects.create_user(
        username="buyer_test",
        email="buyer@example.com",
        password="TestPassword123!",
    )
    Profile.objects.get_or_create(user=user)
    return user


@pytest.fixture
def product_item(db):
    cat = Category.objects.create(name="Shoes")
    return Item.objects.create(
        title="Classic Running Shoes",
        description="High performance running shoes",
        price=Decimal("89.99"),
        cost=Decimal("45.00"),
        stock=15,
        category=cat,
        is_active=True,
    )


@pytest.mark.django_db
class TestCheckoutAddressEnforcement:
    def test_checkout_get_without_address_shows_warning_card(self, client, test_user, product_item):
        """When user has no address in profile, checkout must show warning card and guard order button."""
        client.force_login(test_user)
        # Add item to active cart
        order = Order.objects.create(user=test_user, status=OrderStatus.PENDING)
        OrderItem.objects.create(order=order, item=product_item, quantity=1)

        response = client.get(reverse('orders:checkout'))
        assert response.status_code == 200
        html = response.content.decode("utf-8")

        assert "Delivery Address Required" in html
        assert "Add Delivery Address" in html
        assert "Address Required to Place Order" in html
        assert response.context['has_address'] is False

    def test_checkout_get_with_address_shows_confirmed_card(self, client, test_user, product_item):
        """When user has address configured, checkout shows confirmed address card and active place order button."""
        profile = test_user.profile
        profile.address_line = "123 Main Street"
        profile.city = "Metropolis"
        profile.province = "State"
        profile.country = "US"
        profile.save()

        client.force_login(test_user)
        order = Order.objects.create(user=test_user, status=OrderStatus.PENDING)
        OrderItem.objects.create(order=order, item=product_item, quantity=1)

        response = client.get(reverse('orders:checkout'))
        assert response.status_code == 200
        html = response.content.decode("utf-8")

        assert "Confirmed Delivery Address" in html
        assert "123 Main Street" in html
        assert "Metropolis" in html
        assert "Confirm and Place Order" in html
        assert response.context['has_address'] is True

    def test_checkout_post_without_address_is_blocked(self, client, test_user, product_item):
        """Attempting to post order without address must redirect to checkout with error message."""
        client.force_login(test_user)
        order = Order.objects.create(user=test_user, status=OrderStatus.PENDING)
        OrderItem.objects.create(order=order, item=product_item, quantity=1)

        response = client.post(reverse('orders:checkout'), {'payment_method': PaymentMethod.CREDIT_CARD})
        assert response.status_code == 302
        assert response.url == reverse('orders:checkout')

        # Order must remain pending and not completed
        order.refresh_from_db()
        assert order.status == OrderStatus.PENDING

    def test_checkout_post_with_address_succeeds(self, client, test_user, product_item):
        """Posting order with valid address succeeds and completes purchase."""
        profile = test_user.profile
        profile.address_line = "742 Evergreen Terrace"
        profile.city = "Springfield"
        profile.save()

        client.force_login(test_user)
        order = Order.objects.create(user=test_user, status=OrderStatus.PENDING)
        OrderItem.objects.create(order=order, item=product_item, quantity=1)

        response = client.post(reverse('orders:checkout'), {'payment_method': PaymentMethod.CREDIT_CARD})
        assert response.status_code == 302
        assert response.url == '/'

        order.refresh_from_db()
        assert order.status in [OrderStatus.PAID, OrderStatus.SHIPPED]


@pytest.mark.django_db
class TestProductReviewReforms:
    def test_review_submission_without_rating_fails_and_preserves_body(self, client, test_user, product_item):
        """Form submission without rating must fail and re-render preserving the user-typed body."""
        client.force_login(test_user)
        url = reverse('catalog:product', kwargs={'slug': product_item.slug})

        response = client.post(url, {
            'submit': 'true',
            'body': 'Loved the comfort and durability of these shoes!',
            'rating': '',  # Omitted rating
        })

        assert response.status_code == 200
        html = response.content.decode("utf-8")
        assert "Loved the comfort and durability of these shoes!" in html
        assert Comments.objects.filter(item=product_item).count() == 0

    def test_review_submission_with_rating_succeeds(self, client, test_user, product_item):
        """Valid submission with rating and body creates comment and redirects."""
        client.force_login(test_user)
        url = reverse('catalog:product', kwargs={'slug': product_item.slug})

        response = client.post(url, {
            'submit': 'true',
            'body': 'Excellent running shoes!',
            'rating': '5',
        })

        assert response.status_code == 302
        assert Comments.objects.filter(item=product_item, rating=5).count() == 1

    def test_product_detail_shows_remove_from_cart_only_when_in_cart(self, client, test_user, product_item):
        """'Remove from Cart' button is displayed only if item is in active cart."""
        client.force_login(test_user)
        url = reverse('catalog:product', kwargs={'slug': product_item.slug})

        # Not in cart
        resp1 = client.get(url)
        assert resp1.status_code == 200
        assert resp1.context['in_cart'] is False

        # Add to cart
        order = Order.objects.create(user=test_user, status=OrderStatus.PENDING)
        OrderItem.objects.create(order=order, item=product_item, quantity=1)

        resp2 = client.get(url)
        assert resp2.status_code == 200
        assert resp2.context['in_cart'] is True
        assert "Remove from Cart" in resp2.content.decode("utf-8")


@pytest.mark.django_db
class TestForecastPartialMonthAndDiagnostics:
    def test_forecast_returns_diagnostics_structure(self, db):
        """get_forecast_data returns all expected diagnostic and partial-month keys."""
        data = get_forecast_data()
        assert 'cumulative_3m_projected' in data
        assert 'confidence_margin' in data
        assert 'peak_seasonality_month' in data
        assert 'current_month_is_partial' in data
        assert 'current_month_prorated_revenue' in data
        assert isinstance(data['current_month_is_partial'], bool)

    def test_forecast_service_prorates_ongoing_month(self, db, test_user, product_item):
        """When an order exists in the ongoing month, current_month_is_partial is True and revenue is prorated."""
        now = timezone.now()
        Order.objects.create(
            user=test_user,
            status=OrderStatus.PAID,
            total=Decimal("150.00"),
            ordered_date=now,
        )

        data = get_forecast_data()
        assert data['current_month_is_partial'] is True
        assert data['current_month_prorated_revenue'] >= 150.0
        assert any('(MTD)' in label for label in data['months_labels'])
