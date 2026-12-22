"""
tests/test_catalog_signals_wake.py

Regression coverage for apps.catalog.signals.queue_embedding_sync: when the
best-effort "wake" ping to the Chatbot-Engine-Gateway fails (timeout,
connection refused, DNS failure, unexpected 5xx -- anything), the failure
must be logged (it previously vanished into a bare `except Exception: pass`
with zero observability), and saving the Item must still succeed without
raising or hanging regardless of the outcome of that ping.

The EmbeddingSyncTask row itself (the actual outbox record the Gateway's
polling cycle depends on) must also still be created even when the wake
ping fails -- the ping is a pure optimization on top of it.
"""
import logging

import httpx
import pytest
from django.conf import settings
from django.test import override_settings

from apps.catalog.models import EmbeddingSyncTask, Item


def test_wake_failure_is_logged_as_warning(db, monkeypatch, django_capture_on_commit_callbacks, caplog):
    """A Gateway wake ping that raises must produce a visible warning log,
    not silence the exception."""

    def _connect_error(*args, **kwargs):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(httpx, "post", _connect_error)

    with caplog.at_level(logging.WARNING, logger="apps.catalog.signals"):
        with django_capture_on_commit_callbacks(execute=True):
            Item.objects.create(
                title="Wireless Keyboard",
                description="Compact mechanical keyboard",
                price=50,
                cost=20,
                stock=3,
            )

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings, "expected a warning log record for the failed wake ping"
    message = warnings[0].getMessage()
    assert "wake" in message.lower()
    assert "Gateway" in message
    # exc_info=True must be attached so the actual exception (connection
    # error, timeout, HTTP error, etc.) is visible to whoever reads the logs.
    assert warnings[0].exc_info is not None


@pytest.mark.parametrize(
    "exc,title",
    [
        (httpx.ConnectError("connection refused"), "Gaming Mouse"),
        (httpx.TimeoutException("timed out"), "USB-C Hub"),
    ],
    ids=["connect_error", "timeout"],
)
def test_item_save_does_not_raise_when_wake_ping_fails(
    db, monkeypatch, django_capture_on_commit_callbacks, caplog, exc, title
):
    """Creating/editing a product must never fail because the Gateway is
    unreachable or times out -- the wake ping is best-effort only, the outbox
    row is still created, and the failure is logged as a warning."""

    def _boom(*args, **kwargs):
        raise exc

    monkeypatch.setattr(httpx, "post", _boom)

    with caplog.at_level(logging.WARNING, logger="apps.catalog.signals"):
        with django_capture_on_commit_callbacks(execute=True):
            item = Item.objects.create(
                title=title,
                description="Wake failure regression item",
                price=30,
                cost=10,
                stock=7,
            )

    assert item.pk is not None
    assert EmbeddingSyncTask.objects.filter(item=item).exists()
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings
    assert warnings[0].exc_info is not None


def test_wake_5xx_response_is_logged_as_warning(db, monkeypatch, django_capture_on_commit_callbacks, caplog):
    """An HTTP 5xx response from the Gateway wake endpoint must raise via
    raise_for_status() and be logged as a warning with exc_info attached,
    while still allowing the Item save and outbox row to succeed."""

    def _server_error(*args, **kwargs):
        return httpx.Response(
            500,
            request=httpx.Request("POST", "http://test/internal/embeddings/wake"),
        )

    monkeypatch.setattr(httpx, "post", _server_error)

    with caplog.at_level(logging.WARNING, logger="apps.catalog.signals"):
        with django_capture_on_commit_callbacks(execute=True):
            item = Item.objects.create(
                title="Mechanical Numpad",
                description="Bluetooth macro pad",
                price=40,
                cost=15,
                stock=4,
            )

    assert item.pk is not None
    assert EmbeddingSyncTask.objects.filter(item=item).exists()
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert warnings, "expected a warning log record for the 5xx wake response"
    assert warnings[0].exc_info is not None


@override_settings(
    AI_AGENT_GATEWAY_URL="http://gateway.test",
    INTERNAL_API_SECRET="test-wake-secret",
)
def test_wake_ping_calls_expected_url_headers_and_timeout(db, monkeypatch, django_capture_on_commit_callbacks):
    """Verify the wake ping targets the configured Gateway endpoint with the
    internal shared-secret header and the bounded 0.5s timeout."""
    captured = {}

    def _capture(url, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", _capture)

    with django_capture_on_commit_callbacks(execute=True):
        Item.objects.create(
            title="Ergonomic Stand",
            description="Adjustable aluminum laptop stand",
            price=45,
            cost=18,
            stock=12,
        )

    assert captured["url"] == f"{settings.AI_AGENT_GATEWAY_URL}/internal/embeddings/wake"
    assert captured["kwargs"]["headers"] == {"X-Internal-Secret": settings.INTERNAL_API_SECRET}
    assert captured["kwargs"]["timeout"] == 0.5


def test_irrelevant_field_update_does_not_trigger_wake_or_log(
    db, monkeypatch, django_capture_on_commit_callbacks, caplog
):
    """A save whose update_fields don't touch the embedded text should skip
    the whole _enqueue closure -- no task, no wake attempt, no log noise."""
    calls = []

    def _record(*args, **kwargs):
        calls.append((args, kwargs))
        return httpx.Response(200, request=httpx.Request("POST", "http://test/internal/embeddings/wake"))

    monkeypatch.setattr(httpx, "post", _record)

    item = Item.objects.create(
        title="Desk Lamp",
        description="LED lamp",
        price=15,
        cost=5,
        stock=20,
    )
    EmbeddingSyncTask.objects.all().delete()
    calls.clear()
    caplog.clear()

    with caplog.at_level(logging.WARNING, logger="apps.catalog.signals"):
        with django_capture_on_commit_callbacks(execute=True):
            item.stock = 19
            item.save(update_fields=["stock"])

    assert not EmbeddingSyncTask.objects.filter(item=item).exists()
    assert calls == []
    assert not any(r.levelno == logging.WARNING for r in caplog.records)
