"""
apps/analytics/services/scenario_service.py

Real-time baseline data engine for the Scenario Lab (Phase 2).
Aggregates period-scoped revenue, COGS, gross margin, prorated shipping totals,
abandoned carts, first-time buyers, and Star Products (Top 20% revenue cohort)
directly from paid Order / OrderItem records with versioned Django caching.
"""

import calendar
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
import hashlib
import io
import re
from xml.sax.saxutils import escape as xml_escape

from django.conf import settings
from django.core.cache import cache
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Max, Q, Sum
from django.db.models.functions import TruncMonth
from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.graphics import renderPDF
from reportlab.graphics.shapes import Drawing, Line, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.platypus import Paragraph, Table, TableStyle

from apps.analytics.services.kpi_service import (
    DASHBOARD_CACHE_TTL,
    DASHBOARD_CACHE_VERSION_KEY,
    _build_category_q,
    _clean_category_label,
    _date_bounds_to_datetimes,
    _shift_months,
    _to_local_dt,
)
from apps.catalog.models import Item
from apps.orders.models import Order, OrderItem, OrderStatus


VALID_PERIODS = {'latest', '6m', '12m', 'all'}

PERIOD_OPTIONS = [
    {'value': 'latest', 'label': 'Latest Complete Month'},
    {'value': '6m', 'label': 'Last 6 Months'},
    {'value': '12m', 'label': 'Last 12 Months'},
    {'value': 'all', 'label': 'All Time'},
]


def get_scenario_baseline(scope='all', period='12m', use_cache=True) -> dict:
    """
    Compute the real database baseline snapshot for Scenario Lab simulations.

    Args:
        scope: 'all', 'stars' (Top 20% cumulative revenue products in the period),
               or a cleaned category label (case-insensitive).
        period: 'latest' (latest complete month), '6m', '12m', or 'all'.
        use_cache: When True, read/write versioned Django cache entries sharing
                   DASHBOARD_CACHE_VERSION_KEY with kpi_service.

    Returns:
        Dictionary matching the frozen Scenario Lab baseline API contract.
    """
    period_raw = (period or '').strip().lower()
    period_key = period_raw if period_raw in VALID_PERIODS else '12m'

    cache_key = None
    if use_cache:
        ver = cache.get(DASHBOARD_CACHE_VERSION_KEY) or 0
        scope_hash = hashlib.sha256((scope or 'all').strip().lower().encode('utf-8')).hexdigest()[:16]
        cache_key = f"analytics:scenario:v{ver}:{period_key}:{scope_hash}"
        cached = cache.get(cache_key)
        if cached is not None:
            return dict(cached)

    paid_statuses = [OrderStatus.PAID, OrderStatus.SHIPPED, OrderStatus.DELIVERED]
    now_local = _to_local_dt(timezone.now())
    now_ym = (now_local.year, now_local.month)

    month_counts = defaultdict(int)
    month_max_days = {}
    month_rows = (
        Order.objects.filter(status__in=paid_statuses, ordered_date__isnull=False)
        .annotate(month=TruncMonth('ordered_date'))
        .values('month')
        .annotate(order_count=Count('id'), max_date=Max('ordered_date'))
        .order_by('month')
    )
    for row in month_rows:
        month_val = row.get('month')
        max_date = row.get('max_date')
        if month_val is None:
            continue
        local_dt = _to_local_dt(month_val) if isinstance(month_val, datetime) else month_val
        ym = (local_dt.year, local_dt.month)
        month_counts[ym] += int(row.get('order_count') or 0)
        if max_date is not None:
            max_local = _to_local_dt(max_date)
            if max_local is not None:
                month_max_days[ym] = max(month_max_days.get(ym, 0), max_local.day)

    sorted_yms = sorted(month_counts.keys())
    if len(sorted_yms) >= 2:
        last_ym = sorted_yms[-1]
        prev_ym = sorted_yms[-2]
        if (
            last_ym >= now_ym
            or month_counts[last_ym] < 0.25 * month_counts[prev_ym]
            or (0 < month_max_days.get(last_ym, 0) < 25)
        ):
            latest_complete_ym = prev_ym
        else:
            latest_complete_ym = last_ym
    elif sorted_yms:
        latest_complete_ym = sorted_yms[-1]
    else:
        latest_complete_ym = now_ym

    start_dt = None
    end_dt = None
    if period_key == 'all':
        active_period_label = 'All Time'
    elif period_key == 'latest':
        y, m = latest_complete_ym
        start_d = date(y, m, 1)
        end_d = date(y, m, calendar.monthrange(y, m)[1])
        start_dt, end_dt = _date_bounds_to_datetimes(start_d, end_d)
        active_period_label = f"{start_d.strftime('%b %Y')} (Latest Complete)"
    elif period_key == '6m':
        y, m = latest_complete_ym
        sy, sm = _shift_months(y, m, -5)
        start_d = date(sy, sm, 1)
        end_d = date(y, m, calendar.monthrange(y, m)[1])
        start_dt, end_dt = _date_bounds_to_datetimes(start_d, end_d)
        active_period_label = 'Last 6 Months'
    else:
        y, m = latest_complete_ym
        sy, sm = _shift_months(y, m, -11)
        start_d = date(sy, sm, 1)
        end_d = date(y, m, calendar.monthrange(y, m)[1])
        start_dt, end_dt = _date_bounds_to_datetimes(start_d, end_d)
        active_period_label = 'Last 12 Months'

    period_items_qs = OrderItem.objects.filter(order__status__in=paid_statuses)
    # Preserve legacy behavior when orders have ordered_date=None.
    use_date_filter = bool(sorted_yms and start_dt is not None and end_dt is not None)
    if use_date_filter:
        period_items_qs = period_items_qs.filter(
            order__ordered_date__gte=start_dt,
            order__ordered_date__lte=end_dt,
        )

    # Build cleaned categories for scope options and filter mapping.
    category_rows = (
        period_items_qs.values('item__category__name')
        .annotate(rev=Sum('subtotal'))
        .order_by('-rev')
    )
    category_raw_map = defaultdict(set)
    category_rev_map = defaultdict(float)
    for row in category_rows:
        raw_name = row.get('item__category__name')
        clean_label = _clean_category_label(raw_name)
        category_raw_map[clean_label].add(raw_name)
        category_rev_map[clean_label] += float(row.get('rev') or 0.0)

    sorted_category_labels = sorted(
        category_rev_map.keys(),
        key=lambda lbl: (-category_rev_map[lbl], lbl.lower()),
    )
    scope_options = [
        {'value': 'all', 'label': 'All Store'},
        {'value': 'stars', 'label': 'Star Products (Top 20% Revenue)'},
        {'value': 'high_margin', 'label': 'High-Margin SKUs (>45%)'},
    ] + [{'value': lbl, 'label': lbl} for lbl in sorted_category_labels]

    # Compute Star Products (Top 20% cumulative revenue cohort) for the active period.
    item_rev_rows = list(
        period_items_qs.values('item_id')
        .annotate(rev=Sum('subtotal'))
        .order_by('-rev', 'item_id')
    )
    total_period_rev = sum(float(r['rev'] or 0.0) for r in item_rev_rows)
    star_item_ids = []
    if item_rev_rows:
        threshold = 0.20 * total_period_rev
        cum_rev = 0.0
        for row in item_rev_rows:
            star_item_ids.append(row['item_id'])
            cum_rev += float(row['rev'] or 0.0)
            if cum_rev >= threshold:
                break
    star_products_count = len(star_item_ids)

    # High-Margin SKUs: catalog items where (price - cost) / price > 45%.
    # Evaluated with exact Decimal cross-multiplication to avoid SQLite binary-float drift at 45.0%.
    high_margin_item_ids = [
        item_id
        for item_id, price, cost in Item.objects.filter(price__gt=0).values_list('id', 'price', 'cost')
        if price and cost is not None and (price - cost) * 100 > price * 45
    ]

    # Resolve incoming scope selection.
    incoming_scope = (scope or 'all').strip()
    incoming_lower = incoming_scope.lower()
    lower_cat_lookup = {lbl.lower(): lbl for lbl in category_raw_map.keys()}

    cat_q = None
    if incoming_lower == 'stars':
        active_scope = 'stars'
        active_scope_label = 'Star Products (Top 20% Revenue)'
        scoped_items_qs = period_items_qs.filter(item_id__in=star_item_ids)
    elif incoming_lower == 'high_margin':
        active_scope = 'high_margin'
        active_scope_label = 'High-Margin SKUs (>45%)'
        scoped_items_qs = period_items_qs.filter(item_id__in=high_margin_item_ids)
    elif incoming_lower in lower_cat_lookup:
        matched_label = lower_cat_lookup[incoming_lower]
        active_scope = matched_label
        active_scope_label = matched_label
        cat_q = _build_category_q(list(category_raw_map[matched_label]), prefix='item__category')
        scoped_items_qs = period_items_qs.filter(cat_q)
    else:
        active_scope = 'all'
        active_scope_label = 'All Store'
        scoped_items_qs = period_items_qs

    # Core paid-order aggregates.
    cost_expr = ExpressionWrapper(
        F('unit_cost') * F('quantity'),
        output_field=DecimalField(max_digits=12, decimal_places=2),
    )
    agg = scoped_items_qs.aggregate(
        rev=Sum('subtotal'),
        cost=Sum(cost_expr),
        orders_count=Count('order_id', distinct=True),
    )
    revenue = round(float(agg['rev'] or 0.0), 2)
    cogs = round(float(agg['cost'] or 0.0), 2)
    gross_profit = round(revenue - cogs, 2)
    gross_margin_pct = round((gross_profit / revenue) * 100, 1) if revenue > 0 else 0.0
    orders_count = int(agg['orders_count'] or 0)
    aov = round(revenue / orders_count, 2) if orders_count > 0 else 0.0

    # Shipping totals from real Order.shipping_cost (prorated by revenue share for subsets).
    # Classify domestic vs. international via user__profile__country first so changing
    # INTERNATIONAL_SHIPPING_COST never misclassifies historical orders; fall back to
    # the shipping_cost threshold only when no profile country exists.
    intl_threshold = Decimal(str(getattr(settings, 'INTERNATIONAL_SHIPPING_COST', Decimal('29.99'))))
    scoped_order_ids_qs = scoped_items_qs.values_list('order_id', flat=True).distinct()

    def _is_intl_order(country_val, ship_val) -> bool:
        if country_val and str(country_val).strip():
            return str(country_val).strip().lower() not in ('united states', 'usa', 'us')
        return (ship_val or Decimal('0.00')) >= intl_threshold

    if active_scope == 'all':
        order_ship_rows = Order.objects.filter(id__in=scoped_order_ids_qs).values_list(
            'shipping_cost', 'user__profile__country'
        )
        dom_sum = 0.0
        intl_sum = 0.0
        for ship_val, country_val in order_ship_rows:
            s_float = float(ship_val or Decimal('0.00'))
            if _is_intl_order(country_val, ship_val):
                intl_sum += s_float
            else:
                dom_sum += s_float
        domestic_shipping_total = round(dom_sum, 2)
        international_shipping_total = round(intl_sum, 2)
        shipping_total = round(domestic_shipping_total + international_shipping_total, 2)
    else:
        if active_scope == 'stars':
            scope_filter_q = Q(items__item_id__in=star_item_ids)
        elif active_scope == 'high_margin':
            scope_filter_q = Q(items__item_id__in=high_margin_item_ids)
        else:
            scope_filter_q = _build_category_q(
                list(category_raw_map[active_scope]),
                prefix='items__item__category',
            )
        prorated_rows = (
            Order.objects.filter(id__in=scoped_order_ids_qs)
            .annotate(
                scope_rev=Sum('items__subtotal', filter=scope_filter_q),
                order_total_rev=Sum('items__subtotal'),
            )
            .values('shipping_cost', 'user__profile__country', 'scope_rev', 'order_total_rev')
        )
        dom_sum = 0.0
        intl_sum = 0.0
        for row in prorated_rows:
            ship_val = row['shipping_cost'] or Decimal('0.00')
            order_rev = float(row['order_total_rev'] or 0.0)
            scope_rev = float(row['scope_rev'] or 0.0)
            if order_rev <= 0.0 or scope_rev <= 0.0:
                continue
            prorated = float(ship_val) * (scope_rev / order_rev)
            if _is_intl_order(row.get('user__profile__country'), ship_val):
                intl_sum += prorated
            else:
                dom_sum += prorated
        domestic_shipping_total = round(dom_sum, 2)
        international_shipping_total = round(intl_sum, 2)
        shipping_total = round(domestic_shipping_total + international_shipping_total, 2)

    has_shipping_data = bool(shipping_total > 0)
    contribution_profit = round(revenue - cogs - shipping_total, 2)
    contribution_margin_pct = round((contribution_profit / revenue) * 100, 1) if revenue > 0 else 0.0

    # Abandoned / pending carts matching the active period and scope.
    pending_orders_qs = Order.objects.filter(status=OrderStatus.PENDING)
    pending_items_qs = OrderItem.objects.filter(order__status=OrderStatus.PENDING)
    if use_date_filter:
        pending_orders_qs = pending_orders_qs.filter(
            ordered_date__gte=start_dt,
            ordered_date__lte=end_dt,
        )
        pending_items_qs = pending_items_qs.filter(
            order__ordered_date__gte=start_dt,
            order__ordered_date__lte=end_dt,
        )

    if active_scope == 'stars':
        pending_items_qs = pending_items_qs.filter(item_id__in=star_item_ids)
        pending_orders_qs = pending_orders_qs.filter(
            id__in=pending_items_qs.values_list('order_id', flat=True).distinct()
        )
    elif active_scope == 'high_margin':
        pending_items_qs = pending_items_qs.filter(item_id__in=high_margin_item_ids)
        pending_orders_qs = pending_orders_qs.filter(
            id__in=pending_items_qs.values_list('order_id', flat=True).distinct()
        )
    elif cat_q is not None:
        pending_items_qs = pending_items_qs.filter(cat_q)
        pending_orders_qs = pending_orders_qs.filter(
            id__in=pending_items_qs.values_list('order_id', flat=True).distinct()
        )

    abandoned_carts_count = pending_orders_qs.count()
    abandoned_revenue = round(float(pending_items_qs.aggregate(s=Sum('subtotal'))['s'] or 0.0), 2)
    if abandoned_revenue == 0.0 and abandoned_carts_count > 0 and active_scope == 'all':
        abandoned_revenue = round(float(pending_orders_qs.aggregate(s=Sum('total'))['s'] or 0.0), 2)

    # First-time buyers: distinct buyers in scope with exactly 1 lifetime paid order.
    scoped_user_ids_qs = (
        scoped_items_qs.filter(order__user_id__isnull=False)
        .values_list('order__user_id', flat=True)
        .distinct()
    )
    first_time_buyers_count = (
        Order.objects.filter(
            user_id__in=scoped_user_ids_qs,
            status__in=paid_statuses,
        )
        .values('user_id')
        .annotate(cnt=Count('id'))
        .filter(cnt=1)
        .count()
    )

    result = {
        'revenue': revenue,
        'cogs': cogs,
        'gross_profit': gross_profit,
        'gross_margin_pct': gross_margin_pct,
        'contribution_profit': contribution_profit,
        'contribution_margin_pct': contribution_margin_pct,
        'orders_count': orders_count,
        'aov': aov,
        'shipping_total': shipping_total,
        'domestic_shipping_total': domestic_shipping_total,
        'international_shipping_total': international_shipping_total,
        'domestic_shipping': domestic_shipping_total,
        'international_shipping': international_shipping_total,
        'has_shipping_data': has_shipping_data,
        'has_domestic_shipping': bool(domestic_shipping_total > 0),
        'has_international_shipping': bool(international_shipping_total > 0),
        'abandoned_carts_count': abandoned_carts_count,
        'abandoned_revenue': abandoned_revenue,
        'first_time_buyers_count': first_time_buyers_count,
        'star_products_count': star_products_count,
        'active_scope': active_scope,
        'active_scope_label': active_scope_label,
        'active_period': period_key,
        'active_period_label': active_period_label,
        'scope_options': scope_options,
        'period_options': PERIOD_OPTIONS,
    }

    if use_cache and cache_key is not None:
        cache.set(cache_key, result, timeout=DASHBOARD_CACHE_TTL)

    return result


_HTML_TAG_RE = re.compile(r'<[^>]*>')


def _safe_excel_text(value) -> str:
    """Strip HTML tags and neutralize leading '=' formula injection."""
    if value is None:
        return ''
    text = _HTML_TAG_RE.sub('', str(value)).strip()
    if text.startswith('='):
        text = "'" + text
    return text


def _safe_float(value, default: float = 0.0) -> float:
    """Convert numeric input safely to float, rejecting booleans and invalid values."""
    if value is None or isinstance(value, bool):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _extract_shipping_total(data: dict):
    """Return shipping total if any shipping field is present, else None."""
    if not isinstance(data, dict):
        return None
    if 'shipping_total' in data and data['shipping_total'] is not None:
        return _safe_float(data['shipping_total'])
    if 'shipping' in data and data['shipping'] is not None:
        return _safe_float(data['shipping'])
    dom_present = 'domestic_shipping' in data or 'domestic_shipping_total' in data
    intl_present = 'international_shipping' in data or 'international_shipping_total' in data
    if dom_present or intl_present:
        dom = _safe_float(data.get('domestic_shipping', data.get('domestic_shipping_total', 0.0)))
        intl = _safe_float(data.get('international_shipping', data.get('international_shipping_total', 0.0)))
        return dom + intl
    return None


def _extract_shipping_split(data: dict) -> tuple[float, float]:
    """Return (domestic_shipping, international_shipping) rounded to cents."""
    if not isinstance(data, dict):
        return 0.0, 0.0
    dom_present = 'domestic_shipping' in data or 'domestic_shipping_total' in data or 'dom_shipping' in data
    intl_present = 'international_shipping' in data or 'international_shipping_total' in data or 'intl_shipping' in data
    if dom_present or intl_present:
        dom = _safe_float(data.get('domestic_shipping', data.get('domestic_shipping_total', data.get('dom_shipping', 0.0))))
        intl = _safe_float(data.get('international_shipping', data.get('international_shipping_total', data.get('intl_shipping', 0.0))))
        return round(dom, 2), round(intl, 2)
    total_ship = _extract_shipping_total(data)
    if total_ship is not None:
        return round(total_ship, 2), 0.0
    return 0.0, 0.0


def _resolve_pnl_snapshot(data: dict) -> dict:
    """
    Normalize a baseline or simulated P&L dictionary to strict Option A accounting:
    Contribution Profit = Net Revenue - COGS - Domestic Shipping - International Shipping.
    Accepts both contribution_* and legacy gross_* keys gracefully.
    """
    data = data if isinstance(data, dict) else {}
    revenue = round(_safe_float(data.get('revenue')), 2)
    cogs = round(_safe_float(data.get('cogs')), 2)
    dom_ship, intl_ship = _extract_shipping_split(data)
    shipping_total = round(dom_ship + intl_ship, 2)

    has_raw_components = any(
        k in data and data.get(k) is not None
        for k in (
            'revenue',
            'cogs',
            'domestic_shipping',
            'domestic_shipping_total',
            'dom_shipping',
            'international_shipping',
            'international_shipping_total',
            'intl_shipping',
            'shipping_total',
            'shipping',
        )
    )
    raw_cp = data.get('contribution_profit')
    raw_gp = data.get('gross_profit')
    if raw_cp is not None and not isinstance(raw_cp, bool):
        contribution_profit = round(_safe_float(raw_cp), 2)
    elif has_raw_components:
        contribution_profit = round(revenue - cogs - dom_ship - intl_ship, 2)
    elif raw_gp is not None and not isinstance(raw_gp, bool):
        contribution_profit = round(_safe_float(raw_gp), 2)
    else:
        contribution_profit = 0.0

    raw_cm = data.get('contribution_margin_pct')
    raw_gm = data.get('gross_margin_pct')
    if raw_cm is not None and not isinstance(raw_cm, bool):
        contribution_margin_pct = round(_safe_float(raw_cm), 1)
    elif revenue > 0:
        contribution_margin_pct = round((contribution_profit / revenue) * 100.0, 1)
    elif raw_gm is not None and not isinstance(raw_gm, bool):
        contribution_margin_pct = round(_safe_float(raw_gm), 1)
    else:
        contribution_margin_pct = 0.0

    return {
        'revenue': revenue,
        'cogs': cogs,
        'domestic_shipping': dom_ship,
        'international_shipping': intl_ship,
        'shipping_total': shipping_total,
        'contribution_profit': contribution_profit,
        'contribution_margin_pct': contribution_margin_pct,
    }


def _extract_assumptions(payload: dict) -> dict:
    """Return assumptions dict from either 'assumptions' or 'levers' key."""
    if isinstance(payload.get('assumptions'), dict):
        return payload['assumptions']
    if isinstance(payload.get('levers'), dict):
        return payload['levers']
    return {}


def _extract_lever_rows(assumptions: dict) -> list[tuple[str, float]]:
    """Return standardized (label, pct_value) tuples for the 7 Scenario Lab levers."""
    a = assumptions if isinstance(assumptions, dict) else {}
    return [
        ('Price / Promo Adjustment', _safe_float(a.get('price', 0.0))),
        ('Expected Volume Impact', _safe_float(a.get('volume', 0.0))),
        ('Supplier COGS', _safe_float(a.get('cogs', 0.0))),
        ('Domestic Carrier Cost', _safe_float(a.get('domestic_shipping', a.get('dom_shipping', 0.0)))),
        ('International Carrier Cost', _safe_float(a.get('international_shipping', a.get('intl_shipping', 0.0)))),
        ('Checkout Recovery', _safe_float(a.get('recovery', 0.0))),
        ('First-Time Buyer Repeat Lift', _safe_float(a.get('repeat', 0.0))),
    ]


def _extract_guardrail_items(payload: dict) -> list[tuple[str, str]]:
    """Normalize guardrails list into (severity, plain_text) tuples."""
    raw = payload.get('guardrails')
    if not isinstance(raw, list):
        return []
    items = []
    for entry in raw:
        if isinstance(entry, dict):
            sev = str(entry.get('severity') or entry.get('level') or entry.get('type') or 'info').strip().lower()
            parts = []
            title = _safe_excel_text(entry.get('title'))
            msg = _safe_excel_text(entry.get('message') or entry.get('text') or entry.get('body'))
            if title and msg:
                parts.append(f"{title}: {msg}")
            elif msg:
                parts.append(msg)
            elif title:
                parts.append(title)
            text = ' '.join(parts).strip()
        else:
            sev = 'info'
            text = _safe_excel_text(entry)
        if text:
            items.append((sev, text))
    return items


def _auto_fit_columns(ws, min_width: int = 12, max_width: int = 46) -> None:
    """Auto-fit worksheet column widths ignoring multi-column merged banner cells."""
    merged_multi_coords = set()
    for rng in ws.merged_cells.ranges:
        if rng.max_col > rng.min_col:
            for r in range(rng.min_row, rng.max_row + 1):
                for c in range(rng.min_col, rng.max_col + 1):
                    merged_multi_coords.add((r, c))

    for col_idx in range(1, ws.max_column + 1):
        max_len = 0
        for row_idx in range(1, ws.max_row + 1):
            if (row_idx, col_idx) in merged_multi_coords:
                continue
            cell = ws.cell(row=row_idx, column=col_idx)
            if cell.value is None:
                continue
            val_str = str(cell.value)
            if cell.number_format and '$' in cell.number_format and isinstance(cell.value, (int, float)):
                val_str = f"${cell.value:,.2f}"
            elif cell.number_format and '%' in cell.number_format and isinstance(cell.value, (int, float)):
                if '"%"' in cell.number_format:
                    val_str = f"{cell.value:.1f}%"
                else:
                    val_str = f"{cell.value * 100:.1f}%"
            line_len = max((len(part) for part in val_str.splitlines()), default=0)
            if line_len > max_len:
                max_len = line_len
        ws.column_dimensions[get_column_letter(col_idx)].width = max(
            min_width, min(max_width, max_len + 3)
        )


def export_scenario_to_excel(payload: dict) -> HttpResponse:
    """
    Build and return a formatted multi-sheet Excel (.xlsx) report for the
    active Scenario Lab simulation and optional saved comparison scenarios.
    """
    payload = payload if isinstance(payload, dict) else {}

    wb = Workbook()
    ws = wb.active
    ws.title = 'Scenario Summary'
    ws.views.sheetView[0].showGridLines = True

    # Shared executive styling tokens
    header_fill = PatternFill(start_color='17171D', end_color='17171D', fill_type='solid')
    section_fill = PatternFill(start_color='1F2937', end_color='1F2937', fill_type='solid')
    meta_label_fill = PatternFill(start_color='F3F4F6', end_color='F3F4F6', fill_type='solid')
    zebra_fill = PatternFill(start_color='F8FAFC', end_color='F8FAFC', fill_type='solid')
    accent_row_fill = PatternFill(start_color='EEF2FF', end_color='EEF2FF', fill_type='solid')

    title_font = Font(name='Calibri', size=15, bold=True, color='FFFFFF')
    section_font = Font(name='Calibri', size=11, bold=True, color='FFFFFF')
    header_font = Font(name='Calibri', size=10, bold=True, color='FFFFFF')
    label_font = Font(name='Calibri', size=10, bold=True, color='111827')
    body_font = Font(name='Calibri', size=10, color='111827')
    body_bold_font = Font(name='Calibri', size=10, bold=True, color='111827')
    muted_font = Font(name='Calibri', size=10, italic=True, color='6B7280')

    thin_side = Side(style='thin', color='D1D5DB')
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    align_left = Alignment(horizontal='left', vertical='center')
    align_right = Alignment(horizontal='right', vertical='center')
    align_center = Alignment(horizontal='center', vertical='center')
    align_wrap = Alignment(horizontal='left', vertical='center', wrap_text=True)

    # Title Banner
    ws.merge_cells('A1:E1')
    title_cell = ws['A1']
    title_cell.value = 'Scenario Lab — What-If P&L Summary'
    title_cell.fill = header_fill
    title_cell.font = title_font
    title_cell.alignment = Alignment(horizontal='left', vertical='center', indent=1)
    ws.row_dimensions[1].height = 30

    # Metadata Block
    scenario_name = _safe_excel_text(payload.get('scenario_name') or 'Active Scenario')
    scope_label = _safe_excel_text(payload.get('scope_label') or payload.get('scope') or 'All Store')
    period_label = _safe_excel_text(payload.get('period_label') or payload.get('period') or 'Last 12 Months')
    exported_at = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    meta_rows = [
        ('Scenario Name', scenario_name),
        ('Scope', scope_label),
        ('Baseline Period', period_label),
        ('Exported At', exported_at),
    ]
    row = 3
    for label, val in meta_rows:
        lbl_cell = ws.cell(row=row, column=1, value=label)
        lbl_cell.font = label_font
        lbl_cell.fill = meta_label_fill
        lbl_cell.alignment = align_left
        lbl_cell.border = cell_border

        ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=5)
        val_cell = ws.cell(row=row, column=2, value=val)
        val_cell.font = body_font
        val_cell.alignment = align_left
        for c in range(2, 6):
            ws.cell(row=row, column=c).border = cell_border
        ws.row_dimensions[row].height = 20
        row += 1

    # Lever Assumptions Section
    row += 1
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
    sec_cell = ws.cell(row=row, column=1, value='Lever Assumptions')
    sec_cell.font = section_font
    sec_cell.fill = section_fill
    sec_cell.alignment = Alignment(horizontal='left', vertical='center', indent=1)
    for c in range(1, 3):
        ws.cell(row=row, column=c).fill = section_fill
        ws.cell(row=row, column=c).border = cell_border
    ws.row_dimensions[row].height = 22
    row += 1

    for col_idx, text in ((1, 'Lever'), (2, 'Setting')):
        hc = ws.cell(row=row, column=col_idx, value=text)
        hc.font = header_font
        hc.fill = header_fill
        hc.alignment = align_left if col_idx == 1 else align_right
        hc.border = cell_border
    ws.row_dimensions[row].height = 20
    row += 1

    assumptions = _extract_assumptions(payload)
    lever_defs = _extract_lever_rows(assumptions)
    for idx, (lever_name, raw_val) in enumerate(lever_defs):
        fill = zebra_fill if idx % 2 == 1 else None
        c1 = ws.cell(row=row, column=1, value=lever_name)
        c1.font = body_font
        c1.alignment = align_left
        c1.border = cell_border
        c2 = ws.cell(row=row, column=2, value=_safe_float(raw_val) / 100.0)
        c2.font = body_font
        c2.alignment = align_right
        c2.number_format = '0.0%;-0.0%;0.0%'
        c2.border = cell_border
        if fill:
            c1.fill = fill
            c2.fill = fill
        ws.row_dimensions[row].height = 19
        row += 1

    # Baseline vs. Simulated P&L Section (Option A: Contribution Profit)
    row += 1
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=5)
    pnl_sec = ws.cell(row=row, column=1, value='Baseline vs. Simulated P&L (Option A)')
    pnl_sec.font = section_font
    pnl_sec.fill = section_fill
    pnl_sec.alignment = Alignment(horizontal='left', vertical='center', indent=1)
    for c in range(1, 6):
        ws.cell(row=row, column=c).fill = section_fill
        ws.cell(row=row, column=c).border = cell_border
    ws.row_dimensions[row].height = 22
    row += 1

    pnl_headers = ['Metric', 'Baseline', 'Simulated', 'Delta ($ / pp)', 'Delta (%)']
    for col_idx, text in enumerate(pnl_headers, start=1):
        hc = ws.cell(row=row, column=col_idx, value=text)
        hc.font = header_font
        hc.fill = header_fill
        hc.alignment = align_left if col_idx == 1 else align_right
        hc.border = cell_border
    ws.row_dimensions[row].height = 20
    row += 1

    base_pnl = _resolve_pnl_snapshot(payload.get('baseline'))
    sim_pnl = _resolve_pnl_snapshot(payload.get('simulated'))

    def _pct_change(base_val: float, sim_val: float):
        if base_val == 0:
            return 0.0 if sim_val == 0 else None
        return (sim_val - base_val) / abs(base_val)

    pnl_rows = [
        ('Net Revenue', base_pnl['revenue'], sim_pnl['revenue'], 'currency', False),
        ('COGS', base_pnl['cogs'], sim_pnl['cogs'], 'currency', False),
        ('Domestic Carrier Cost', base_pnl['domestic_shipping'], sim_pnl['domestic_shipping'], 'currency', False),
        ('International Carrier Cost', base_pnl['international_shipping'], sim_pnl['international_shipping'], 'currency', False),
        ('Contribution Profit', base_pnl['contribution_profit'], sim_pnl['contribution_profit'], 'currency', True),
        ('Contribution Margin (%)', base_pnl['contribution_margin_pct'], sim_pnl['contribution_margin_pct'], 'margin_pct', False),
    ]

    for idx, (metric, base_val, sim_val, kind, highlight) in enumerate(pnl_rows):
        row_fill = accent_row_fill if highlight else (zebra_fill if idx % 2 == 1 else None)
        row_font = body_bold_font if highlight else body_font

        c_metric = ws.cell(row=row, column=1, value=metric)
        if kind == 'currency':
            delta_val = round(sim_val - base_val, 2)
            delta_pct = _pct_change(base_val, sim_val)
            c_base = ws.cell(row=row, column=2, value=base_val)
            c_sim = ws.cell(row=row, column=3, value=sim_val)
            c_delta = ws.cell(row=row, column=4, value=delta_val)
            c_base.number_format = '$#,##0.00'
            c_sim.number_format = '$#,##0.00'
            c_delta.number_format = '+$#,##0.00;-$#,##0.00;$0.00'
        else:
            base_pct_rounded = round(base_val, 1)
            sim_pct_rounded = round(sim_val, 1)
            delta_pp = round(sim_pct_rounded - base_pct_rounded, 1)
            delta_pct = _pct_change(base_pct_rounded, sim_pct_rounded)
            c_base = ws.cell(row=row, column=2, value=base_pct_rounded / 100.0)
            c_sim = ws.cell(row=row, column=3, value=sim_pct_rounded / 100.0)
            c_delta = ws.cell(row=row, column=4, value=delta_pp)
            c_base.number_format = '0.0%'
            c_sim.number_format = '0.0%'
            c_delta.number_format = '+0.0" pp";-0.0" pp";0.0" pp"'
        c_dpct = ws.cell(row=row, column=5, value=delta_pct)
        c_dpct.number_format = '+0.0%;-0.0%;0.0%' if delta_pct is not None else '@'

        for col_idx, cell in enumerate((c_metric, c_base, c_sim, c_delta, c_dpct), start=1):
            cell.font = row_font
            cell.alignment = align_left if col_idx == 1 else align_right
            cell.border = cell_border
            if row_fill:
                cell.fill = row_fill
        ws.row_dimensions[row].height = 20
        row += 1

    # Decision Guardrails Section
    row += 1
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=5)
    guard_sec = ws.cell(row=row, column=1, value='Decision Guardrails')
    guard_sec.font = section_font
    guard_sec.fill = section_fill
    guard_sec.alignment = Alignment(horizontal='left', vertical='center', indent=1)
    for c in range(1, 6):
        ws.cell(row=row, column=c).fill = section_fill
        ws.cell(row=row, column=c).border = cell_border
    ws.row_dimensions[row].height = 22
    row += 1

    raw_guardrails = payload.get('guardrails')
    guardrails = [
        _safe_excel_text(item)
        for item in (raw_guardrails if isinstance(raw_guardrails, list) else [])
        if _safe_excel_text(item)
    ]
    if guardrails:
        for idx, text in enumerate(guardrails):
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=5)
            gc = ws.cell(row=row, column=1, value=text)
            gc.font = body_font
            gc.alignment = align_wrap
            fill = zebra_fill if idx % 2 == 1 else None
            for c in range(1, 6):
                ws.cell(row=row, column=c).border = cell_border
                if fill:
                    ws.cell(row=row, column=c).fill = fill
            ws.row_dimensions[row].height = 22
            row += 1
    else:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=5)
        gc = ws.cell(row=row, column=1, value='No active guardrail warnings.')
        gc.font = muted_font
        gc.alignment = align_left
        for c in range(1, 6):
            ws.cell(row=row, column=c).border = cell_border
        ws.row_dimensions[row].height = 20

    _auto_fit_columns(ws, min_width=12, max_width=46)

    # Sheet 2: Saved Comparison (only created when saved_scenarios is non-empty list)
    saved_scenarios = payload.get('saved_scenarios')
    if isinstance(saved_scenarios, list) and len(saved_scenarios) > 0:
        ws_cmp = wb.create_sheet(title='Saved Comparison')
        ws_cmp.views.sheetView[0].showGridLines = True
        ws_cmp.freeze_panes = 'A2'

        cmp_headers = [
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
        ]
        for col_idx, text in enumerate(cmp_headers, start=1):
            hc = ws_cmp.cell(row=1, column=col_idx, value=text)
            hc.font = header_font
            hc.fill = header_fill
            hc.alignment = align_left if col_idx <= 3 else align_center
            hc.border = cell_border
        ws_cmp.row_dimensions[1].height = 24

        for r_offset, scen in enumerate(saved_scenarios):
            if not isinstance(scen, dict):
                continue
            r_idx = 2 + r_offset
            s_assump = scen.get('assumptions') if isinstance(scen.get('assumptions'), dict) else {}
            s_sim = (
                scen.get('simulated') if isinstance(scen.get('simulated'), dict)
                else (scen.get('results') if isinstance(scen.get('results'), dict) else (scen.get('metrics') if isinstance(scen.get('metrics'), dict) else {}))
            )

            s_rev = round(_safe_float(scen.get('revenue', s_sim.get('revenue', 0.0))), 2)
            s_profit = round(_safe_float(
                scen.get(
                    'contribution_profit',
                    scen.get(
                        'gross_profit',
                        s_sim.get('contribution_profit', s_sim.get('gross_profit', 0.0)),
                    ),
                )
            ), 2)
            s_margin_pct = round(_safe_float(
                scen.get(
                    'contribution_margin_pct',
                    scen.get(
                        'gross_margin_pct',
                        s_sim.get('contribution_margin_pct', s_sim.get('gross_margin_pct', 0.0)),
                    ),
                )
            ), 1)
            s_delta_profit = round(_safe_float(
                scen.get('profit_delta', scen.get('delta_profit', s_sim.get('profit_delta', 0.0)))
            ), 2)
            s_delta_pct = _safe_float(
                scen.get('profit_delta_pct', scen.get('delta_profit_pct', s_sim.get('profit_delta_pct', 0.0)))
            )

            row_values = [
                _safe_excel_text(scen.get('name') or scen.get('scenario_name') or f'Scenario {r_offset + 1}'),
                _safe_excel_text(scen.get('scope_label') or scen.get('scope') or 'All Store'),
                _safe_excel_text(scen.get('period_label') or scen.get('period') or 'Last 12 Months'),
                s_rev,
                s_profit,
                s_margin_pct / 100.0,
                s_delta_profit,
                s_delta_pct / 100.0,
                _safe_float(s_assump.get('price', scen.get('price', 0.0))) / 100.0,
                _safe_float(s_assump.get('volume', scen.get('volume', 0.0))) / 100.0,
                _safe_float(s_assump.get('cogs', scen.get('cogs', 0.0))) / 100.0,
                _safe_float(s_assump.get('domestic_shipping', s_assump.get('dom_shipping', scen.get('domestic_shipping', scen.get('dom_shipping', 0.0))))) / 100.0,
                _safe_float(s_assump.get('international_shipping', s_assump.get('intl_shipping', scen.get('international_shipping', scen.get('intl_shipping', 0.0))))) / 100.0,
                _safe_float(s_assump.get('recovery', scen.get('recovery', 0.0))) / 100.0,
                _safe_float(s_assump.get('repeat', scen.get('repeat', 0.0))) / 100.0,
            ]

            row_fill = zebra_fill if r_offset % 2 == 1 else None
            for col_idx, val in enumerate(row_values, start=1):
                cell = ws_cmp.cell(row=r_idx, column=col_idx, value=val)
                cell.font = body_font
                cell.border = cell_border
                if row_fill:
                    cell.fill = row_fill
                if col_idx <= 3:
                    cell.alignment = align_left
                elif col_idx in (4, 5):
                    cell.alignment = align_right
                    cell.number_format = '$#,##0.00'
                elif col_idx == 7:
                    cell.alignment = align_right
                    cell.number_format = '+$#,##0.00;-$#,##0.00;$0.00'
                elif col_idx == 8:
                    cell.alignment = align_right
                    cell.number_format = '+0.0%;-0.0%;0.0%'
                else:
                    cell.alignment = align_right
                    cell.number_format = '0.0%'
            ws_cmp.row_dimensions[r_idx].height = 20

        _auto_fit_columns(ws_cmp, min_width=12, max_width=46)

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    file_name = f"scenario_lab_report_{timestamp}.xlsx"
    response = HttpResponse(
        buffer.getvalue(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename="{file_name}"'
    return response


# ---------------------------------------------------------------------------
# PDF Executive Brief Export (ReportLab — Single-page A4 Light Mode)
# ---------------------------------------------------------------------------

def _safe_pdf_text(value) -> str:
    """Strip HTML tags and normalize non-WinAnsi characters for built-in PDF fonts."""
    if value is None:
        return ''
    text = _HTML_TAG_RE.sub('', str(value)).strip()
    replacements = {
        '\u2212': '-',   # minus sign
        '\u2192': '->',  # right arrow
        '\u2190': '<-',  # left arrow
        '\u2014': '-',   # keep clean spacing in Helvetica
        '\u2013': '-',
        '\u00a0': ' ',
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    # Collapse internal whitespace and guarantee cp1252 compatibility.
    text = re.sub(r'\s+', ' ', text)
    return text.encode('cp1252', errors='replace').decode('cp1252')


def _fmt_currency(value: float, show_sign: bool = False) -> str:
    """Format exact currency with two decimal places."""
    if show_sign:
        if abs(value) < 0.005:
            return '$0.00'
        sign = '+' if value > 0 else '-'
        return f"{sign}${abs(value):,.2f}"
    if value < 0:
        return f"-${abs(value):,.2f}"
    return f"${value:,.2f}"


def _fmt_compact_currency(value: float, show_sign: bool = False) -> str:
    """Format compact currency labels for waterfall bars (e.g. $4.1M, +$345k, -$120k)."""
    abs_val = abs(value)
    if show_sign:
        if abs_val < 0.5:
            return '$0'
        sign = '+' if value > 0 else '-'
    else:
        sign = '-' if value < -0.5 else ''

    if abs_val >= 1_000_000:
        return f"{sign}${abs_val / 1_000_000:.1f}M"
    if abs_val >= 1_000:
        if abs_val >= 100_000:
            return f"{sign}${abs_val / 1_000:.0f}k"
        return f"{sign}${abs_val / 1_000:.1f}k"
    return f"{sign}${abs_val:.0f}"


def _fmt_pct(value: float, show_sign: bool = False) -> str:
    if show_sign:
        if abs(value) < 0.05:
            return '0.0%'
        sign = '+' if value > 0 else '-'
        return f"{sign}{abs(value):.1f}%"
    return f"{value:.1f}%"


def _fmt_pp(value: float) -> str:
    if abs(value) < 0.05:
        return '0.0 pp'
    sign = '+' if value > 0 else '-'
    return f"{sign}{abs(value):.1f} pp"


def _wrap_axis_label(label: str, max_chars: int = 12) -> list[str]:
    """Wrap short waterfall X-axis labels onto at most 2 clean lines."""
    clean = _safe_pdf_text(label)
    if len(clean) <= max_chars:
        return [clean]
    words = clean.split()
    if len(words) == 1:
        return [clean[:max_chars - 1] + '.']
    line1, line2 = '', ''
    for w in words:
        candidate = f"{line1} {w}".strip()
        if len(candidate) <= max_chars or not line1:
            line1 = candidate
        else:
            line2 = f"{line2} {w}".strip()
    if len(line2) > max_chars + 2:
        line2 = line2[:max_chars + 1] + '.'
    return [line1, line2] if line2 else [line1]


def _build_waterfall_steps(payload: dict, base_profit: float, sim_profit: float) -> list[dict]:
    """Normalize waterfall_steps from payload or fall back to 3-step summary bridge."""
    raw_steps = payload.get('waterfall_steps')
    parsed = []
    if isinstance(raw_steps, list):
        for step in raw_steps:
            if not isinstance(step, dict):
                continue
            label = _safe_pdf_text(step.get('label') or step.get('name') or '')
            value = _safe_float(step.get('value', 0.0))
            kind = str(step.get('kind') or step.get('type') or 'delta').strip().lower()
            if kind not in ('baseline', 'delta', 'total'):
                kind = 'delta'
            if not label:
                label = kind.title()
            parsed.append({'label': label, 'value': value, 'kind': kind})
    if len(parsed) >= 2:
        return parsed

    net_delta = round(sim_profit - base_profit, 2)
    return [
        {'label': 'Baseline', 'value': base_profit, 'kind': 'baseline'},
        {'label': 'Net Change', 'value': net_delta, 'kind': 'delta'},
        {'label': 'Simulated', 'value': sim_profit, 'kind': 'total'},
    ]


def _build_pdf_waterfall_drawing(
    steps: list[dict],
    width: float,
    height: float,
    base_profit: float,
) -> Drawing:
    """
    Build a light-mode ReportLab vector waterfall chart on #FFFFFF background
    with dark #111827/#4B5563 typography and unified semantic bar colors.
    """
    col_white = colors.HexColor('#FFFFFF')
    col_border = colors.HexColor('#E5E7EB')
    col_grid = colors.HexColor('#F1F5F9')
    col_zero = colors.HexColor('#94A3B8')
    col_connector = colors.HexColor('#CBD5E1')
    col_baseline = colors.HexColor('#64748B')
    col_positive = colors.HexColor('#059669')
    col_negative = colors.HexColor('#DC2626')
    col_accent = colors.HexColor('#2563EB')
    col_text = colors.HexColor('#111827')
    col_muted = colors.HexColor('#4B5563')

    drawing = Drawing(width, height)
    drawing.add(Rect(0, 0, width, height, fillColor=col_white, strokeColor=col_border, strokeWidth=0.75, rx=4, ry=4))

    pad_left = 48.0
    pad_right = 18.0
    pad_top = 24.0
    pad_bottom = 34.0
    plot_x = pad_left
    plot_y = pad_bottom
    plot_w = width - pad_left - pad_right
    plot_h = height - pad_top - pad_bottom

    # Compute bar intervals (start, end, display_value, kind, label)
    intervals = []
    running = 0.0
    ref_baseline = base_profit
    has_baseline_step = False
    for step in steps:
        kind = step['kind']
        val = step['value']
        if kind == 'baseline':
            start, end = 0.0, val
            running = val
            ref_baseline = val
            has_baseline_step = True
        elif kind == 'total':
            start, end = 0.0, val
            running = val
        else:
            start, end = running, running + val
            running = end
        intervals.append((start, end, val, kind, step['label']))

    all_vals = [0.0]
    for start, end, _, _, _ in intervals:
        all_vals.extend([start, end])
    min_val = min(all_vals)
    max_val = max(all_vals)
    span = max_val - min_val
    if span <= 0.01:
        span = max(abs(max_val), 100.0)
        min_val = min(0.0, min_val - span * 0.2)
        max_val = max_val + span * 0.35
    else:
        max_val = max_val + span * 0.16
        min_val = min_val - (span * 0.16 if min_val < 0 else 0.0)

    def y_pos(v: float) -> float:
        return plot_y + ((v - min_val) / (max_val - min_val)) * plot_h

    # Subtle horizontal gridlines + Y-axis tick labels
    num_ticks = 4
    for i in range(num_ticks + 1):
        t_val = min_val + (i / num_ticks) * (max_val - min_val)
        yy = y_pos(t_val)
        drawing.add(Line(plot_x, yy, plot_x + plot_w, yy, strokeColor=col_grid, strokeWidth=0.6))
        drawing.add(
            String(
                plot_x - 6,
                yy - 2.5,
                _fmt_compact_currency(t_val),
                fontName='Helvetica',
                fontSize=6.8,
                fillColor=col_muted,
                textAnchor='end',
            )
        )

    # Zero axis baseline
    y_zero = y_pos(0.0)
    drawing.add(Line(plot_x, y_zero, plot_x + plot_w, y_zero, strokeColor=col_zero, strokeWidth=0.8))

    n = len(intervals)
    slot_w = plot_w / max(n, 1)
    bar_w = min(56.0, slot_w * 0.56)

    prev_bar_right = None
    prev_end_y = None
    for idx, (start, end, val, kind, label) in enumerate(intervals):
        cx = plot_x + slot_w * (idx + 0.5)
        bx = cx - bar_w / 2.0
        y1 = y_pos(start)
        y2 = y_pos(end)
        rect_y = min(y1, y2)
        rect_h = max(abs(y2 - y1), 1.6)

        if kind == 'baseline' or (kind == 'total' and idx == 0 and len(intervals) > 1):
            bar_color = col_baseline
            lbl_text = _fmt_compact_currency(val, show_sign=False)
            lbl_color = col_text
        elif kind == 'total':
            if not has_baseline_step and idx > 0:
                ref_baseline = intervals[0][1]
            if abs(val - ref_baseline) < 0.005:
                bar_color = col_accent
            elif val > ref_baseline:
                bar_color = col_positive
            else:
                bar_color = col_negative
            lbl_text = _fmt_compact_currency(val, show_sign=False)
            lbl_color = col_text
        else:
            if abs(val) < 0.005:
                bar_color = col_baseline
                lbl_color = col_muted
            elif val > 0:
                bar_color = col_positive
                lbl_color = col_positive
            else:
                bar_color = col_negative
                lbl_color = col_negative
            lbl_text = _fmt_compact_currency(val, show_sign=True)

        # Dashed connector from previous bar's ending level
        if prev_bar_right is not None and prev_end_y is not None:
            drawing.add(
                Line(
                    prev_bar_right,
                    prev_end_y,
                    bx,
                    prev_end_y,
                    strokeColor=col_connector,
                    strokeWidth=0.8,
                    strokeDashArray=[3, 2],
                )
            )

        drawing.add(Rect(bx, rect_y, bar_w, rect_h, fillColor=bar_color, strokeColor=None, rx=1.5, ry=1.5))

        # Value label positioned above positive/upward bars or below downward bars
        is_down = end < start or (kind in ('baseline', 'total') and val < 0)
        if is_down:
            val_y = rect_y - 9.0
            if val_y < plot_y + 2:
                val_y = rect_y + rect_h + 4.0
        else:
            val_y = rect_y + rect_h + 4.0
            if val_y > plot_y + plot_h + 8:
                val_y = rect_y - 9.0

        drawing.add(
            String(
                cx,
                val_y,
                lbl_text,
                fontName='Helvetica-Bold',
                fontSize=7.2 if n <= 7 else 6.4,
                fillColor=lbl_color,
                textAnchor='middle',
            )
        )

        # X-axis category label (up to 2 lines)
        max_chars = 14 if n <= 5 else (11 if n <= 8 else 9)
        wrapped = _wrap_axis_label(label, max_chars=max_chars)
        label_start_y = plot_y - 11.0
        for line_idx, line_text in enumerate(wrapped):
            drawing.add(
                String(
                    cx,
                    label_start_y - line_idx * 8.5,
                    line_text,
                    fontName='Helvetica',
                    fontSize=6.8 if n <= 7 else 6.0,
                    fillColor=col_muted,
                    textAnchor='middle',
                )
            )

        prev_bar_right = bx + bar_w
        prev_end_y = y2

    return drawing


def export_scenario_to_pdf(payload: dict) -> HttpResponse:
    """
    Build and return a single-page A4 light-mode executive PDF brief for the
    active Scenario Lab simulation, including reconciled Option A P&L, lever
    assumptions, guardrails, and a vector ReportLab waterfall chart.
    """
    payload = payload if isinstance(payload, dict) else {}

    page_w, page_h = A4
    margin_x = 34.0
    content_w = page_w - 2 * margin_x

    # Light-mode executive palette
    c_white = colors.HexColor('#FFFFFF')
    c_tint = colors.HexColor('#F8FAFC')
    c_accent_tint = colors.HexColor('#EFF6FF')
    c_ink = colors.HexColor('#111827')
    c_secondary = colors.HexColor('#4B5563')
    c_muted = colors.HexColor('#64748B')
    c_hairline = colors.HexColor('#E5E7EB')
    c_accent = colors.HexColor('#2563EB')
    c_pos = colors.HexColor('#059669')
    c_neg = colors.HexColor('#DC2626')
    c_warn = colors.HexColor('#D97706')

    scenario_name = _safe_pdf_text(payload.get('scenario_name') or payload.get('name') or 'Active Scenario')
    scope_label = _safe_pdf_text(payload.get('scope_label') or payload.get('scope') or 'All Store')
    period_label = _safe_pdf_text(payload.get('period_label') or payload.get('period') or 'Last 12 Months')
    export_date = datetime.now().strftime('%Y-%m-%d')

    base_pnl = _resolve_pnl_snapshot(payload.get('baseline'))
    sim_pnl = _resolve_pnl_snapshot(payload.get('simulated'))
    assumptions = _extract_assumptions(payload)
    lever_rows = _extract_lever_rows(assumptions)
    guardrails = _extract_guardrail_items(payload)
    waterfall_steps = _build_waterfall_steps(
        payload,
        base_pnl['contribution_profit'],
        sim_pnl['contribution_profit'],
    )

    def _delta_pct_str(base_val: float, sim_val: float) -> str:
        if abs(base_val) < 0.005:
            return '0.0%' if abs(sim_val) < 0.005 else 'N/A'
        return _fmt_pct(((sim_val - base_val) / abs(base_val)) * 100.0, show_sign=True)

    rev_delta = round(sim_pnl['revenue'] - base_pnl['revenue'], 2)
    cp_delta = round(sim_pnl['contribution_profit'] - base_pnl['contribution_profit'], 2)
    base_margin = round(base_pnl['contribution_margin_pct'], 1)
    sim_margin = round(sim_pnl['contribution_margin_pct'], 1)
    margin_delta_pp = round(sim_margin - base_margin, 1)

    buffer = io.BytesIO()
    pdf = pdf_canvas.Canvas(buffer, pagesize=A4)
    pdf.setTitle(f'Scenario Lab Brief - {scenario_name}')
    pdf.setAuthor('Analytics Portal - Scenario Lab')

    # Solid white page background
    pdf.setFillColor(c_white)
    pdf.rect(0, 0, page_w, page_h, stroke=0, fill=1)

    # 1. Top Header Bar
    pdf.setFillColor(c_accent)
    pdf.rect(0, page_h - 6, page_w, 6, stroke=0, fill=1)

    header_bottom_y = page_h - 82
    pdf.setFillColor(c_tint)
    pdf.rect(0, header_bottom_y, page_w, 76, stroke=0, fill=1)
    pdf.setStrokeColor(c_hairline)
    pdf.setLineWidth(0.8)
    pdf.line(0, header_bottom_y, page_w, header_bottom_y)

    pdf.setFillColor(c_ink)
    pdf.setFont('Helvetica-Bold', 16.5)
    pdf.drawString(margin_x, page_h - 32, 'Scenario Lab - Executive P&L Brief')

    pdf.setFillColor(c_accent)
    pdf.setFont('Helvetica-Bold', 10.5)
    display_name = scenario_name if len(scenario_name) <= 52 else scenario_name[:50] + '..'
    pdf.drawString(margin_x, page_h - 50, display_name)

    pdf.setFillColor(c_secondary)
    pdf.setFont('Helvetica', 8.0)
    pdf.drawString(margin_x, page_h - 65, 'Option A Accounting  |  Contribution Profit = Net Revenue - COGS - Carrier Cost')

    meta_x_lbl = page_w - margin_x - 165
    meta_x_val = page_w - margin_x
    meta_items = [
        ('Scope:', scope_label[:26]),
        ('Baseline Period:', period_label[:26]),
        ('Export Date:', export_date),
    ]
    meta_y = page_h - 32
    for lbl, val in meta_items:
        pdf.setFillColor(c_muted)
        pdf.setFont('Helvetica-Bold', 7.6)
        pdf.drawString(meta_x_lbl, meta_y, lbl)
        pdf.setFillColor(c_ink)
        pdf.setFont('Helvetica', 7.8)
        pdf.drawRightString(meta_x_val, meta_y, val)
        meta_y -= 15.0

    # 2. Headline KPI Strip (3 equal cards)
    kpi_top_y = header_bottom_y - 16
    kpi_h = 64.0
    kpi_gap = 10.0
    kpi_w = (content_w - 2 * kpi_gap) / 3.0
    kpi_y = kpi_top_y - kpi_h

    def _semantic_color(delta_val: float, invert: bool = False):
        if abs(delta_val) < 0.005:
            return c_muted
        is_good = delta_val < 0 if invert else delta_val > 0
        return c_pos if is_good else c_neg

    kpi_cards = [
        (
            'SIMULATED NET REVENUE',
            _fmt_currency(sim_pnl['revenue']),
            f"{_fmt_currency(rev_delta, show_sign=True)} ({_delta_pct_str(base_pnl['revenue'], sim_pnl['revenue'])}) vs baseline",
            _semantic_color(rev_delta),
        ),
        (
            'SIMULATED CONTRIBUTION PROFIT',
            _fmt_currency(sim_pnl['contribution_profit']),
            f"{_fmt_currency(cp_delta, show_sign=True)} ({_delta_pct_str(base_pnl['contribution_profit'], sim_pnl['contribution_profit'])}) vs baseline",
            _semantic_color(cp_delta),
        ),
        (
            'CONTRIBUTION MARGIN',
            f"{base_margin:.1f}% -> {sim_margin:.1f}%",
            f"{_fmt_pp(margin_delta_pp)} vs baseline margin",
            _semantic_color(margin_delta_pp),
        ),
    ]

    for idx, (label, big_val, sub_val, sub_col) in enumerate(kpi_cards):
        cx = margin_x + idx * (kpi_w + kpi_gap)
        pdf.setFillColor(c_tint)
        pdf.setStrokeColor(c_hairline)
        pdf.setLineWidth(0.75)
        pdf.roundRect(cx, kpi_y, kpi_w, kpi_h, 4, stroke=1, fill=1)

        # Thin left accent bar on middle primary KPI
        if idx == 1:
            pdf.setFillColor(c_accent)
            pdf.rect(cx, kpi_y + 1, 2.5, kpi_h - 2, stroke=0, fill=1)

        pdf.setFillColor(c_secondary)
        pdf.setFont('Helvetica-Bold', 6.8)
        pdf.drawString(cx + 10, kpi_y + kpi_h - 15, label)

        pdf.setFillColor(c_ink)
        pdf.setFont('Helvetica-Bold', 13.5 if idx < 2 else 12.2)
        pdf.drawString(cx + 10, kpi_y + 27, big_val)

        pdf.setFillColor(sub_col)
        pdf.setFont('Helvetica-Bold', 7.4)
        pdf.drawString(cx + 10, kpi_y + 11, sub_val)

    # 3. Reconciled Baseline vs. Simulated P&L Table
    sec2_label_y = kpi_y - 22
    pdf.setFillColor(c_ink)
    pdf.setFont('Helvetica-Bold', 8.5)
    pdf.drawString(margin_x, sec2_label_y, 'RECONCILED BASELINE VS. SIMULATED P&L')

    pnl_data = [
        ['Metric', 'Baseline', 'Simulated', 'Delta ($ / pp)', 'Delta (%)'],
        [
            'Net Revenue',
            _fmt_currency(base_pnl['revenue']),
            _fmt_currency(sim_pnl['revenue']),
            _fmt_currency(rev_delta, show_sign=True),
            _delta_pct_str(base_pnl['revenue'], sim_pnl['revenue']),
        ],
        [
            'COGS',
            _fmt_currency(base_pnl['cogs']),
            _fmt_currency(sim_pnl['cogs']),
            _fmt_currency(sim_pnl['cogs'] - base_pnl['cogs'], show_sign=True),
            _delta_pct_str(base_pnl['cogs'], sim_pnl['cogs']),
        ],
        [
            'Domestic Carrier Cost',
            _fmt_currency(base_pnl['domestic_shipping']),
            _fmt_currency(sim_pnl['domestic_shipping']),
            _fmt_currency(sim_pnl['domestic_shipping'] - base_pnl['domestic_shipping'], show_sign=True),
            _delta_pct_str(base_pnl['domestic_shipping'], sim_pnl['domestic_shipping']),
        ],
        [
            'International Carrier Cost',
            _fmt_currency(base_pnl['international_shipping']),
            _fmt_currency(sim_pnl['international_shipping']),
            _fmt_currency(sim_pnl['international_shipping'] - base_pnl['international_shipping'], show_sign=True),
            _delta_pct_str(base_pnl['international_shipping'], sim_pnl['international_shipping']),
        ],
        [
            'Contribution Profit',
            _fmt_currency(base_pnl['contribution_profit']),
            _fmt_currency(sim_pnl['contribution_profit']),
            _fmt_currency(cp_delta, show_sign=True),
            _delta_pct_str(base_pnl['contribution_profit'], sim_pnl['contribution_profit']),
        ],
        [
            'Contribution Margin (%)',
            _fmt_pct(base_margin),
            _fmt_pct(sim_margin),
            _fmt_pp(margin_delta_pp),
            _delta_pct_str(base_margin, sim_margin),
        ],
    ]

    pnl_col_widths = [content_w * 0.34, content_w * 0.17, content_w * 0.17, content_w * 0.18, content_w * 0.14]
    pnl_row_heights = [21] + [19.5] * 6
    pnl_table = Table(pnl_data, colWidths=pnl_col_widths, rowHeights=pnl_row_heights)

    pnl_styles = [
        ('BACKGROUND', (0, 0), (-1, 0), c_ink),
        ('TEXTCOLOR', (0, 0), (-1, 0), c_white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 7.8),
        ('ALIGN', (0, 0), (0, -1), 'LEFT'),
        ('ALIGN', (1, 0), (-1, -1), 'RIGHT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 1), (-1, -1), 8.2),
        ('TEXTCOLOR', (0, 1), (-1, -1), c_ink),
        ('LINEBELOW', (0, 0), (-1, -1), 0.5, c_hairline),
        ('BOX', (0, 0), (-1, -1), 0.6, c_hairline),
        # Zebra striping for non-highlight rows
        ('BACKGROUND', (0, 2), (-1, 2), c_tint),
        ('BACKGROUND', (0, 4), (-1, 4), c_tint),
        # Highlight Contribution Profit row
        ('BACKGROUND', (0, 5), (-1, 5), c_accent_tint),
        ('FONTNAME', (0, 5), (-1, 5), 'Helvetica-Bold'),
        ('LINEABOVE', (0, 5), (-1, 5), 0.9, c_accent),
        ('LINEBELOW', (0, 5), (-1, 5), 0.9, c_accent),
        ('FONTNAME', (0, 6), (0, 6), 'Helvetica-Bold'),
    ]

    row_deltas = [
        (1, rev_delta, False),
        (2, sim_pnl['cogs'] - base_pnl['cogs'], True),
        (3, sim_pnl['domestic_shipping'] - base_pnl['domestic_shipping'], True),
        (4, sim_pnl['international_shipping'] - base_pnl['international_shipping'], True),
        (5, cp_delta, False),
        (6, margin_delta_pp, False),
    ]
    for r_idx, d_val, invert in row_deltas:
        sc = _semantic_color(d_val, invert=invert)
        pnl_styles.append(('TEXTCOLOR', (3, r_idx), (4, r_idx), sc))
        pnl_styles.append(('FONTNAME', (3, r_idx), (4, r_idx), 'Helvetica-Bold'))

    pnl_table.setStyle(TableStyle(pnl_styles))
    _, pnl_h = pnl_table.wrapOn(pdf, content_w, 200)
    pnl_y = sec2_label_y - 8 - pnl_h
    pnl_table.drawOn(pdf, margin_x, pnl_y)

    # 4. Active Lever Assumptions & Decision Guardrails (2-column compact band)
    sec3_label_y = pnl_y - 22
    col_gap = 14.0
    left_w = content_w * 0.44
    right_w = content_w - left_w - col_gap
    right_x = margin_x + left_w + col_gap

    pdf.setFillColor(c_ink)
    pdf.setFont('Helvetica-Bold', 8.5)
    pdf.drawString(margin_x, sec3_label_y, 'ACTIVE LEVER ASSUMPTIONS')
    pdf.drawString(right_x, sec3_label_y, 'DECISION GUARDRAILS')

    lever_data = [['Lever', 'Setting']]
    for lever_name, raw_pct in lever_rows:
        lever_data.append([lever_name, _fmt_pct(raw_pct, show_sign=True)])

    lever_table = Table(lever_data, colWidths=[left_w * 0.72, left_w * 0.28], rowHeights=[18.5] + [17.0] * len(lever_rows))
    lever_styles = [
        ('BACKGROUND', (0, 0), (-1, 0), c_tint),
        ('TEXTCOLOR', (0, 0), (-1, 0), c_secondary),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 7.2),
        ('FONTNAME', (0, 1), (-1, -1), 'Helvetica'),
        ('FONTSIZE', (0, 1), (-1, -1), 7.6),
        ('TEXTCOLOR', (0, 1), (-1, -1), c_ink),
        ('ALIGN', (0, 0), (0, -1), 'LEFT'),
        ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 7),
        ('RIGHTPADDING', (0, 0), (-1, -1), 7),
        ('LINEBELOW', (0, 0), (-1, -1), 0.45, c_hairline),
        ('BOX', (0, 0), (-1, -1), 0.6, c_hairline),
    ]
    for idx, (_, raw_pct) in enumerate(lever_rows, start=1):
        if idx % 2 == 0:
            lever_styles.append(('BACKGROUND', (0, idx), (-1, idx), c_tint))
        if abs(raw_pct) >= 0.05:
            lever_styles.append(('FONTNAME', (1, idx), (1, idx), 'Helvetica-Bold'))
            lever_styles.append(('TEXTCOLOR', (1, idx), (1, idx), c_accent))
        else:
            lever_styles.append(('TEXTCOLOR', (1, idx), (1, idx), c_muted))

    lever_table.setStyle(TableStyle(lever_styles))
    _, lever_h = lever_table.wrapOn(pdf, left_w, 200)
    band_top_y = sec3_label_y - 8
    lever_y = band_top_y - lever_h
    lever_table.drawOn(pdf, margin_x, lever_y)

    # Guardrails panel (matched height to lever table)
    guard_box_h = lever_h
    pdf.setFillColor(c_tint)
    pdf.setStrokeColor(c_hairline)
    pdf.setLineWidth(0.6)
    pdf.roundRect(right_x, lever_y, right_w, guard_box_h, 3, stroke=1, fill=1)

    guard_style = ParagraphStyle(
        'GuardrailBody',
        fontName='Helvetica',
        fontSize=7.4,
        leading=9.6,
        textColor=c_ink,
    )
    if guardrails:
        max_visible = 5
        visible = guardrails[:max_visible]
        cursor_y = band_top_y - 10.0
        min_y = lever_y + 12.0
        shown = 0
        for sev, text in visible:
            safe_txt = _safe_pdf_text(text)
            if len(safe_txt) > 125:
                safe_txt = safe_txt[:122] + '...'
            p = Paragraph(xml_escape(safe_txt), guard_style)
            _, ph = p.wrapOn(pdf, right_w - 24, 34)
            if cursor_y - ph < min_y and shown > 0:
                break
            dot_col = c_neg if sev in ('danger', 'critical', 'error', 'high') else (
                c_warn if sev in ('warning', 'warn', 'medium') else c_accent
            )
            pdf.setFillColor(dot_col)
            pdf.circle(right_x + 11.0, cursor_y - 4.2, 2.5, stroke=0, fill=1)
            p.drawOn(pdf, right_x + 18.0, cursor_y - ph)
            cursor_y -= (ph + 6.5)
            shown += 1

        remaining = len(guardrails) - shown
        if remaining > 0:
            pdf.setFillColor(c_muted)
            pdf.setFont('Helvetica-Oblique', 6.8)
            pdf.drawString(right_x + 10.0, lever_y + 6.0, f'+{remaining} additional guardrail note(s) omitted for single-page fit.')
    else:
        pdf.setFillColor(c_pos)
        pdf.circle(right_x + 12.0, band_top_y - 18.0, 2.6, stroke=0, fill=1)
        pdf.setFillColor(c_ink)
        pdf.setFont('Helvetica-Bold', 7.8)
        pdf.drawString(right_x + 20.0, band_top_y - 20.5, 'No active guardrail warnings.')
        pdf.setFillColor(c_secondary)
        pdf.setFont('Helvetica', 7.2)
        pdf.drawString(right_x + 20.0, band_top_y - 34.0, 'All simulated levers and margin impacts sit within safe bounds.')

    # 5. Vector Waterfall Bridge Chart
    sec4_label_y = lever_y - 24
    pdf.setFillColor(c_ink)
    pdf.setFont('Helvetica-Bold', 8.5)
    pdf.drawString(margin_x, sec4_label_y, 'CONTRIBUTION PROFIT BRIDGE (WATERFALL)')

    pdf.setFillColor(c_muted)
    pdf.setFont('Helvetica', 7.2)
    pdf.drawRightString(page_w - margin_x, sec4_label_y, 'Slate: Baseline  |  Green: Positive  |  Red: Negative')

    footer_y = 42.0
    chart_top_y = sec4_label_y - 8.0
    chart_min_y = footer_y + 18.0
    chart_h = min(215.0, max(145.0, chart_top_y - chart_min_y))
    chart_y = chart_top_y - chart_h

    wf_drawing = _build_pdf_waterfall_drawing(
        waterfall_steps,
        width=content_w,
        height=chart_h,
        base_profit=base_pnl['contribution_profit'],
    )
    renderPDF.draw(wf_drawing, pdf, margin_x, chart_y)

    # 6. Footer (always single page)
    pdf.setStrokeColor(c_hairline)
    pdf.setLineWidth(0.7)
    pdf.line(margin_x, footer_y, page_w - margin_x, footer_y)

    pdf.setFillColor(c_muted)
    pdf.setFont('Helvetica', 6.8)
    pdf.drawString(margin_x, footer_y - 12, 'Generated by Scenario Lab  |  Option A: Contribution Profit = Net Revenue - COGS - Carrier Cost')
    pdf.drawRightString(page_w - margin_x, footer_y - 12, f'Exported {export_date}  |  Page 1 of 1')

    pdf.showPage()
    pdf.save()

    pdf_bytes = buffer.getvalue()
    buffer.close()

    file_date = datetime.now().strftime('%Y%m%d')
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="scenario_lab_brief_{file_date}.pdf"'
    return response
