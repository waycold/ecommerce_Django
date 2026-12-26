"""
tests/test_analytics_chat.py

Consolidated test suite verifying the Managerial AI Analytics Copilot interface:
1. Authentication & Permission Gating (parametrized across anon, non-staff, staff, superuser).
2. Navigation Active/Inactive State (bound specifically to the /analytics/chat/ anchor).
3. Core Copilot Template & Functional Components (single GET render):
   - Conversation controls, streaming targets, prompt starters, markdown tables.
   - Gateway configuration derived from settings.AI_AGENT_GATEWAY_URL.
   - Chart.js integration, table-to-chart controls, and direct JSON chart blocks.
   - Multi-format export suite and print media stylesheet.
   - Dynamic telemetry drawer elements and gateway heartbeat polling.
4. Markdown Parser Resilience (Node.js execution of parseMarkdown/escapeHtml):
   - Safe placeholder delimiters without underscore corruption.
   - Multi-table mixed formatting resilience with zero leftover placeholder tokens.
"""

from html.parser import HTMLParser
import json
import subprocess

import pytest
from django.conf import settings
from django.contrib.auth.models import User
from django.urls import reverse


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

    def test_ai_copilot_link_active_on_chat_page(self, client, staff_member):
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

    def test_ai_copilot_link_inactive_on_dashboard_page(self, client, staff_member):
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
# 3. TEMPLATE STRUCTURE, VISUALIZATIONS, EXPORTS & TELEMETRY (SINGLE GET)
# ==============================================================================

@pytest.mark.django_db
class TestAnalyticsChatTemplateAndBehavior:
    """Validates functional template contracts and Node.js Markdown parser behavior."""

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

        # Responsive markdown tables
        assert "table-responsive" in html
        assert "table-custom" in html

        # Gateway endpoints derived from Django settings
        gateway_url = settings.AI_AGENT_GATEWAY_URL.rstrip("/")
        assert gateway_url in html
        assert f"{gateway_url}/api/v1/chat/stream" in html
        assert f"{gateway_url}/api/v1/chat" in html
        assert "/ping" in html

        # Chart.js engine, table-to-chart controls, and direct JSON chart blocks
        assert "chart.js" in html.lower() or "chart.min.js" in html.lower()
        for marker in (
            "table-container-card",
            "table-toolbar",
            "btn-table-chart",
            "btn-table-csv",
            "btn-table-copy",
            "chart-controls-bar",
            "chart-type-selector",
            'data-chart-type="bar"',
            'data-chart-type="line"',
            'data-chart-type="doughnut"',
            'data-chart-type="pie"',
            "btn-switch-to-table",
            "chart-canvas-wrapper",
            "direct-chart-box",
            "data-direct-chart",
            "renderDirectChartBlocks",
            "renderChartForTable",
        ):
            assert marker in html, f"Missing visualization marker: {marker}"

        # Multi-format export suite and print stylesheet
        for marker in (
            'id="exportDropdownBtn"',
            'id="exportMarkdownBtn"',
            'id="exportCsvBtn"',
            'id="exportJsonBtn"',
            'id="exportPdfBtn"',
            "exportSessionMarkdown",
            "exportSessionAllTablesCsv",
            "exportSessionJson",
            "exportTableToCsv",
            "@media print",
            "telemetry-sidebar",
            "prompt-starters-section",
        ):
            assert marker in html, f"Missing export marker: {marker}"

        # Dynamic telemetry drawer & gateway health check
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
        ):
            assert marker in html, f"Missing telemetry marker: {marker}"

    def test_parse_markdown_safe_delimiters_and_complex_resilience(self, client, staff_member):
        """
        Verify via Node.js that parseMarkdown uses underscore-free placeholder tokens
        and renders both simple and complex multi-table markdown with zero broken tokens.
        """
        client.force_login(staff_member)
        response = client.get(reverse("analytics:ai_chat"))
        assert response.status_code == 200
        html = response.content.decode("utf-8")

        for delimiter in (
            "%%%HTMLPART",
            "%%%DIRECTCHARTPART",
            "%%%CODEBLOCKPART",
            "%%%INLINECODEPART",
        ):
            assert delimiter in html, f"Expected safe delimiter {delimiter!r} in template JS"

        fn_start = html.find("function escapeHtml")
        fn_end = html.find("// 5. Chart.js Dynamic Rendering Engine")
        assert fn_start != -1 and fn_end > fn_start, "Could not locate parseMarkdown block in template"
        extracted_js = html[fn_start:fn_end]

        simple_markdown = """
Summary for _monthly sales_:

| Category | Sales ($) | Quantity |
| :--- | :---: | ---: |
| Electronics | 120,000 | 450 |
| Footwear | 85,000 | 920 |

Key takeaways:
- Highest volume in *footwear*.
- Highest margin in **electronics**.

Second report for _inventory_:

| Item | Stock |
| --- | --- |
| Laptop | 15 |
| Mouse | 150 |
"""

        complex_markdown = r"""
# Executive Sales & Margin Report - December 2025

Breakdown by leading categories for _2025-12-01_ to _2025-12-31_:

| Rank | Category | Revenue ($) | Gross Margin (%) | Units |
| :---: | :--- | ---: | :---: | ---: |
| 1 | Industrial_and_Scientific | $95,000.00 | 48.5% | 1,250 |
| 2 | Cell_Phones_and_Accessories | $78,500.00 | 42.0% | 3,100 |
| 3 | Electronics | $54,200.00 | 38.0% | 890 |
| 4 | Home_and_Kitchen | $36,800.00 | 35.2% | 1,420 |
| 5 | Automotive | $22,100.00 | 31.8% | 610 |

### Observations:
* **Industrial_and_Scientific** leads with a __48.5%__ margin.
* Featured SKU is `industrial_sensor_pro_v2` with _high efficiency_ and field `gross_margin_pct`.
- Steady growth in **Cell_Phones_and_Accessories**.
- Reference link: [Open Analytics Portal](https://analytics.example.com/portal_2025).

1. First step: restock *industrial sensors*.
2. Second step: optimize logistics in **Home_and_Kitchen**.

```json-chart
{"type": "bar", "labels": ["Industrial_and_Scientific", "Cell_Phones_and_Accessories", "Electronics"], "datasets": [{"data": [95000, 78500, 54200]}]}
```

```python
def verify_margin_aggregation(category_name, revenue, cost):
    margin = (revenue - cost) / revenue * 100.0
    return {"category": category_name, "margin_pct": round(margin, 2)}
```

### Payment Channel Performance

| Channel | Transactions | Total Billed | Approval Rate |
| :--- | :---: | ---: | ---: |
| CREDIT_CARD | 4,200 | $185,000.00 | 98.2% |
| TRANSFER | 1,150 | $68,500.00 | 99.5% |
| DEBIT_CARD | 820 | $33,100.00 | 97.8% |

### Critical Stock Summary

| SKU | Description | Stock | Reorder Point | Status |
| :--- | :--- | :---: | :---: | :---: |
| IND-9901 | Industrial Laser Sensor Pro | 4 | 15 | CRITICAL |
| CEL-4421 | Rugged Armor Case | 8 | 20 | LOW |
| AUT-1029 | Synthetic Oil Filter | 0 | 10 | OUT |

End of report.
"""

        js_test = f"""
let tableCounter = 0;
{extracted_js}

const simpleOut = parseMarkdown({json.dumps(simple_markdown)});
const complexOut = parseMarkdown({json.dumps(complex_markdown)});
const brokenTokenRe = /(?:HTMLPART|CODEBLOCKPART|INLINECODEPART|DIRECTCHARTPART)/i;

console.log(JSON.stringify({{
    simple: {{
        hasBrokenTokens: brokenTokenRe.test(simpleOut),
        tableCardCount: (simpleOut.match(/class="table-container-card"/g) || []).length,
        hasChartBtn: simpleOut.includes('btn-table-chart'),
        hasCsvBtn: simpleOut.includes('btn-table-csv'),
        hasCopyBtn: simpleOut.includes('btn-table-copy')
    }},
    complex: {{
        hasBrokenTokens: brokenTokenRe.test(complexOut),
        tableContainerCards: (complexOut.match(/class="table-container-card"/g) || []).length,
        directChartBoxes: (complexOut.match(/class="direct-chart-box"/g) || []).length,
        codeBlockWrappers: (complexOut.match(/class="code-block-wrapper"/g) || []).length,
        inlineCodeCount: (complexOut.match(/class="inline-code"/g) || []).length,
        boldTagsCount: (complexOut.match(/<strong>/g) || []).length,
        italicTagsCount: (complexOut.match(/<em>/g) || []).length,
        ulCount: (complexOut.match(/<ul/g) || []).length,
        olCount: (complexOut.match(/<ol/g) || []).length
    }}
}}));
"""
        res = subprocess.run(["node", "-e", js_test], capture_output=True, text=True, check=True)
        data = json.loads(res.stdout.strip())

        simple = data["simple"]
        assert not simple["hasBrokenTokens"], f"Simple markdown left broken placeholders: {simple}"
        assert simple["tableCardCount"] == 2
        assert simple["hasChartBtn"]
        assert simple["hasCsvBtn"]
        assert simple["hasCopyBtn"]

        complex_res = data["complex"]
        assert not complex_res["hasBrokenTokens"], f"Complex markdown left broken placeholders: {complex_res}"
        assert complex_res["tableContainerCards"] == 3
        assert complex_res["directChartBoxes"] == 1
        assert complex_res["codeBlockWrappers"] == 1
        assert complex_res["inlineCodeCount"] >= 2
        assert complex_res["boldTagsCount"] >= 4
        assert complex_res["italicTagsCount"] >= 3
        assert complex_res["ulCount"] >= 1
        assert complex_res["olCount"] >= 1

    def test_bi_assistant_unified_branding_and_redesign_structure(self, client, staff_member):
        """
        Verify Iteration 1 redesign contracts:
        - Unified 'BI Assistant' naming and minimalist SVG icon (no 'AI Copilot', robot, brain, or wave emoji).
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
            'id="biEmptyHero"',
            'class="bi-composer"',
            'static/css/views/ai_chat.css',
            'class="bi-drawer-section"',
            'class="bi-drawer-action bi-drawer-prompt"',
        ):
            assert marker in html, f"Missing Iteration 1 redesign marker: {marker}"
