"""
tests/test_chat_widget_integration.py

Consolidated test suite verifying the Universal AI Chat Widget integration:
1. Context processor (user_jwt_token): anonymous vs authenticated HS256 JWT payload.
2. Settings & Template rendering:
   - Registered in settings.TEMPLATES context_processors.
   - Universal script tag configuration derived from settings.AI_AGENT_GATEWAY_URL.
   - Anonymous renders without data-user-token; authenticated injects a valid decodable JWT.
   - Staff and superuser injected JWTs pass apps.core.authentication.services.validate_staff_jwt_token.
   - Product detail view renders widget script tag and programmatic AI consultation button.
   - Legacy widget elements and /api/chat/ route are purged (404).
3. Static JS file integrity & legacy template scan (no DB required).
"""

import os
from pathlib import Path
import re

import jwt
from django.conf import settings
from django.contrib.auth.models import AnonymousUser, User
from django.test import RequestFactory, TestCase

from apps.catalog.models import Brand, Category, Item, Supplier
from apps.core.authentication.services import validate_staff_jwt_token
from apps.orders.context_processors import user_jwt_token


class TestChatWidgetContextProcessor(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.factory = RequestFactory()
        cls.user = User.objects.create_user(
            username="buyer_test",
            email="buyer@test.com",
            password="securepassword123",
        )

    def test_anonymous_user_token_is_none(self):
        request = self.factory.get("/")
        request.user = AnonymousUser()
        context = user_jwt_token(request)
        self.assertIn("user_jwt_token", context)
        self.assertIsNone(context["user_jwt_token"])

    def test_authenticated_user_token_is_valid_jwt(self):
        request = self.factory.get("/")
        request.user = self.user
        context = user_jwt_token(request)
        self.assertIn("user_jwt_token", context)
        token = context["user_jwt_token"]
        self.assertIsInstance(token, str)
        self.assertGreater(len(token), 20)

        # generate_user_jwt_token signs with JWT_SECRET_KEY (apps/core/authentication/services.py).
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=["HS256"])
        self.assertEqual(payload["user_id"], self.user.id)
        self.assertEqual(payload["username"], self.user.username)
        self.assertEqual(payload["email"], self.user.email)
        self.assertIs(payload["is_staff"], False)
        self.assertIs(payload["is_superuser"], False)


class TestChatWidgetSettingsAndTemplates(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.category = Category.objects.create(name="Laptops")
        cls.brand = Brand.objects.create(name="Dell")
        cls.supplier = Supplier.objects.create(name="Dell Inc", country="USA")
        cls.item = Item.objects.create(
            title="Dell XPS 15",
            price=1500.00,
            cost=1200.00,
            stock=5,
            category=cls.category,
            brand=cls.brand,
            supplier=cls.supplier,
        )
        cls.user = User.objects.create_user(
            username="testuser_widget",
            email="widget@test.com",
            password="password123",
        )
        cls.staff_user = User.objects.create_user(
            username="staff_widget",
            email="staff_widget@test.com",
            password="password123",
            is_staff=True,
        )
        cls.superuser = User.objects.create_superuser(
            username="admin_widget",
            email="admin_widget@test.com",
            password="password123",
        )

    def _extract_widget_token(self, html):
        match = re.search(r'data-user-token="([^"]*)"', html)
        self.assertIsNotNone(match, "Expected data-user-token attribute for authenticated user")
        token = match.group(1)
        self.assertGreater(len(token), 20, "Injected JWT token must be non-empty")
        return token

    def test_context_processor_registered_in_settings(self):
        context_processors = settings.TEMPLATES[0]["OPTIONS"]["context_processors"]
        self.assertTrue(any("user_jwt_token" in cp for cp in context_processors))

    def test_base_template_anonymous_renders_widget_without_token_or_legacy_markup(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")

        gateway_url = settings.AI_AGENT_GATEWAY_URL.rstrip("/")
        self.assertIn("js/chat-widget.js", content)
        self.assertIn(f'data-api-url="{gateway_url}"', content)
        self.assertIn('data-agent="ecommerce"', content)
        self.assertIn('data-title="Asistente de Compras"', content)
        self.assertIn('data-primary-color="#2563eb"', content)
        self.assertIsNone(re.search(r'data-user-token="[^"]+"', content))

        # Ensure legacy chat widget markup is not embedded
        self.assertNotIn("Project AI Assistant", content)
        self.assertNotIn('id="aiChatWindow"', content)
        self.assertNotIn('id="aiChatBody"', content)
        self.assertNotIn('id="aiChatInput"', content)

    def test_base_template_authenticated_injects_valid_jwt_token(self):
        self.client.force_login(self.user)
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")

        self.assertIn("js/chat-widget.js", content)
        token = self._extract_widget_token(content)
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=["HS256"])
        self.assertEqual(payload["user_id"], self.user.id)
        self.assertEqual(payload["username"], self.user.username)
        self.assertEqual(payload["email"], self.user.email)
        self.assertIs(payload["is_staff"], False)
        self.assertIs(payload["is_superuser"], False)

    def test_staff_and_superuser_tokens_validate_via_auth_service(self):
        for account, expect_superuser in ((self.staff_user, False), (self.superuser, True)):
            with self.subTest(username=account.username):
                self.client.force_login(account)
                response = self.client.get("/")
                self.assertEqual(response.status_code, 200)
                token = self._extract_widget_token(response.content.decode("utf-8"))

                data, status_code = validate_staff_jwt_token(token)
                self.assertEqual(status_code, 200)
                self.assertIs(data.get("valid"), True)
                self.assertEqual(data.get("user", {}).get("id"), account.id)
                self.assertIs(data.get("user", {}).get("is_staff"), True)
                self.assertIs(data.get("user", {}).get("is_superuser"), expect_superuser)

    def test_product_detail_renders_widget_and_ai_consultation_button(self):
        response = self.client.get(self.item.get_absolute_url())
        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")

        self.assertIn("chat-widget.js", content)
        self.assertIn('data-agent="ecommerce"', content)
        self.assertIn("consultarProducto", content)
        self.assertIn("Ask AI about this product", content)
        self.assertIn("window.AiChatWidget.open", content)
        self.assertIn("window.AiChatWidget.setAgent", content)
        self.assertIn("window.AiChatWidget.sendMessage", content)
        self.assertIn("Dell XPS 15", content)

    def test_legacy_api_chat_route_returns_404(self):
        response_get = self.client.get("/api/chat/")
        self.assertEqual(response_get.status_code, 404)

        response_post = self.client.post(
            "/api/chat/",
            data={"message": "hello"},
            content_type="application/json",
        )
        self.assertEqual(response_post.status_code, 404)


class TestChatWidgetStaticFileIntegrity:
    """Pure filesystem checks for static/js/chat-widget.js and templates/ (no DB needed)."""

    def test_chat_widget_js_file_exists_and_implements_spec(self):
        js_path = os.path.join(settings.BASE_DIR, "static", "js", "chat-widget.js")
        assert os.path.exists(js_path), f"static/js/chat-widget.js must exist at {js_path}"
        assert os.path.getsize(js_path) > 0, "static/js/chat-widget.js must not be empty"

        with open(js_path, "r", encoding="utf-8") as f:
            js_content = f.read()

        # Shadow DOM encapsulation
        assert "attachShadow" in js_content
        assert "ai-chat-widget-root" in js_content

        # Global API exposure
        assert "window.AiChatWidget" in js_content
        for method in (
            "open:",
            "close:",
            "toggle:",
            "setAgent:",
            "sendMessage:",
            "setUserToken:",
            "clearSession:",
        ):
            assert method in js_content, f"Missing window.AiChatWidget method: {method}"

        # Dataset configuration attributes
        for attr in ("data-api-url", "data-agent", "data-title", "data-user-token"):
            assert attr in js_content, f"Missing dataset config attribute: {attr}"

        # Microservice communication endpoints
        assert "/api/v1/chat/stream" in js_content
        assert "/api/v1/chat" in js_content

        # Session & storage
        assert "sessionStorage" in js_content
        assert "ai_chat_session_id" in js_content

        # Markdown & formatting
        assert "renderMarkdown" in js_content
        assert "code-container" in js_content
        assert "chat-link" in js_content

    def test_no_legacy_chat_route_in_any_template(self):
        templates_dir = Path(settings.BASE_DIR) / "templates"
        assert templates_dir.exists()

        violating_templates = [
            html_file.name
            for html_file in templates_dir.rglob("*.html")
            if "/api/chat/" in html_file.read_text(encoding="utf-8")
        ]
        assert not violating_templates, (
            f"Deprecated route '/api/chat/' found in templates: {violating_templates}"
        )
