"""
tests/test_analytics_chat.py

Consolidated test suite verifying the BI Assistant interface:
1. Authentication & Permission Gating (parametrized across anon, non-staff, staff, superuser).
2. Navigation Active/Inactive State (bound specifically to the /analytics/chat/ anchor).
3. Core Template, Vendored Libraries, Exports, Telemetry & Iteration 1/2 Contracts.
4. Node.js Unit Tests for static/js/vendor/marked.min.js + static/js/bi_assistant_renderer.js:
   - Screenshot 1 markdown regression (headings, hr, lists, intraword underscores).
   - Category slug formatting hygiene (Title_Snake_Case only).
   - Screenshot 2 smart chart eligibility, multi-metric isolation, horizontal bar layout,
     allowed chart types (no pie), and single-color ChartTheme dataset styling.
   - XSS sanitization allowlist and fail-safe plain-text escaping.
"""

import json
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth.models import User
from django.urls import reverse

BASE_DIR = Path(__file__).resolve().parent.parent


class _AnchorClassParser(HTMLParser):
    """Collects CSS classes keyed by href for every <a> element."""

    def __init__(self):
        super().__init__()
        self.anchors = {}

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        attr_map = dict(attrs)
        href = attr_map.get("href")
        if href is None:
            return
        classes = set((attr_map.get("class") or "").split())
        self.anchors.setdefault(href, []).append(classes)


def _extract_anchor_classes(html, href):
    parser = _AnchorClassParser()
    parser.feed(html)
    matches = parser.anchors.get(href, [])
    assert matches, f"No <a> element found with href={href!r}"
    return matches


@pytest.fixture
def standard_client_user(db):
    return User.objects.create_user(
        username="standard_buyer",
        email="buyer@example.com",
        password="SafePassword123!",
        is_staff=False,
    )


@pytest.fixture
def staff_member(db):
    return User.objects.create_user(
        username="analytics_officer",
        email="officer@company.com",
        password="SafePassword123!",
        is_staff=True,
    )


@pytest.fixture
def superuser_admin(db):
    return User.objects.create_superuser(
        username="chief_executive",
        email="executive@company.com",
        password="SafePassword123!",
    )


# ==============================================================================
# 1. AUTHENTICATION & ACCESS CONTROL
# ==============================================================================

@pytest.mark.django_db
class TestAnalyticsChatAuthentication:
    """Validates permission boundaries for GET /analytics/chat/."""

    CHAT_URL = "/analytics/chat/"

    @pytest.mark.parametrize(
        "user_fixture,expected_status",
        [
            (None, 302),
            ("standard_client_user", 302),
            ("staff_member", 200),
            ("superuser_admin", 200),
        ],
    )
    def test_access_control_by_role(self, request, client, user_fixture, expected_status):
        if user_fixture is not None:
            client.force_login(request.getfixturevalue(user_fixture))

        response = client.get(self.CHAT_URL)
        assert response.status_code == expected_status
        if expected_status == 302:
            assert "/login" in response.url

    def test_named_url_reverse_resolution(self):
        assert reverse("analytics:ai_chat") == self.CHAT_URL


# ==============================================================================
# 2. NAVIGATION ACTIVE / INACTIVE STATE
# ==============================================================================

@pytest.mark.django_db
class TestAnalyticsChatNavbarIntegration:
    """Validates that active CSS class is bound specifically to the current route link."""

    def test_bi_assistant_link_active_on_chat_page(self, client, staff_member):
        client.force_login(staff_member)
        chat_url = reverse("analytics:ai_chat")
        dashboard_url = reverse("analytics:dashboard")

        response = client.get(chat_url)
        assert response.status_code == 200
        html = response.content.decode("utf-8")

        chat_link_classes = _extract_anchor_classes(html, chat_url)
        assert any("active" in classes for classes in chat_link_classes), (
            f"Expected {chat_url} link to carry 'active' class, got {chat_link_classes}"
        )

        dashboard_link_classes = _extract_anchor_classes(html, dashboard_url)
        assert all("active" not in classes for classes in dashboard_link_classes), (
            f"Expected {dashboard_url} link to be inactive on chat page, got {dashboard_link_classes}"
        )

    def test_bi_assistant_link_inactive_on_dashboard_page(self, client, staff_member):
        client.force_login(staff_member)
        chat_url = reverse("analytics:ai_chat")
        dashboard_url = reverse("analytics:dashboard")

        response = client.get(dashboard_url)
        assert response.status_code == 200
        html = response.content.decode("utf-8")

        chat_link_classes = _extract_anchor_classes(html, chat_url)
        assert all("active" not in classes for classes in chat_link_classes), (
            f"Expected {chat_url} link NOT to carry 'active' class on dashboard, got {chat_link_classes}"
        )

        dashboard_link_classes = _extract_anchor_classes(html, dashboard_url)
        assert any("active" in classes for classes in dashboard_link_classes), (
            f"Expected {dashboard_url} link to carry 'active' class on dashboard, got {dashboard_link_classes}"
        )


# ==============================================================================
# 3. TEMPLATE STRUCTURE, RENDERER ASSETS, EXPORTS & TELEMETRY
# ==============================================================================

@pytest.mark.django_db
class TestAnalyticsChatTemplateAndBehavior:
    """Validates template contracts, vendored libraries, and Node.js renderer behavior."""

    def test_functional_template_structure_and_gateway_config(self, client, staff_member):
        client.force_login(staff_member)
        response = client.get(reverse("analytics:ai_chat"))
        assert response.status_code == 200
        html = response.content.decode("utf-8")

        # Conversation controls and session storage
        for marker in (
            'id="chatUserInput"',
            'id="chatSendBtn"',
            'id="clearChatBtn"',
            'id="chatHistoryFeed"',
            'class="chat-history"',
            "streaming-cursor",
            "typing-dots",
            "analytics_chat_session_id",
            "agent_id",
            "analytics",
        ):
            assert marker in html, f"Missing conversation marker: {marker}"

        # Prompt starter controls
        assert 'class="prompt-starters-grid"' in html
        assert html.count('class="btn-starter"') >= 4
        assert "data-prompt=" in html

        # Gateway endpoints derived from Django settings
        gateway_url = settings.AI_AGENT_GATEWAY_URL.rstrip("/")
        assert gateway_url in html
        assert f"{gateway_url}/api/v1/chat/stream" in html
        assert f"{gateway_url}/api/v1/chat" in html
        assert "/ping" in html

        # Vendored markdown/sanitizer & smart renderer module
        assert "chart.js" in html.lower() or "chart.min.js" in html.lower()
        for marker in (
            "js/vendor/marked.min.js",
            "js/vendor/purify.min.js",
            "js/bi_assistant_renderer.js",
            "BiAssistantRenderer",
            "ChartTheme",
            "renderDirectChartBlocks",
            "renderChartForTable",
            "bi-chart-metric-select",
            "scheduleStreamRender",
        ):
            assert marker in html, f"Missing renderer/visualization marker: {marker}"

        # Multi-format export suite and print stylesheet
        for marker in (
            'id="exportDropdownBtn"',
            'id="exportMarkdownBtn"',
            'id="exportCsvBtn"',
            'id="exportJsonBtn"',
            'id="exportPdfBtn"',
            'id="diagnosticsToggleBtn"',
            'id="diagnosticsList"',
            'id="exportOptionsList"',
            "exportSessionMarkdown",
            "exportSessionAllTablesCsv",
            "exportSessionJson",
            "exportTableToCsv",
            "@media print",
            "table-floating-actions",
            "bi-history-footer",
            "prompt-starters-section",
        ):
            assert marker in html, f"Missing export/print/sidebar marker: {marker}"

        # Dynamic telemetry inside left sidebar footer & gateway health check
        for marker in (
            'id="telemetryLatency"',
            'id="telemetryModel"',
            'id="telemetryTurns"',
            'id="telemetryTokens"',
            'id="telemetrySessionId"',
            'id="gatewayStatusBadge"',
            'id="gatewayStatusDot"',
            'id="gatewayStatusText"',
            "checkGatewayHealth",
            "bindSidebarAccordion",
        ):
            assert marker in html, f"Missing telemetry marker: {marker}"

        # Both sidebar accordions must be collapsed by default
        assert 'id="exportDropdownBtn" aria-expanded="false" aria-controls="exportOptionsList"' in html
        assert 'id="exportOptionsList" hidden' in html
        assert 'id="diagnosticsToggleBtn" aria-expanded="false" aria-controls="diagnosticsList"' in html
        assert 'id="diagnosticsList" hidden' in html

        # Consolidated left sidebar utilities: right drawer & sidebar Quick Prompts must be absent
        for removed_drawer in (
            "telemetry-sidebar",
            "telemetryToggleBtn",
            "telemetryBackdrop",
            "telemetryCloseBtn",
            "Quick Prompts",
            "bi-drawer-prompt",
            "drawerPromptButtons",
        ):
            assert removed_drawer not in html, f"Removed right-drawer/prompt artifact still present: {removed_drawer}"

        # Legacy fixed double-toolbar & redundant Pie selector must be gone from rendered template + CSS
        assert "DATA TABLE" not in html
        css_content = (BASE_DIR / "static" / "css" / "views" / "ai_chat.css").read_text(encoding="utf-8")
        assert ".table-floating-actions" in css_content
        assert ".table-toolbar" not in css_content
        assert ".bi-chart-metric-select" in css_content
        assert ".telemetry-sidebar" not in css_content
        assert ".telemetry-backdrop" not in css_content

    def test_bi_assistant_unified_branding_and_redesign_structure(self, client, staff_member):
        """
        Verify Iteration 1 & 2 branding and structural contracts:
        - Unified 'BI Assistant' naming and minimalist SVG icon.
        - Clean empty state hero, floating composer, utility panel, and no character counter.
        """
        client.force_login(staff_member)
        response = client.get(reverse("analytics:ai_chat"))
        assert response.status_code == 200
        html = response.content.decode("utf-8")

        assert "<title>BI Assistant | Analytics Portal</title>" in html
        assert 'data-tooltip="BI Assistant"' in html
        assert 'aria-label="BI Assistant"' in html
        assert "bi-assistant-icon" in html

        for forbidden in ("AI Copilot", "fa-robot", "fa-brain", "👋", 'id="charCount"'):
            assert forbidden not in html, f"Unexpected legacy artifact found: {forbidden}"

        for marker in (
            'id="biChatShell"',
            'id="biHistorySidebar"',
            'id="biThreadList"',
            'id="historyCollapseBtn"',
            'id="historyExpandBtn"',
            'bi_assistant_threads_v1',
            'id="biEmptyHero"',
            'class="bi-composer"',
            "static/css/views/ai_chat.css?v=3.2",
            'class="bi-history-footer"',
            'class="bi-sidebar-utility',
            "New Chat",
            "Summarize the latest complete month's KPIs",
            "Which categories have the lowest profit margin right now?",
        ):
            assert marker in html, f"Missing redesign marker: {marker}"

        for removed in (
            "bi-chat-topbar",
            "bi-drawer-section",
            "bi-drawer-prompt",
            "What are this month's KPIs?",
            "What's the demand forecast for next quarter?",
            "#5B8DEF",
            "#5b8def",
            "91, 141, 239",
        ):
            assert removed not in html, f"Legacy element/color should be removed: {removed}"

        css_content = (BASE_DIR / "static" / "css" / "views" / "ai_chat.css").read_text(encoding="utf-8")
        assert ".bi-history-sidebar" in css_content
        assert ".bi-sidebar-utility" in css_content
        assert ".bi-chat-topbar" not in css_content
        assert ".bi-history-footer-btn" not in css_content
        assert "var(--btn-primary-bg)" in css_content
        assert "var(--btn-primary-text)" in css_content
        assert "var(--focus-ring)" in css_content
        for legacy_color in (
            "#5B8DEF",
            "#5b8def",
            "#73A0F5",
            "91, 141, 239",
            "#2E7D73",
            "#389488",
            "#26A69A",
            "46, 125, 115",
            "accent-brand",
            "accent-primary",
        ):
            assert legacy_color not in css_content, f"Legacy/teal chrome color found in ai_chat.css: {legacy_color}"

        renderer_content = (BASE_DIR / "static" / "js" / "bi_assistant_renderer.js").read_text(encoding="utf-8")
        for legacy_color in ("#5B8DEF", "#5b8def", "#73A0F5", "91, 141, 239"):
            assert legacy_color not in renderer_content, f"Legacy pastel blue found in bi_assistant_renderer.js: {legacy_color}"

    def test_bi_assistant_isolates_storage_per_authenticated_user(self, client, staff_member, superuser_admin):
        """
        Verify P1 #1 per-account isolation in BI Assistant:
        - Distinct staff users get distinct USER_KEY namespaces (u_<id>) for localStorage & sessionStorage.
        - Deleting a thread sends Authorization: Bearer <token> to DELETE /api/v1/chat/history/{session_id}.
        - Legacy unscoped sessionStorage keys are purged on init without migrating shared localStorage threads.
        """
        client.force_login(staff_member)
        html_staff = client.get(reverse("analytics:ai_chat")).content.decode("utf-8")

        client.force_login(superuser_admin)
        html_super = client.get(reverse("analytics:ai_chat")).content.decode("utf-8")

        assert f"const USER_KEY = 'u_{staff_member.id}';" in html_staff
        assert f"const USER_KEY = 'u_{superuser_admin.id}';" in html_super
        assert f"const USER_KEY = 'u_{superuser_admin.id}';" not in html_staff
        assert "const STORAGE_THREADS_KEY = 'bi_assistant_threads_v1:' + USER_KEY;" in html_staff
        assert "const STORAGE_SESSION_KEY = 'analytics_chat_session_id:' + USER_KEY;" in html_staff
        assert "const STORAGE_HISTORY_PREFIX = 'analytics_chat_history:' + USER_KEY + '_';" in html_staff
        assert "purgeLegacyUnscopedSessionKeys" in html_staff
        assert "/api/v1/chat/history/" in html_staff
        assert "'Authorization': 'Bearer ' + USER_TOKEN" in html_staff

    def test_marked_markdown_rendering_and_screenshot_1_regression(self):
        """
        Regression test for Screenshot 1 using the vendored marked.min.js + bi_assistant_renderer.js:
        - Renders headings (###), horizontal rules (---), bullet lists (*), and numbered lists.
        - Never splits intraword underscores like Patio_Lawn_and_Garden into <em>Lawn</em>.
        - Never lets bullet asterisks italicize subsequent lines.
        """
        marked_path = (BASE_DIR / "static" / "js" / "vendor" / "marked.min.js").as_posix()
        renderer_path = (BASE_DIR / "static" / "js" / "bi_assistant_renderer.js").as_posix()

        sample_md = """Aquí tienes un resumen ejecutivo rápido (Agosto 2026):

* **Ingresos Mensuales:** $2,663,193.85
* **Órdenes Totales:** 178
* **Ticket Promedio (AOV):** $14,961.76
* **Clientes Activos:** 169
* **Carritos Abandonados:** 557

### 🌟 Producto Estrella del Mes
**Producto:** Dosens Carburetor Replacement (Categoría: Patio_Lawn_and_Garden)
* **Unidades Vendidas:** 14 | **Ingresos Generados:** $657,040.95

---

¿En qué te gustaría profundizar hoy? Puedes pedirme:

1. **Rentabilidad y márgenes** por producto o categoría.
2. **Salud del inventario** y productos con stock crítico.
3. **Métricas de conversión** y carritos abandonados.

```json-chart
{"type": "bar", "data": {"labels": ["A", "B"], "datasets": [{"data": [10, 20]}]}}
```
"""

        js_script = f"""
const marked = require({json.dumps(marked_path)});
const R = require({json.dumps(renderer_path)});
const html = R.renderMarkdownToSafeHtml({json.dumps(sample_md)}, {{
    marked,
    allowUnsanitizedForUnitTest: true,
}});
console.log(JSON.stringify({{
    html,
    hasH3: html.includes('<h3>') && html.includes('Producto Estrella del Mes'),
    hasHr: html.includes('<hr'),
    hasUl: html.includes('<ul>'),
    hasOl: html.includes('<ol>'),
    preservesCategoryIntact: html.includes('Patio_Lawn_and_Garden') && !html.includes('<em>Lawn</em>'),
    hasNoBrokenEm: !html.includes('<em>'),
    hasDirectChartPlaceholder: html.includes('class="direct-chart-placeholder"'),
    slugTests: {{
        patio: R.formatCategorySlug('Patio_Lawn_and_Garden'),
        industrial: R.formatCategorySlug('Industrial_and_Scientific'),
        creditCard: R.formatCategorySlug('CREDIT_CARD'),
        sku: R.formatCategorySlug('IND-9901'),
        snakeSql: R.formatCategorySlug('gross_margin_pct'),
        plain: R.formatCategorySlug('Electronics'),
    }},
}}));
"""
        node_bin = shutil.which("node")
        assert node_bin is not None, "Node.js is required for markdown renderer tests"
        res = subprocess.run([node_bin, "-e", js_script], capture_output=True, text=True, check=True)  # noqa: S603
        out = json.loads(res.stdout.strip())

        assert out["hasH3"], f"Expected <h3> heading: {out['html']}"
        assert out["hasHr"], f"Expected <hr> divider: {out['html']}"
        assert out["hasUl"], f"Expected <ul> list: {out['html']}"
        assert out["hasOl"], f"Expected <ol> list: {out['html']}"
        assert out["preservesCategoryIntact"], f"Intraword underscores corrupted: {out['html']}"
        assert out["hasNoBrokenEm"], f"Unexpected stray <em> tags: {out['html']}"
        assert out["hasDirectChartPlaceholder"], f"Missing direct chart placeholder: {out['html']}"

        slugs = out["slugTests"]
        assert slugs["patio"] == "Patio Lawn & Garden"
        assert slugs["industrial"] == "Industrial & Scientific"
        assert slugs["creditCard"] == "CREDIT_CARD"
        assert slugs["sku"] == "IND-9901"
        assert slugs["snakeSql"] == "gross_margin_pct"
        assert slugs["plain"] == "Electronics"

    def test_smart_chart_eligibility_and_multi_metric_isolation(self):
        """
        Regression test for Screenshot 2 + eligibility rules:
        - Top 10 mixed profitability table: eligible, 5 typed metrics, defaults to currency,
          horizontal bar layout, only ['bar'] allowed, single solid #26A69A color (not multicolor array).
        - 4-category revenue table: ['bar', 'doughnut'].
        - 6-month temporal table: ['bar', 'line'] (and percent metric excludes doughnut).
        - 1-row, text-only, all-zero, and 16-row tables: eligible === False.
        - Rank / SKU columns excluded from numeric metrics.
        """
        renderer_path = (BASE_DIR / "static" / "js" / "bi_assistant_renderer.js").as_posix()

        js_script = f"""
const R = require({json.dumps(renderer_path)});

// 1. Screenshot 2 Top 10 Profitability table (mixed units, long product names)
const top10Headers = ['Rank', 'Producto', 'Unidades', 'Ingresos ($)', 'Costo ($)', 'Ganancia Bruta ($)', 'Margen Bruto (%)'];
const top10Rows = [
    ['1', 'VFENG Premium 4-in-1 3M Full Body Skin', '12', '$240,000.00', '$105,000.00', '$135,000.00', '56.25%'],
    ['2', 'Dosens Carburetor Replacement Kit Pro', '14', '$657,040.95', '$320,000.00', '$337,040.95', '51.30%'],
    ['3', 'Industrial Laser Distance Sensor v2', '5', '$125,000.00', '$62,000.00', '$63,000.00', '50.40%'],
    ['4', 'Ergonomic Standing Desk Dual Motor', '8', '$312,000.00', '$160,000.00', '$152,000.00', '48.72%'],
    ['5', 'Smart Thermostat WiFi Energy Saver', '22', '$98,500.00', '$52,000.00', '$46,500.00', '47.21%'],
    ['6', 'Wireless Noise Cancelling Headphones', '18', '$145,200.00', '$80,000.00', '$65,200.00', '44.90%'],
    ['7', 'Portable Solar Power Station 1000W', '4', '$180,000.00', '$102,000.00', '$78,000.00', '43.33%'],
    ['8', 'Heavy Duty Stainless Steel Blender', '15', '$75,000.00', '$44,000.00', '$31,000.00', '41.33%'],
    ['9', 'Mechanical Keyboard Low Profile RGB', '31', '$62,000.00', '$37,000.00', '$25,000.00', '40.32%'],
    ['10', 'The Four Winds: A Novel Hardcover Ed', '45', '$1,620,450.50', '$710,000.00', '$910,450.50', '56.18%'],
];
const top10 = R.analyzeTableData(top10Headers, top10Rows);
const top10Allowed = R.getAllowedChartTypes(top10, top10.defaultMetricIndex);
const top10Cfg = R.buildChartConfig(top10, top10.defaultMetricIndex, 'bar');

// 2. 4-category revenue table (should allow bar + doughnut)
const catAnalysis = R.analyzeTableData(
    ['Category', 'Revenue ($)'],
    [
        ['Patio_Lawn_and_Garden', '$120,000'],
        ['Electronics', '$95,000'],
        ['Home_and_Kitchen', '$60,000'],
        ['Automotive', '$40,000'],
    ]
);
const catAllowed = R.getAllowedChartTypes(catAnalysis, 0);

// 3. 6-month temporal table (currency + margin %)
const tsAnalysis = R.analyzeTableData(
    ['Month', 'Revenue ($)', 'Margin (%)'],
    [
        ['2026-01', '$100,000', '35.2%'],
        ['2026-02', '$115,000', '36.1%'],
        ['2026-03', '$122,000', '37.4%'],
        ['2026-04', '$130,000', '38.0%'],
        ['2026-05', '$128,000', '37.8%'],
        ['2026-06', '$140,000', '39.1%'],
    ]
);
const tsCurrencyAllowed = R.getAllowedChartTypes(tsAnalysis, 0);
const tsPercentAllowed = R.getAllowedChartTypes(tsAnalysis, 1);

// 4. Ineligible tables
const oneRow = R.analyzeTableData(['Metric', 'Value'], [['Revenue', '$1,000']]);
const textOnly = R.analyzeTableData(['SKU', 'Description', 'Status'], [
    ['IND-01', 'Sensor', 'CRITICAL'],
    ['CEL-02', 'Case', 'LOW'],
]);
const allZero = R.analyzeTableData(['Category', 'Returns'], [
    ['Electronics', '0'],
    ['Books', '0'],
]);
const tooManyRows = R.analyzeTableData(
    ['Item', 'Revenue ($)'],
    Array.from({{ length: 16 }}, (_, i) => ['Product ' + (i + 1), '$' + ((i + 1) * 100)])
);

// 5. XSS fail-safe & allowlist config check
const failSafeHtml = R.renderMarkdownToSafeHtml('<script>alert(1)</script><img src=x onerror=alert(2)>', {{}});

console.log(JSON.stringify({{
    top10: {{
        eligible: top10.eligible,
        metricLabels: top10.metrics.map(m => m.label),
        metricUnits: top10.metrics.map(m => m.unit),
        defaultMetricIndex: top10.defaultMetricIndex,
        isHorizontal: top10.isHorizontal,
        allowed: top10Allowed,
        indexAxis: top10Cfg.options.indexAxis,
        datasetCount: top10Cfg.data.datasets.length,
        bgColor: top10Cfg.data.datasets[0].backgroundColor,
        isBgColorArray: Array.isArray(top10Cfg.data.datasets[0].backgroundColor),
        recommendedHeight: top10Cfg.recommendedHeight,
    }},
    cat: {{
        eligible: catAnalysis.eligible,
        firstLabel: catAnalysis.labels[0],
        allowed: catAllowed,
    }},
    ts: {{
        eligible: tsAnalysis.eligible,
        currencyAllowed: tsCurrencyAllowed,
        percentAllowed: tsPercentAllowed,
    }},
    ineligible: {{
        oneRow: oneRow.eligible,
        textOnly: textOnly.eligible,
        allZero: allZero.eligible,
        tooManyRows: tooManyRows.eligible,
    }},
    security: {{
        allowedTagsHasScript: R.SANITIZE_CONFIG.ALLOWED_TAGS.includes('script'),
        allowedTagsHasIframe: R.SANITIZE_CONFIG.ALLOWED_TAGS.includes('iframe'),
        allowedAttrHasOnerror: R.SANITIZE_CONFIG.ALLOWED_ATTR.includes('onerror'),
        uriSafeAttrs: R.SANITIZE_CONFIG.ADD_URI_SAFE_ATTR || [],
        blocksJsUri: !R.SANITIZE_CONFIG.ALLOWED_URI_REGEXP.test('javascript:alert(1)'),
        allowsHttpsUri: R.SANITIZE_CONFIG.ALLOWED_URI_REGEXP.test('https://example.com'),
        failSafeEscaped: !failSafeHtml.includes('<script>') && failSafeHtml.includes('&lt;script&gt;'),
    }},
}}));
"""
        node_bin = shutil.which("node")
        assert node_bin is not None, "Node.js is required for markdown renderer tests"
        res = subprocess.run([node_bin, "-e", js_script], capture_output=True, text=True, check=True)  # noqa: S603
        out = json.loads(res.stdout.strip())

        t10 = out["top10"]
        assert t10["eligible"] is True
        assert "Rank" not in t10["metricLabels"]
        assert t10["metricLabels"] == [
            "Unidades",
            "Ingresos ($)",
            "Costo ($)",
            "Ganancia Bruta ($)",
            "Margen Bruto (%)",
        ]
        assert t10["metricUnits"] == ["number", "currency", "currency", "currency", "percent"]
        assert t10["defaultMetricIndex"] == 1
        assert t10["isHorizontal"] is True
        assert t10["allowed"] == ["bar"]
        assert t10["indexAxis"] == "y"
        assert t10["datasetCount"] == 1
        assert t10["isBgColorArray"] is False
        assert t10["bgColor"] == "#26A69A"
        assert t10["recommendedHeight"] >= 350

        cat = out["cat"]
        assert cat["eligible"] is True
        assert cat["firstLabel"] == "Patio Lawn & Garden"
        assert cat["allowed"] == ["bar", "doughnut"]

        ts = out["ts"]
        assert ts["eligible"] is True
        assert ts["currencyAllowed"] == ["bar", "line", "doughnut"]
        assert ts["percentAllowed"] == ["bar", "line"]

        inel = out["ineligible"]
        assert inel["oneRow"] is False
        assert inel["textOnly"] is False
        assert inel["allZero"] is False
        assert inel["tooManyRows"] is False

        sec = out["security"]
        assert sec["allowedTagsHasScript"] is False
        assert sec["allowedTagsHasIframe"] is False
        assert sec["allowedAttrHasOnerror"] is False
        for attr in ("data-lang", "data-direct-chart", "align"):
            assert attr in sec["uriSafeAttrs"], f"DOMPurify must treat {attr} as URI-safe so it is not stripped"
        assert sec["blocksJsUri"] is True
        assert sec["allowsHttpsUri"] is True
        assert sec["failSafeEscaped"] is True
