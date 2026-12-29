"""
tests/test_frontend_reforms.py

Comprehensive test suite validating storefront UX, security, and design invariants:
1. In-place Checkout delivery address form, validation guard, save_to_profile toggle,
   dynamic international shipping calculation, and immutable address snapshot on Order.
2. Mandatory star rating selection (1-5) and comment body retention on validation failure.
3. Conditional 'Remove from Cart' button visibility based on active order membership.
4. Cart mutations enforcing POST (GET rejected with 405) and coupon apply/remove lifecycle.
5. pretty_category template filter, English-only auth copy, and edit_profile error rendering.
"""

from decimal import Decimal

import pytest
from django.conf import settings
from django.contrib.auth.models import User
from django.urls import reverse

from apps.catalog.models import Category, Comments, Item
from apps.catalog.templatetags.catalog_tags import pretty_category
from apps.orders.models import Order, OrderItem, OrderStatus, PaymentMethod, Profile


@pytest.fixture
def test_user(db):
    user = User.objects.create_user(
        username='buyer_test',
        email='buyer@example.com',
        password='TestPassword123!',
    )
    Profile.objects.get_or_create(user=user)
    return user


@pytest.fixture
def product_item(db):
    cat = Category.objects.create(name='Video_Games')
    return Item.objects.create(
        title='Classic Mechanical Keyboard',
        description='Tactile switches with durable keycaps.',
        price=Decimal('89.99'),
        cost=Decimal('45.00'),
        stock=15,
        category=cat,
        is_active=True,
    )


def _valid_address_payload(**overrides):
    data = {
        'address_line': '742 Evergreen Terrace',
        'city': 'Springfield',
        'province': 'Illinois',
        'zip_code': '62704',
        'country': 'United States',
        'phone': '+1 555-0142',
        'payment_method': PaymentMethod.CREDIT_CARD,
        'save_to_profile': 'on',
    }
    data.update(overrides)
    return data


@pytest.mark.django_db
class TestCheckoutInPlaceAddress:
    def test_checkout_get_prefills_from_profile(self, client, test_user, product_item):
        profile = test_user.profile
        profile.address_line = '123 Main Street'
        profile.city = 'Metropolis'
        profile.province = 'New York'
        profile.zip_code = '10001'
        profile.country = 'United States'
        profile.phone = '+1 555-0100'
        profile.save()

        client.force_login(test_user)
        order = Order.objects.create(user=test_user, status=OrderStatus.PENDING)
        OrderItem.objects.create(order=order, item=product_item, quantity=1)

        response = client.get(reverse('orders:checkout'))
        assert response.status_code == 200
        html = response.content.decode('utf-8')

        assert '123 Main Street' in html
        assert 'Metropolis' in html
        assert 'Save this address to my profile' in html
        assert 'Confirm and Place Order' in html
        assert 'Edit in Profile' not in html

    def test_checkout_post_missing_required_fields_is_blocked(self, client, test_user, product_item):
        client.force_login(test_user)
        order = Order.objects.create(user=test_user, status=OrderStatus.PENDING)
        OrderItem.objects.create(order=order, item=product_item, quantity=1)

        response = client.post(reverse('orders:checkout'), {
            'payment_method': PaymentMethod.CREDIT_CARD,
            'address_line': '',
            'city': '',
        })
        assert response.status_code == 200
        html = response.content.decode('utf-8')
        assert 'This field is required.' in html

        order.refresh_from_db()
        assert order.status == OrderStatus.PENDING

    def test_checkout_post_saves_immutable_snapshot_and_updates_profile(self, client, test_user, product_item):
        client.force_login(test_user)
        order = Order.objects.create(user=test_user, status=OrderStatus.PENDING)
        OrderItem.objects.create(order=order, item=product_item, quantity=1)

        response = client.post(reverse('orders:checkout'), _valid_address_payload())
        assert response.status_code == 302
        assert response.url == '/'

        order.refresh_from_db()
        product_item.refresh_from_db()
        test_user.profile.refresh_from_db()

        assert order.status == OrderStatus.PAID
        assert product_item.stock == 14
        assert order.payment_method == PaymentMethod.CREDIT_CARD
        assert order.ordered_date is not None
        assert order.shipping_address_line == '742 Evergreen Terrace'
        assert order.shipping_city == 'Springfield'
        assert order.shipping_province == 'Illinois'
        assert order.shipping_zip_code == '62704'
        assert order.shipping_country == 'United States'
        assert order.shipping_phone == '+1 555-0142'
        assert order.shipping_cost == settings.DOMESTIC_SHIPPING_COST

        # save_to_profile was checked
        assert test_user.profile.address_line == '742 Evergreen Terrace'

        # Future profile edits must NOT alter historical order snapshot
        test_user.profile.address_line = '999 New Address'
        test_user.profile.save()
        order.refresh_from_db()
        assert order.shipping_address_line == '742 Evergreen Terrace'

    def test_checkout_post_without_save_to_profile_keeps_profile_unchanged(self, client, test_user, product_item):
        test_user.profile.address_line = 'Original Street'
        test_user.profile.save()

        client.force_login(test_user)
        order = Order.objects.create(user=test_user, status=OrderStatus.PENDING)
        OrderItem.objects.create(order=order, item=product_item, quantity=1)

        payload = _valid_address_payload(
            address_line='Temporary Hotel 101',
            country='Germany',
        )
        payload.pop('save_to_profile')

        response = client.post(reverse('orders:checkout'), payload)
        assert response.status_code == 302

        order.refresh_from_db()
        test_user.profile.refresh_from_db()
        assert order.shipping_address_line == 'Temporary Hotel 101'
        assert order.shipping_country == 'Germany'
        assert order.shipping_cost == settings.INTERNATIONAL_SHIPPING_COST
        assert test_user.profile.address_line == 'Original Street'


@pytest.mark.django_db
class TestCartSecurityAndCoupons:
    def test_cart_mutations_reject_get_requests(self, client, test_user, product_item):
        client.force_login(test_user)
        assert client.get(reverse('orders:add_to_cart', kwargs={'slug': product_item.slug})).status_code == 405
        assert client.get(reverse('orders:remove_single_from_cart', kwargs={'slug': product_item.slug})).status_code == 405
        assert client.get(reverse('orders:remove-from-cart', kwargs={'slug': product_item.slug})).status_code == 405

    def test_cart_post_mutations_and_coupon_remove(self, client, test_user, product_item):
        client.force_login(test_user)

        # Add via POST
        resp_add = client.post(reverse('orders:add_to_cart', kwargs={'slug': product_item.slug}))
        assert resp_add.status_code == 302
        order = Order.objects.get(user=test_user, status=OrderStatus.PENDING)
        assert order.get_total_item_count() == 1

        # Apply OFF10 coupon
        resp_apply = client.post(reverse('orders:order_summary'), {
            'apply_discount': '1',
            'discount_code': 'OFF10',
        })
        assert resp_apply.status_code == 302
        order.refresh_from_db()
        assert order.discount_code == 'OFF10'
        assert order.discount == Decimal('10.00')

        html = client.get(reverse('orders:order_summary')).content.decode('utf-8')
        assert 'OFF10' in html
        assert 'remove_discount' in html
        assert 'DESC10' not in html

        # Remove coupon
        resp_remove = client.post(reverse('orders:order_summary'), {'remove_discount': '1'})
        assert resp_remove.status_code == 302
        order.refresh_from_db()
        assert order.discount_code is None
        assert order.discount == Decimal('0.00')


@pytest.mark.django_db
class TestProductReviewReforms:
    def test_review_submission_without_rating_fails_and_preserves_body(self, client, test_user, product_item):
        client.force_login(test_user)
        url = reverse('catalog:product', kwargs={'slug': product_item.slug})

        response = client.post(url, {
            'submit': 'true',
            'body': 'Loved the tactile feel and durability!',
            'rating': '',
        })

        assert response.status_code == 200
        html = response.content.decode('utf-8')
        assert 'Loved the tactile feel and durability!' in html
        assert Comments.objects.filter(item=product_item).count() == 0

    def test_review_submission_with_rating_succeeds(self, client, test_user, product_item):
        client.force_login(test_user)
        url = reverse('catalog:product', kwargs={'slug': product_item.slug})

        response = client.post(url, {
            'submit': 'true',
            'body': 'Excellent mechanical keyboard!',
            'rating': '5',
        })

        assert response.status_code == 302
        assert Comments.objects.filter(item=product_item, rating=5).count() == 1

    def test_product_detail_shows_remove_from_cart_only_when_in_cart(self, client, test_user, product_item):
        client.force_login(test_user)
        url = reverse('catalog:product', kwargs={'slug': product_item.slug})

        resp1 = client.get(url)
        assert resp1.status_code == 200
        assert resp1.context['in_cart'] is False
        assert 'Remove from Cart' not in resp1.content.decode('utf-8')

        order = Order.objects.create(user=test_user, status=OrderStatus.PENDING)
        OrderItem.objects.create(order=order, item=product_item, quantity=1)

        resp2 = client.get(url)
        assert resp2.status_code == 200
        assert resp2.context['in_cart'] is True
        assert 'Remove from Cart' in resp2.content.decode('utf-8')


@pytest.mark.django_db
class TestStorefrontPolish:
    def test_pretty_category_filter(self):
        assert pretty_category('Video_Games') == 'Video Games'
        assert pretty_category('Arts_Crafts_and_Sewing') == 'Arts Crafts & Sewing'
        assert pretty_category('') == ''

    def test_auth_pages_are_english_only(self, client):
        login_html = client.get(reverse('orders:login')).content.decode('utf-8')
        assert 'Welcome back' in login_html
        assert 'Bienvenido' not in login_html

        signup_html = client.get(reverse('orders:signup')).content.decode('utf-8')
        assert 'Create Account' in signup_html
        assert 'componentes' not in signup_html.lower()

    def test_edit_profile_renders_validation_errors(self, client, test_user):
        client.force_login(test_user)
        response = client.post(
            reverse('orders:edit_profile', kwargs={'username': test_user.username}),
            {'birth_date': 'not-a-date'},
        )
        assert response.status_code == 200
        html = response.content.decode('utf-8')
        assert 'Enter a valid date.' in html
