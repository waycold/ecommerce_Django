"""Shared pytest fixtures and canonical internal API metadata for `tests/`."""

import importlib
import sys

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client

# Single source of truth for all internal API routes and their accepted HTTP methods.
INTERNAL_ENDPOINT_METHODS = {
    'internal_health': 'GET',
    'internal_store_policies': 'GET',
    'internal_auth_login': 'POST',
    'internal_auth_validate_token': 'POST',
    'internal_catalog_search': 'GET',
    'internal_catalog_semantic_search': 'POST',
    'internal_catalog_reviews_summary': 'GET',
    'internal_inventory_health': 'GET',
    'internal_analytics_metrics': 'GET',
    'internal_analytics_query': 'GET',
    'internal_analytics_margins': 'GET',
    'internal_analytics_funnel': 'GET',
    'internal_customers_insights': 'GET',
    'internal_raw_sql_sandbox': 'POST',
    'internal_catalog_vector_search': 'POST',
    'internal_catalog_embeddings_similar': 'POST',
    'internal_catalog_embeddings_pending': 'GET',
    'internal_catalog_embeddings_upsert': 'POST',
    'internal_catalog_embeddings_mark_error': 'POST',
    'internal_catalog_items_verify': 'POST',
    'internal_catalog_facets': 'GET',
}


def import_fresh_settings(monkeypatch, module_name: str):
    """Import a settings module fresh without polluting `sys.modules` across tests."""
    monkeypatch.delitem(sys.modules, module_name, raising=False)
    module = importlib.import_module(module_name)
    # Restore the original module (or remove it) when monkeypatch tears down.
    return module


@pytest.fixture
def internal_headers():
    """HTTP header dict carrying the configured internal service secret."""
    return {'HTTP_X_INTERNAL_SECRET': settings.INTERNAL_API_SECRET}


@pytest.fixture
def strict_csrf_client():
    """Django test client with strict CSRF enforcement enabled."""
    return Client(enforce_csrf_checks=True)


@pytest.fixture
def staff_user(db):
    """Create a staff user for permission-gated tests."""
    user_model = get_user_model()
    return user_model.objects.create_user(
        username='conftest_staff',
        email='conftest_staff@example.com',
        password='test-password-123',
        is_staff=True,
    )


@pytest.fixture
def regular_user(db):
    """Create a non-staff user for permission-gated tests."""
    user_model = get_user_model()
    return user_model.objects.create_user(
        username='conftest_customer',
        email='conftest_customer@example.com',
        password='test-password-123',
        is_staff=False,
    )
