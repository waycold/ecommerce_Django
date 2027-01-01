"""
apps/analytics/services/kpi_service.py

Real-time KPI calculations and formatted metrics for Managerial Dashboard and AI API contracts.
"""

import calendar
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta

from django.conf import settings
from django.core.cache import cache
from django.db.models import Count, DecimalField, ExpressionWrapper, F, Max, Q, Sum
from django.db.models.functions import Coalesce, Lower, Trim, TruncDate, TruncMonth
from django.utils import timezone

from apps.analytics.data_ingestion import PLACEHOLDER_TITLES
from apps.catalog.models import Item
from apps.orders.models import Order, OrderItem, OrderStatus

VALID_DATE_RANGES = {'latest', 'month', '30d', '6m', '1y', 'all', 'custom'}
CATEGORICAL_PALETTE = [
    '#26A69A', '#E09F3E', '#34B37E', '#D96B78',
    '#7C8CE0', '#A584C8', '#58B4D1', '#C78C5E',
]
CATEGORY_OTHER_COLOR = '#6E7385'
MAX_PRODUCT_TAB_ROWS = 40
DASHBOARD_CACHE_TTL = 120
DASHBOARD_CACHE_VERSION_KEY = 'analytics:dashboard:cache_version'


def invalidate_dashboard_cache() -> int:
    """Bump dashboard cache version so cached KPI/filter payloads expire immediately."""
    current = cache.get(DASHBOARD_CACHE_VERSION_KEY)
    try:
        next_version = int(current) + 1
    except (TypeError, ValueError):
        next_version = 1
    cache.set(DASHBOARD_CACHE_VERSION_KEY, next_version, timeout=None)
    return next_version


def _mom_delta_pct(current_val, prior_val):
    """
    Percentage change of current_val vs prior_val, rounded to 1 decimal.
    Returns None when there is no prior-period baseline to compare against
    (so the template can render a "New" state instead of a misleading arrow).
    """
    if not prior_val:
        return None
    return round(((float(current_val) - float(prior_val)) / float(prior_val)) * 100, 1)


def _parse_iso_date(value):
    """Parse a YYYY-MM-DD string into a date, returning None when missing or invalid."""
    if not value or not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _parse_year_month(value):
    """Parse a YYYY-MM string into a (year, month) tuple, returning None if invalid."""
    if not value or not isinstance(value, str):
        return None
    match = re.match(r'^(\d{4})-(\d{2})$', value.strip())
    if not match:
        return None
    year, month = int(match.group(1)), int(match.group(2))
    if not (1 <= month <= 12):
        return None
    return year, month


def _to_local_dt(dt):
    """Convert an aware datetime to the current timezone when USE_TZ is enabled."""
    if dt is None:
        return None
    if settings.USE_TZ and timezone.is_aware(dt):
        return timezone.localtime(dt)
    return dt


def _date_bounds_to_datetimes(start_d: date, end_d: date):
    """Build inclusive [start_of_day, end_of_day] datetimes matching USE_TZ."""
    start_dt = datetime.combine(start_d, time.min)
    end_dt = datetime.combine(end_d, time.max)
    if settings.USE_TZ:
        tz = timezone.get_current_timezone()
        start_dt = timezone.make_aware(start_dt, tz)
        end_dt = timezone.make_aware(end_dt, tz)
    return start_dt, end_dt


def _month_bounds(year: int, month: int):
    """Return (start_date, end_date, start_dt, end_dt) for a calendar month."""
    last_day = calendar.monthrange(year, month)[1]
    start_d = date(year, month, 1)
    end_d = date(year, month, last_day)
    start_dt, end_dt = _date_bounds_to_datetimes(start_d, end_d)
    return start_d, end_d, start_dt, end_dt


def _shift_months(year: int, month: int, delta: int):
    """Shift a (year, month) tuple by delta months."""
    total = (year * 12 + (month - 1)) + delta
    return total // 12, (total % 12) + 1


def _month_sequence(start_ym, end_ym, max_months: int = 24):
    """Return contiguous (year, month) tuples from start_ym to end_ym, capped to max_months."""
    start_idx = start_ym[0] * 12 + (start_ym[1] - 1)
    end_idx = end_ym[0] * 12 + (end_ym[1] - 1)
    if end_idx < start_idx:
        start_idx = end_idx
    if (end_idx - start_idx + 1) > max_months:
        start_idx = end_idx - max_months + 1
    return [(idx // 12, (idx % 12) + 1) for idx in range(start_idx, end_idx + 1)]


def _clean_category_label(raw_name) -> str:
    """
    Normalize raw category names identically across all dashboard widgets.
    Examples:
      'Patio_Lawn_and_Garden' -> 'Patio, Lawn & Garden'
      'Home_and_Garden'       -> 'Home & Garden'
      'Video_Games'           -> 'Video Games'
      'Electronics'           -> 'Electronics'
      None                    -> 'Uncategorized'
    """
    if not raw_name or not str(raw_name).strip():
        return 'Uncategorized'
    cleaned = ' '.join(str(raw_name).strip().split())
    match = re.match(r'^([A-Za-z0-9]+)_([A-Za-z0-9]+)_and_(.+)$', cleaned, flags=re.IGNORECASE)
    if match:
        tail = match.group(3).replace('_', ' ')
        cleaned = f"{match.group(1)}, {match.group(2)} & {tail}"
    else:
        cleaned = cleaned.replace('_', ' ')
    cleaned = re.sub(r'\s+and\s+', ' & ', cleaned, flags=re.IGNORECASE)
    cleaned = ' '.join(cleaned.split()).strip()
    return cleaned or 'Uncategorized'


def _build_category_q(raw_values, prefix: str = 'item__category') -> Q:
    """Build a Q filter matching raw category names, handling null/blank as Uncategorized."""
    query = Q()
    named = [v for v in raw_values if v is not None and str(v).strip() != '']
    has_blank = any(v is None or str(v).strip() == '' for v in raw_values)
    if named:
        query |= Q(**{f'{prefix}__name__in': named})
    if has_blank:
        query |= Q(**{f'{prefix}__isnull': True}) | Q(**{f'{prefix}__name': ''})
    return query


def _normalize_range(range_key, start_date, end_date, month=None):
    """Resolve and validate the active date range key and optional bounds."""
    raw_key = (range_key or '').strip().lower()
    parsed_start = _parse_iso_date(start_date)
    parsed_end = _parse_iso_date(end_date)
    parsed_ym = _parse_year_month(month)
    preset_keys = VALID_DATE_RANGES - {'custom', 'month'}

    if parsed_ym and (raw_key == 'month' or raw_key not in VALID_DATE_RANGES):
        return 'month', None, None, parsed_ym

    if raw_key == 'month' and not parsed_ym:
        return 'latest', None, None, None

    if parsed_start and parsed_end and (raw_key == 'custom' or raw_key not in preset_keys):
        if parsed_start > parsed_end:
            parsed_start, parsed_end = parsed_end, parsed_start
        return 'custom', parsed_start, parsed_end, None

    if raw_key in preset_keys:
        return raw_key, None, None, None

    return 'latest', None, None, None


def _build_trend_and_sparklines(
    paid_statuses,
    active_range: str,
    anchor_date: date,
    sorted_yms: list,
    sel_ym=None,
    start_d=None,
    end_d=None,
    cat_q=None,
    now_local=None,
    partial_yms=None,
    month_max_days=None,
):
    """
    Build the single-scale trend payload (Revenue | Orders | Gross Profit) matching
    the active global date range and optional category cross-filter, using SQL
    TruncDate/TruncMonth aggregation and stacked run-rate projection for an
    incomplete trailing month.
    """
    if now_local is None:
        now_local = _to_local_dt(timezone.now())
    if partial_yms is None:
        partial_yms = set()
    if month_max_days is None:
        month_max_days = {}

    is_daily = (
        active_range == '30d'
        or (active_range == 'custom' and start_d and end_d and (end_d - start_d).days + 1 <= 60)
    )

    if is_daily:
        granularity = 'day'
        day_count = (end_d - start_d).days + 1
        bucket_days = [start_d + timedelta(days=i) for i in range(day_count)]
        labels = [d.strftime('%b %d') for d in bucket_days]
        month_keys = []
        active_index = None
        fetch_start = start_d
        fetch_end = end_d
        bucket_yms = []
    else:
        granularity = 'month'
        if active_range in ('latest', 'month'):
            if sorted_yms and sel_ym:
                end_ym = max(sorted_yms[-1], sel_ym)
            elif sel_ym:
                end_ym = sel_ym
            elif sorted_yms:
                end_ym = sorted_yms[-1]
            else:
                end_ym = (anchor_date.year, anchor_date.month)
            bucket_yms = [_shift_months(end_ym[0], end_ym[1], -i) for i in range(11, -1, -1)]
            active_index = bucket_yms.index(sel_ym) if sel_ym in bucket_yms else None
        elif active_range == '6m':
            end_ym = (anchor_date.year, anchor_date.month)
            bucket_yms = [_shift_months(end_ym[0], end_ym[1], -i) for i in range(5, -1, -1)]
            active_index = None
        elif active_range == '1y':
            end_ym = (anchor_date.year, anchor_date.month)
            bucket_yms = [_shift_months(end_ym[0], end_ym[1], -i) for i in range(11, -1, -1)]
            active_index = None
        elif active_range == 'all':
            if sorted_yms:
                bucket_yms = _month_sequence(sorted_yms[0], sorted_yms[-1], max_months=24)
            else:
                end_ym = (anchor_date.year, anchor_date.month)
                bucket_yms = [_shift_months(end_ym[0], end_ym[1], -i) for i in range(11, -1, -1)]
            active_index = None
        else:
            # custom range > 60 days
            bucket_yms = _month_sequence(
                (start_d.year, start_d.month),
                (end_d.year, end_d.month),
                max_months=24,
            )
            active_index = None

        labels = [date(y, m, 1).strftime("%b '%y") for y, m in bucket_yms]
        month_keys = [f'{y:04d}-{m:02d}' for y, m in bucket_yms]
        first_ym, last_ym = bucket_yms[0], bucket_yms[-1]
        last_day = calendar.monthrange(last_ym[0], last_ym[1])[1]
        fetch_start = date(first_ym[0], first_ym[1], 1)
        fetch_end = date(last_ym[0], last_ym[1], last_day)
        if active_range == 'custom' and start_d and end_d:
            fetch_start = max(fetch_start, start_d)
            fetch_end = min(fetch_end, end_d)
        bucket_days = []

    cost_expr = ExpressionWrapper(
        F('unit_cost') * F('quantity'),
        output_field=DecimalField(max_digits=12, decimal_places=2)
    )
    fetch_start_dt, fetch_end_dt = _date_bounds_to_datetimes(fetch_start, fetch_end)

    items_qs = OrderItem.objects.filter(order__status__in=paid_statuses)
    if cat_q is not None:
        items_qs = items_qs.filter(cat_q)

    partial_index = None
    partial_days_elapsed = None
    partial_days_in_month = None
    projected_total = None

    if is_daily:
        daily_rows = (
            items_qs.filter(
                order__ordered_date__gte=fetch_start_dt,
                order__ordered_date__lte=fetch_end_dt,
            )
            .annotate(bucket=TruncDate('order__ordered_date'))
            .values('bucket')
            .annotate(
                revenue=Sum('subtotal'),
                cost=Sum(cost_expr),
                orders=Count('order_id', distinct=True),
                max_date=Max('order__ordered_date'),
            )
            .order_by('bucket')
        )
        daily_rev = defaultdict(float)
        daily_gp = defaultdict(float)
        daily_orders = defaultdict(int)
        for row in daily_rows:
            bucket = row['bucket']
            if bucket is None:
                continue
            d = bucket.date() if isinstance(bucket, datetime) else bucket
            rev = float(row['revenue'] or 0.0)
            cost = float(row['cost'] or 0.0)
            daily_rev[d] += rev
            daily_gp[d] += rev - cost
            daily_orders[d] += int(row['orders'] or 0)

        trend_rev = [round(daily_rev.get(d, 0.0), 2) for d in bucket_days]
        trend_orders = [daily_orders.get(d, 0) for d in bucket_days]
        trend_gp = [round(daily_gp.get(d, 0.0), 2) for d in bucket_days]
        rem_rev_list = [0.0] * len(labels)
        rem_ord_list = [0] * len(labels)
        rem_gp_list = [0.0] * len(labels)
    else:
        last_ym = bucket_yms[-1]
        ly, lm = last_ym
        py_ym = (ly - 1, lm)
        py_start_d, py_end_d, py_start_dt, py_end_dt = _month_bounds(py_ym[0], py_ym[1])

        date_q = Q(order__ordered_date__gte=fetch_start_dt, order__ordered_date__lte=fetch_end_dt)
        if py_ym not in bucket_yms and (py_start_d < fetch_start or py_end_d > fetch_end):
            date_q |= Q(order__ordered_date__gte=py_start_dt, order__ordered_date__lte=py_end_dt)

        monthly_rows = (
            items_qs.filter(date_q)
            .annotate(bucket=TruncMonth('order__ordered_date'))
            .values('bucket')
            .annotate(
                revenue=Sum('subtotal'),
                cost=Sum(cost_expr),
                orders=Count('order_id', distinct=True),
                max_date=Max('order__ordered_date'),
            )
            .order_by('bucket')
        )
        monthly_rev = defaultdict(float)
        monthly_gp = defaultdict(float)
        monthly_orders = defaultdict(int)
        trend_max_days = {}
        for row in monthly_rows:
            bucket = row['bucket']
            if bucket is None:
                continue
            local_bucket = _to_local_dt(bucket) if isinstance(bucket, datetime) else bucket
            ym = (local_bucket.year, local_bucket.month)
            rev = float(row['revenue'] or 0.0)
            cost = float(row['cost'] or 0.0)
            monthly_rev[ym] += rev
            monthly_gp[ym] += rev - cost
            monthly_orders[ym] += int(row['orders'] or 0)
            max_dt = _to_local_dt(row.get('max_date'))
            if max_dt is not None:
                trend_max_days[ym] = max(trend_max_days.get(ym, 0), max_dt.day)

        trend_rev = [round(monthly_rev.get(ym, 0.0), 2) for ym in bucket_yms]
        trend_orders = [monthly_orders.get(ym, 0) for ym in bucket_yms]
        trend_gp = [round(monthly_gp.get(ym, 0.0), 2) for ym in bucket_yms]
        rem_rev_list = [0.0] * len(labels)
        rem_ord_list = [0] * len(labels)
        rem_gp_list = [0.0] * len(labels)

        if bucket_yms:
            days_in_month = calendar.monthrange(ly, lm)[1]
            observed_max_day = month_max_days.get(last_ym, 0) or trend_max_days.get(last_ym, 0)
            if last_ym == (now_local.year, now_local.month):
                observed_max_day = min(days_in_month, max(observed_max_day, now_local.day))
            is_incomplete_last = bool(trend_rev[-1] > 0 or trend_orders[-1] > 0) and (
                (last_ym >= (now_local.year, now_local.month))
                or (0 < observed_max_day < 25)
                or (last_ym in partial_yms)
            )
            if is_incomplete_last:
                days_elapsed = max(1, min(days_in_month, observed_max_day if observed_max_day > 0 else 1))
                w = min(0.75, days_elapsed / days_in_month)

                def _project_metric(actual, py_val, is_int=False, non_negative_only=False):
                    if non_negative_only and actual < 0:
                        return actual, 0.0
                    run_rate = actual * (days_in_month / days_elapsed)
                    if py_val > 0:
                        projected = max(actual, w * run_rate + (1.0 - w) * py_val)
                    else:
                        projected = max(actual, run_rate)
                    if is_int:
                        projected_val = int(round(projected))
                        rem_val = max(0, projected_val - int(actual))
                    else:
                        projected_val = round(projected, 2)
                        rem_val = round(max(0.0, projected_val - actual), 2)
                    return projected_val, rem_val

                proj_rev, rem_rev = _project_metric(trend_rev[-1], monthly_rev.get(py_ym, 0.0))
                proj_gp, rem_gp = _project_metric(
                    trend_gp[-1],
                    monthly_gp.get(py_ym, 0.0),
                    non_negative_only=True,
                )
                proj_ord, rem_ord = _project_metric(
                    trend_orders[-1],
                    float(monthly_orders.get(py_ym, 0)),
                    is_int=True,
                )

                labels[-1] = f"{labels[-1]}*"
                partial_index = len(labels) - 1
                partial_days_elapsed = days_elapsed
                partial_days_in_month = days_in_month
                rem_rev_list[partial_index] = rem_rev
                rem_ord_list[partial_index] = rem_ord
                rem_gp_list[partial_index] = rem_gp
                projected_total = {
                    'revenue': proj_rev,
                    'orders': proj_ord,
                    'gross_profit': proj_gp,
                }

    trend_data = {
        'labels': labels,
        'month_keys': month_keys,
        'active_index': active_index,
        'granularity': granularity,
        'revenue': trend_rev,
        'orders': trend_orders,
        'gross_profit': trend_gp,
        'partial_index': partial_index,
        'partial_days_elapsed': partial_days_elapsed,
        'partial_days_in_month': partial_days_in_month,
        'projected_remaining': {
            'revenue': rem_rev_list,
            'orders': rem_ord_list,
            'gross_profit': rem_gp_list,
        },
        'projected_total': projected_total,
    }

    kpi_sparklines = {
        'revenue': [],
        'orders': [],
        'aov': [],
        'pending': [],
    }

    return trend_data, kpi_sparklines


def get_dashboard_kpis(
    range_key=None,
    start_date=None,
    end_date=None,
    month=None,
    category=None,
    use_cache: bool = True,
) -> dict:
    """
    Calculates key performance indicators (KPIs), reconciled category breakdown,
    business signals, tabbed product tables, and trend data for the Managerial
    Dashboard.

    Supports global date filtering ('latest', 'month', '30d', '6m', '1y', 'all',
    'custom'), explicit month='YYYY-MM' selection, server-side category
    cross-filtering, and versioned Django caching (TTL 120s).
    """
    cache_key = None
    if use_cache:
        ver = cache.get(DASHBOARD_CACHE_VERSION_KEY) or 0
        norm_range = re.sub(r'[^a-z0-9_-]', '', (range_key or '').strip().lower())
        norm_start = re.sub(r'[^0-9-]', '', (start_date or '').strip())
        norm_end = re.sub(r'[^0-9-]', '', (end_date or '').strip())
        norm_month = re.sub(r'[^0-9-]', '', (month or '').strip())
        norm_category = (category or '').strip().lower()
        cat_part = hashlib.sha256(norm_category.encode('utf-8')).hexdigest()[:12] if norm_category else ''
        cache_key = f"analytics:dash:v{ver}:{norm_range}:{norm_start}:{norm_end}:{norm_month}:{cat_part}"
        cached = cache.get(cache_key)
        if cached is not None:
            return dict(cached)

    paid_statuses = [OrderStatus.PAID, OrderStatus.SHIPPED, OrderStatus.DELIVERED]
    now_local = _to_local_dt(timezone.now())
    now_ym = (now_local.year, now_local.month)

    month_counts = defaultdict(int)
    month_max_days = {}
    latest_paid_dt = None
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
            if latest_paid_dt is None or max_date > latest_paid_dt:
                latest_paid_dt = max_date
            max_local = _to_local_dt(max_date)
            if max_local is not None:
                month_max_days[ym] = max(month_max_days.get(ym, 0), max_local.day)

    sorted_yms = sorted(month_counts.keys())
    partial_yms = set()
    if sorted_yms:
        last_ym = sorted_yms[-1]
        if last_ym >= now_ym:
            partial_yms.add(last_ym)
        if len(sorted_yms) >= 2:
            prev_ym = sorted_yms[-2]
            if month_counts[last_ym] < 0.25 * month_counts[prev_ym]:
                partial_yms.add(last_ym)

    if month_counts.get(now_ym, 0) > 0:
        anchor_date = now_local.date()
    elif latest_paid_dt is not None:
        anchor_date = _to_local_dt(latest_paid_dt).date()
    else:
        anchor_date = now_local.date()

    # Determine default latest *complete* month.
    complete_yms = [ym for ym in sorted_yms if ym not in partial_yms]
    if complete_yms:
        ref_year, ref_month = complete_yms[-1]
        default_is_partial = False
    elif sorted_yms:
        ref_year, ref_month = sorted_yms[-1]
        default_is_partial = len(sorted_yms) >= 2 and (ref_year, ref_month) in partial_yms
    else:
        ref_year, ref_month = now_local.year, now_local.month
        default_is_partial = False

    available_months = [
        {
            'value': f'{y:04d}-{m:02d}',
            'label': f"{date(y, m, 1).strftime('%b %Y')}{' (MTD)' if (y, m) in partial_yms else ''}",
            'is_partial': (y, m) in partial_yms,
        }
        for y, m in reversed(sorted_yms[-12:])
    ]

    active_range, parsed_start, parsed_end, parsed_ym = _normalize_range(
        range_key, start_date, end_date, month=month
    )

    prior_pending_qs = None
    prior_items_qs = None
    sel_ym = None
    range_start_d = None
    range_end_d = None
    is_partial_month = False
    active_month_key = ''

    if active_range in ('latest', 'month'):
        if active_range == 'month':
            sel_year, sel_month = parsed_ym
            is_partial_month = (sel_year, sel_month) in partial_yms or (sel_year, sel_month) >= now_ym
            active_range_label = date(sel_year, sel_month, 1).strftime('%b %Y')
        else:
            sel_year, sel_month = ref_year, ref_month
            is_partial_month = default_is_partial
            suffix = ' (Latest)' if is_partial_month else ' (Latest Complete)'
            active_range_label = f"{date(sel_year, sel_month, 1).strftime('%b %Y')}{suffix}"

        sel_ym = (sel_year, sel_month)
        active_month_key = f'{sel_year:04d}-{sel_month:02d}'
        prior_year, prior_month = _shift_months(sel_year, sel_month, -1)

        sel_start_d, sel_end_d, sel_start_dt, sel_end_dt = _month_bounds(sel_year, sel_month)
        _, _, prior_start_dt, prior_end_dt = _month_bounds(prior_year, prior_month)

        period_orders_qs = Order.objects.filter(
            status__in=paid_statuses,
            ordered_date__gte=sel_start_dt,
            ordered_date__lte=sel_end_dt,
        )
        prior_orders_qs = Order.objects.filter(
            status__in=paid_statuses,
            ordered_date__gte=prior_start_dt,
            ordered_date__lte=prior_end_dt,
        )
        if sorted_yms or active_range == 'month':
            period_items_qs = OrderItem.objects.filter(
                order__status__in=paid_statuses,
                order__ordered_date__gte=sel_start_dt,
                order__ordered_date__lte=sel_end_dt,
            )
            prior_items_qs = OrderItem.objects.filter(
                order__status__in=paid_statuses,
                order__ordered_date__gte=prior_start_dt,
                order__ordered_date__lte=prior_end_dt,
            )
        else:
            # Preserve legacy behavior when only orders without ordered_date exist.
            period_items_qs = OrderItem.objects.filter(order__status__in=paid_statuses)
            prior_items_qs = OrderItem.objects.none()

        # Scope pending carts strictly to the exact same period using Coalesce(ordered_date, start_date)
        # so live carts (ordered_date=NULL) and synthetic backfilled carts reconcile accurately.
        pending_qs = Order.objects.filter(status=OrderStatus.PENDING).annotate(
            pending_ts=Coalesce('ordered_date', 'start_date')
        ).filter(
            pending_ts__gte=sel_start_dt,
            pending_ts__lte=sel_end_dt,
        )
        prior_pending_qs = Order.objects.filter(status=OrderStatus.PENDING).annotate(
            pending_ts=Coalesce('ordered_date', 'start_date')
        ).filter(
            pending_ts__gte=prior_start_dt,
            pending_ts__lte=prior_end_dt,
        )

        comparison_label = f"vs. {date(prior_year, prior_month, 1).strftime('%b %Y')}"
        current_month_name = date(sel_year, sel_month, 1).strftime('%B %Y')
        prior_month_name = date(prior_year, prior_month, 1).strftime('%B %Y')
        filter_start = sel_start_d.isoformat()
        filter_end = sel_end_d.isoformat()
    elif active_range == 'all':
        period_orders_qs = Order.objects.filter(status__in=paid_statuses)
        prior_orders_qs = None
        period_items_qs = OrderItem.objects.filter(order__status__in=paid_statuses)
        prior_items_qs = None
        pending_qs = Order.objects.filter(status=OrderStatus.PENDING)
        active_range_label = "All Time"
        comparison_label = "All-time total"
        current_month_name = active_range_label
        prior_month_name = comparison_label
        filter_start = ''
        filter_end = anchor_date.isoformat()
    else:
        if active_range == '30d':
            start_d = anchor_date - timedelta(days=29)
            end_d = anchor_date
            prior_start = start_d - timedelta(days=30)
            prior_end = start_d - timedelta(days=1)
            active_range_label = "Last 30 Days"
            comparison_label = "vs. prior 30d"
        elif active_range == '6m':
            start_d = anchor_date - timedelta(days=179)
            end_d = anchor_date
            prior_start = start_d - timedelta(days=180)
            prior_end = start_d - timedelta(days=1)
            active_range_label = "Last 6 Months"
            comparison_label = "vs. prior 6m"
        elif active_range == '1y':
            start_d = anchor_date - timedelta(days=364)
            end_d = anchor_date
            prior_start = start_d - timedelta(days=365)
            prior_end = start_d - timedelta(days=1)
            active_range_label = "Last 12 Months"
            comparison_label = "vs. prior 12m"
        else:
            start_d, end_d = parsed_start, parsed_end
            days = (end_d - start_d).days + 1
            prior_end = start_d - timedelta(days=1)
            prior_start = prior_end - timedelta(days=days - 1)
            if start_d.year != end_d.year:
                active_range_label = f"{start_d.strftime('%b %d, %Y')} – {end_d.strftime('%b %d, %Y')}"
            else:
                active_range_label = f"{start_d.strftime('%b %d')} – {end_d.strftime('%b %d, %Y')}"
            comparison_label = f"vs. prior {days}d"

        range_start_d, range_end_d = start_d, end_d
        start_dt, end_dt = _date_bounds_to_datetimes(start_d, end_d)
        prior_start_dt, prior_end_dt = _date_bounds_to_datetimes(prior_start, prior_end)

        period_orders_qs = Order.objects.filter(
            status__in=paid_statuses,
            ordered_date__gte=start_dt,
            ordered_date__lte=end_dt,
        )
        prior_orders_qs = Order.objects.filter(
            status__in=paid_statuses,
            ordered_date__gte=prior_start_dt,
            ordered_date__lte=prior_end_dt,
        )
        period_items_qs = OrderItem.objects.filter(
            order__status__in=paid_statuses,
            order__ordered_date__gte=start_dt,
            order__ordered_date__lte=end_dt,
        )
        prior_items_qs = OrderItem.objects.filter(
            order__status__in=paid_statuses,
            order__ordered_date__gte=prior_start_dt,
            order__ordered_date__lte=prior_end_dt,
        )
        pending_qs = Order.objects.filter(status=OrderStatus.PENDING).annotate(
            pending_ts=Coalesce('ordered_date', 'start_date')
        ).filter(
            pending_ts__gte=start_dt,
            pending_ts__lte=end_dt,
        )
        prior_pending_qs = Order.objects.filter(status=OrderStatus.PENDING).annotate(
            pending_ts=Coalesce('ordered_date', 'start_date')
        ).filter(
            pending_ts__gte=prior_start_dt,
            pending_ts__lte=prior_end_dt,
        )
        current_month_name = active_range_label
        prior_month_name = comparison_label
        filter_start = start_d.isoformat()
        filter_end = end_d.isoformat()

    # Build category breakdown from period_items_qs (unfiltered by category) so the
    # Donut always displays the full period composition and dims non-selected slices.
    category_rows = period_items_qs.values('item__category__name').annotate(
        total_revenue=Sum('subtotal')
    ).order_by('-total_revenue')

    merged_categories = {}
    category_raw_map = defaultdict(set)
    for row in category_rows:
        raw_name = row.get('item__category__name')
        clean_label = _clean_category_label(raw_name)
        rev = float(row.get('total_revenue') or 0.0)
        category_raw_map[clean_label].add(raw_name)
        if clean_label in merged_categories:
            merged_categories[clean_label]['revenue'] += rev
        else:
            merged_categories[clean_label] = {
                'raw_name': raw_name if raw_name is not None else 'Uncategorized',
                'label': clean_label,
                'revenue': rev,
            }

    sorted_categories = sorted(merged_categories.values(), key=lambda x: x['revenue'], reverse=True)
    if len(sorted_categories) > 9:
        head = sorted_categories[:8]
        tail = sorted_categories[8:]
        other_rev = sum(item['revenue'] for item in tail)
        other_raw_names = set()
        for tail_item in tail:
            other_raw_names |= category_raw_map.pop(tail_item['label'], set())
        existing_other = next((c for c in head if c['label'] == 'Other'), None)
        if existing_other is not None:
            existing_other['revenue'] += other_rev
            category_raw_map['Other'] |= other_raw_names
            sorted_categories = sorted(head, key=lambda x: x['revenue'], reverse=True)
        else:
            category_raw_map['Other'] |= other_raw_names
            sorted_categories = head + [{
                'raw_name': 'Other',
                'label': 'Other',
                'revenue': other_rev,
            }]

    # Resolve optional server-side category cross-filter against cleaned Donut labels.
    incoming_category = (category or '').strip()
    active_category = None
    raw_category_filter_values = []
    if incoming_category:
        if incoming_category.lower() == '__other__' and 'Other' in category_raw_map:
            active_category = 'Other'
            raw_category_filter_values = list(category_raw_map['Other'])
        else:
            lower_lookup = {label.lower(): label for label in category_raw_map.keys()}
            matched_label = lower_lookup.get(incoming_category.lower())
            if matched_label is not None:
                active_category = matched_label
                raw_category_filter_values = list(category_raw_map[matched_label])

    # Assign DESIGN.md §3.3 categorical palette deterministically in rank order.
    total_cat_rev = sum(item['revenue'] for item in sorted_categories)
    category_breakdown = []
    category_color_map = {}
    palette_idx = 0
    for item in sorted_categories:
        label = item['label']
        rev = item['revenue']
        if label == 'Other':
            color = CATEGORY_OTHER_COLOR
        elif palette_idx < len(CATEGORICAL_PALETTE):
            color = CATEGORICAL_PALETTE[palette_idx]
            palette_idx += 1
        else:
            color = CATEGORY_OTHER_COLOR
        category_color_map[label] = color
        category_breakdown.append({
            'raw_name': item['raw_name'],
            'label': label,
            'revenue': round(rev, 2),
            'pct': round((rev / total_cat_rev) * 100, 1) if total_cat_rev > 0 else 0.0,
            'color': color,
            'is_active': (label == active_category),
        })

    # Apply category cross-filter to KPIs, Signals, Products, Pending Carts, and Trend.
    cat_q = None
    if active_category is not None:
        cat_q = _build_category_q(raw_category_filter_values, prefix='item__category')
        current_items_qs = period_items_qs.filter(cat_q)
        current_orders_qs = period_orders_qs.filter(id__in=current_items_qs.values('order_id'))
        pending_qs = pending_qs.filter(id__in=OrderItem.objects.filter(cat_q).values('order_id'))
        if prior_items_qs is not None:
            prior_items_qs = prior_items_qs.filter(cat_q)
        if prior_orders_qs is not None:
            prior_orders_qs = prior_orders_qs.filter(id__in=prior_items_qs.values('order_id'))
        if prior_pending_qs is not None:
            prior_pending_qs = prior_pending_qs.filter(id__in=OrderItem.objects.filter(cat_q).values('order_id'))
    else:
        current_items_qs = period_items_qs
        current_orders_qs = period_orders_qs

    # Single revenue source of truth: OrderItem.subtotal (reconciles KPI vs. Donut).
    cost_expr = ExpressionWrapper(
        F('unit_cost') * F('quantity'),
        output_field=DecimalField(max_digits=12, decimal_places=2)
    )
    profit_expr = ExpressionWrapper(
        F('subtotal') - (F('unit_cost') * F('quantity')),
        output_field=DecimalField(max_digits=12, decimal_places=2)
    )

    item_rev_agg = current_items_qs.aggregate(
        item_count=Count('id'),
        rev=Sum('subtotal'),
        cost=Sum(cost_expr),
        units=Sum('quantity'),
    )
    order_agg = current_orders_qs.aggregate(
        orders_count=Count('id'),
        customers_count=Count('user_id', distinct=True),
        orders_total=Sum('total'),
        orders_discount=Sum('discount'),
    )
    product_revenue = round(float(item_rev_agg['rev'] or 0.0), 2)
    order_revenue = round(float(order_agg['orders_total'] or 0.0), 2)
    total_discounts = round(float(order_agg['orders_discount'] or 0.0), 2)
    if item_rev_agg['item_count']:
        monthly_revenue = product_revenue
        revenue_basis = 'product_subtotal'
    elif active_category is None:
        # Legacy test fixtures with Order rows and zero OrderItems.
        monthly_revenue = order_revenue
        revenue_basis = 'order_total'
    else:
        monthly_revenue = 0.0
        revenue_basis = 'product_subtotal'

    gross_cost = round(float(item_rev_agg['cost'] or 0.0), 2)
    gross_profit = round(monthly_revenue - gross_cost, 2)
    gross_margin_pct = round((gross_profit / monthly_revenue) * 100, 1) if monthly_revenue > 0 else 0.0
    total_units_sold = int(item_rev_agg['units'] or 0)
    monthly_orders_count = int(order_agg['orders_count'] or 0)
    avg_units_per_order = round(total_units_sold / monthly_orders_count, 1) if monthly_orders_count > 0 else 0.0
    avg_order_value = round(monthly_revenue / monthly_orders_count, 2) if monthly_orders_count > 0 else 0.0
    active_customers_count = int(order_agg['customers_count'] or 0)

    # Historical all-time average AOV using the same OrderItem.subtotal source of truth.
    all_paid_orders_agg = Order.objects.filter(status__in=paid_statuses).aggregate(
        orders_count=Count('id'),
        orders_total=Sum('total'),
    )
    all_paid_items_agg = OrderItem.objects.filter(order__status__in=paid_statuses).aggregate(
        item_count=Count('id'),
        rev=Sum('subtotal'),
    )
    all_paid_orders_count = int(all_paid_orders_agg['orders_count'] or 0)
    if all_paid_items_agg['item_count']:
        all_paid_rev = float(all_paid_items_agg['rev'] or 0.0)
    else:
        all_paid_rev = float(all_paid_orders_agg['orders_total'] or 0.0)
    historical_avg_aov = round(all_paid_rev / all_paid_orders_count, 2) if all_paid_orders_count > 0 else 0.0

    # Prior period deltas using the same OrderItem.subtotal source of truth.
    prior_orders_count = 0
    prior_aov = 0.0
    if prior_orders_qs is not None:
        prior_orders_agg = prior_orders_qs.aggregate(
            orders_count=Count('id'),
            orders_total=Sum('total'),
        )
        prior_orders_count = int(prior_orders_agg['orders_count'] or 0)
        if prior_items_qs is not None:
            prior_items_agg = prior_items_qs.aggregate(
                item_count=Count('id'),
                rev=Sum('subtotal'),
            )
            if prior_items_agg['item_count']:
                prior_revenue = float(prior_items_agg['rev'] or 0.0)
            elif active_category is None:
                prior_revenue = float(prior_orders_agg['orders_total'] or 0.0)
            else:
                prior_revenue = 0.0
        elif active_category is None:
            prior_revenue = float(prior_orders_agg['orders_total'] or 0.0)
        else:
            prior_revenue = 0.0
        prior_aov = round(prior_revenue / prior_orders_count, 2) if prior_orders_count > 0 else 0.0
        monthly_revenue_mom_pct = _mom_delta_pct(monthly_revenue, prior_revenue)
        monthly_orders_mom_pct = _mom_delta_pct(monthly_orders_count, prior_orders_count)
        avg_order_value_mom_pct = _mom_delta_pct(avg_order_value, prior_aov)
    else:
        monthly_revenue_mom_pct = None
        monthly_orders_mom_pct = None
        avg_order_value_mom_pct = None

    # KPI 4: Abandonment Rate (At-Risk).
    pending_agg = pending_qs.aggregate(
        pending_count=Count('id'),
        pending_total=Sum('total'),
    )
    abandoned_carts_count = int(pending_agg['pending_count'] or 0)
    denom = monthly_orders_count + abandoned_carts_count
    abandonment_rate_pct = round((abandoned_carts_count / denom) * 100, 1) if denom > 0 else 0.0

    pending_items_rev = OrderItem.objects.filter(order__in=pending_qs).aggregate(rev=Sum('subtotal'))['rev']
    if (pending_items_rev is None or float(pending_items_rev) == 0.0) and abandoned_carts_count > 0:
        pending_items_rev = pending_agg['pending_total']
    abandoned_potential_revenue = round(float(pending_items_rev or 0.0), 2)

    if prior_pending_qs is not None:
        prior_pending_count = prior_pending_qs.count()
        abandoned_carts_mom_pct = _mom_delta_pct(abandoned_carts_count, prior_pending_count)
        prior_denom = prior_orders_count + prior_pending_count
        if prior_denom > 0:
            prior_rate = (prior_pending_count / prior_denom) * 100.0
            abandonment_rate_delta_pp = round(abandonment_rate_pct - prior_rate, 1)
        else:
            abandonment_rate_delta_pp = None
    else:
        abandoned_carts_mom_pct = None
        abandonment_rate_delta_pp = None

    # Aggregate ALL distinct products sold in current_items_qs (no early slice),
    # excluding blank or placeholder titles so garbage rows never surface.
    all_sold_qs = (
        current_items_qs.annotate(_norm_title=Lower(Trim('item__title')))
        .exclude(Q(item__title__isnull=True) | Q(_norm_title__in=PLACEHOLDER_TITLES))
        .values(
            'item__id',
            'item__title',
            'item__category__name',
            'item__price',
            'item__cost',
        )
        .annotate(
            total_units_sold=Sum('quantity'),
            total_revenue_generated=Sum('subtotal'),
            total_cost=Sum(cost_expr),
            total_profit=Sum(profit_expr),
        )
    )

    all_sold_products = []
    sold_by_item_id = {}
    for raw_row in all_sold_qs:
        raw_title = (raw_row.get('item__title') or '').strip()
        if raw_title.lower() in PLACEHOLDER_TITLES:
            continue
        rev = float(raw_row.get('total_revenue_generated') or 0.0)
        cost = float(raw_row.get('total_cost') or 0.0)
        profit = float(raw_row.get('total_profit') or 0.0)
        price = round(float(raw_row.get('item__price') or 0.0), 2)
        item_cost_val = float(raw_row.get('item__cost') or 0.0)
        units_sold = int(raw_row.get('total_units_sold') or 0)
        unit_cost = (
            round(item_cost_val, 2)
            if item_cost_val > 0
            else (round(cost / units_sold, 2) if units_sold > 0 else 0.0)
        )
        unit_margin_pct = round(((price - unit_cost) / price) * 100, 1) if price > 0 else None
        category_label = _clean_category_label(raw_row.get('item__category__name'))
        product_row = {
            'item_id': raw_row['item__id'],
            'item__id': raw_row['item__id'],
            'item__title': raw_row['item__title'],
            'item__category__name': raw_row.get('item__category__name'),
            'item__price': price,
            'price': price,
            'unit_cost': unit_cost,
            'unit_margin_pct': unit_margin_pct,
            'category_label': category_label,
            'category_color': category_color_map.get(category_label, CATEGORY_OTHER_COLOR),
            'total_units_sold': units_sold,
            'total_revenue_generated': round(rev, 2),
            'cost': round(cost, 2),
            'gross_profit': round(profit, 2),
            'gross_margin_pct': round((profit / rev) * 100, 1) if rev > 0 else None,
        }
        all_sold_products.append(product_row)
        sold_by_item_id[product_row['item_id']] = product_row

    # Fetch active catalog items once; reuse its count when no category filter is active.
    active_items_qs = (
        Item.objects.filter(is_active=True)
        .annotate(_norm_title=Lower(Trim('title')))
        .exclude(Q(title__isnull=True) | Q(_norm_title__in=PLACEHOLDER_TITLES))
        .select_related('category')
    )
    if active_category is not None:
        total_catalog_skus = active_items_qs.count()
        active_items_qs = active_items_qs.filter(
            _build_category_q(raw_category_filter_values, prefix='category')
        )
        active_items_list = list(active_items_qs)
    else:
        active_items_list = list(active_items_qs)
        total_catalog_skus = len(active_items_list)

    # Row 3: Business Signals.
    sold_skus = len(all_sold_products)
    sell_through_pct = round((sold_skus / total_catalog_skus) * 100, 1) if total_catalog_skus > 0 else 0.0

    if category_breakdown:
        top_cat_label = category_breakdown[0]['label']
        top_cat_pct = category_breakdown[0]['pct']
    else:
        top_cat_label = 'N/A'
        top_cat_pct = 0.0

    low_margin_20_count = sum(
        1 for p in all_sold_products
        if p['gross_margin_pct'] is not None and p['gross_margin_pct'] < 20.0
    )

    signals = {
        'active_catalog': {
            'sold_skus': sold_skus,
            'total_skus': total_catalog_skus,
            'sell_through_pct': sell_through_pct,
        },
        'concentration_risk': {
            'top_category': top_cat_label,
            'top_category_pct': top_cat_pct,
            'is_warning': top_cat_pct > 50.0,
        },
        'margin_alert': {
            'low_margin_count': low_margin_20_count,
            'threshold_pct': 20,
            'is_warning': low_margin_20_count > 0,
        },
    }

    # Row 4: Tabbed Products.
    def _decorate_tab_rows(rows):
        max_rev = max((r['total_revenue_generated'] for r in rows), default=0.0)
        decorated = []
        for idx, row in enumerate(rows[:MAX_PRODUCT_TAB_ROWS], start=1):
            item_copy = dict(row)
            item_copy['revenue_bar_pct'] = (
                round((item_copy['total_revenue_generated'] / max_rev) * 100, 1)
                if max_rev > 0 else 0.0
            )
            item_copy['rank_padded'] = f"{idx:02d}"
            decorated.append(item_copy)
        return decorated

    top_revenue_all = sorted(
        all_sold_products,
        key=lambda p: (-p['total_revenue_generated'], -p['total_units_sold'], (p['item__title'] or '').lower()),
    )
    low_margin_all = sorted(
        [p for p in all_sold_products if p['gross_margin_pct'] is not None and p['gross_margin_pct'] < 25.0],
        key=lambda p: (p['gross_margin_pct'], -p['total_revenue_generated'], (p['item__title'] or '').lower()),
    )

    slow_movers_pool = []
    for item in active_items_list:
        if (item.title or '').strip().lower() in PLACEHOLDER_TITLES:
            continue
        sold_entry = sold_by_item_id.get(item.id)
        if sold_entry is not None:
            slow_movers_pool.append(sold_entry)
        else:
            raw_cat = item.category.name if item.category else None
            cat_label = _clean_category_label(raw_cat)
            price = round(float(item.price or 0.0), 2)
            unit_cost = round(float(item.cost or 0.0), 2)
            unit_margin_pct = round(((price - unit_cost) / price) * 100, 1) if price > 0 else None
            slow_movers_pool.append({
                'item_id': item.id,
                'item__id': item.id,
                'item__title': item.title,
                'item__category__name': raw_cat,
                'item__price': price,
                'price': price,
                'unit_cost': unit_cost,
                'unit_margin_pct': unit_margin_pct,
                'category_label': cat_label,
                'category_color': category_color_map.get(cat_label, CATEGORY_OTHER_COLOR),
                'total_units_sold': 0,
                'total_revenue_generated': 0.0,
                'cost': 0.0,
                'gross_profit': 0.0,
                'gross_margin_pct': None,
            })

    slow_movers_all = sorted(
        slow_movers_pool,
        key=lambda p: (p['total_units_sold'], p['total_revenue_generated'], (p['item__title'] or '').lower()),
    )

    top_revenue_rows = _decorate_tab_rows(top_revenue_all)
    low_margin_rows = _decorate_tab_rows(low_margin_all)
    slow_movers_rows = _decorate_tab_rows(slow_movers_all)

    products_tabs = {
        'top_revenue': top_revenue_rows,
        'low_margin': low_margin_rows,
        'slow_movers': slow_movers_rows,
        'totals': {
            'top_revenue': len(top_revenue_all),
            'low_margin': len(low_margin_all),
            'slow_movers': len(slow_movers_all),
        },
    }

    top_products = top_revenue_rows[:8]
    product_categories = [c['label'] for c in category_breakdown]

    trend_data, kpi_sparklines = _build_trend_and_sparklines(
        paid_statuses=paid_statuses,
        active_range=active_range,
        anchor_date=anchor_date,
        sorted_yms=sorted_yms,
        sel_ym=sel_ym,
        start_d=range_start_d,
        end_d=range_end_d,
        cat_q=cat_q,
        now_local=now_local,
        partial_yms=partial_yms,
        month_max_days=month_max_days,
    )

    result = {
        'current_month_name': current_month_name,
        'monthly_revenue': float(monthly_revenue),
        'revenue_basis': revenue_basis,
        'product_revenue': float(product_revenue),
        'order_revenue': float(order_revenue),
        'total_discounts': float(total_discounts),
        'monthly_orders_count': monthly_orders_count,
        'avg_order_value': round(avg_order_value, 2),
        'active_customers_count': active_customers_count,
        'abandoned_carts_count': abandoned_carts_count,
        'top_products': top_products,
        'top_product_star': top_products[0] if top_products else None,
        # Period-over-Period deltas (additive keys only — existing contract above is unchanged)
        'prior_month_name': prior_month_name,
        'monthly_revenue_mom_pct': monthly_revenue_mom_pct,
        'monthly_orders_mom_pct': monthly_orders_mom_pct,
        'avg_order_value_mom_pct': avg_order_value_mom_pct,
        'prior_aov': prior_aov,
        'abandoned_carts_mom_pct': abandoned_carts_mom_pct,
        # Reconciled margin, units, AOV benchmark, and abandonment metrics
        'gross_cost': gross_cost,
        'gross_profit': gross_profit,
        'gross_margin_pct': gross_margin_pct,
        'total_units_sold': total_units_sold,
        'avg_units_per_order': avg_units_per_order,
        'historical_avg_aov': historical_avg_aov,
        'abandonment_rate_pct': abandonment_rate_pct,
        'abandoned_potential_revenue': abandoned_potential_revenue,
        'abandonment_rate_delta_pp': abandonment_rate_delta_pp,
        # Global filter metadata, month selector, and category cross-filter
        'active_range': active_range,
        'active_range_label': active_range_label,
        'comparison_label': comparison_label,
        'filter_start': filter_start,
        'filter_end': filter_end,
        'anchor_date': anchor_date.isoformat(),
        'available_months': available_months,
        'active_month_key': active_month_key,
        'is_partial_month': is_partial_month,
        'active_category': active_category,
        'product_categories': product_categories,
        'category_breakdown': category_breakdown,
        'category_breakdown_json': json.dumps(category_breakdown),
        # Signals, tabbed products, and chart payloads
        'signals': signals,
        'total_catalog_skus': total_catalog_skus,
        'total_matching_products': len(all_sold_products),
        'products_tabs_json': json.dumps(products_tabs),
        'trend_data_json': json.dumps(trend_data),
        'kpi_sparklines_json': json.dumps(kpi_sparklines),
    }
    if use_cache and cache_key is not None:
        cache.set(cache_key, result, timeout=DASHBOARD_CACHE_TTL)
    return dict(result)


def get_product_performance_series(
    item_id: int,
    range_key=None,
    start_date=None,
    end_date=None,
    month=None,
) -> dict:
    """
    Monthly revenue/units time series plus margin, top locations, and buyer
    repeat-purchase profile for a single product (Dashboard slide-over drawer).

    Optional period arguments slice the returned chart series while preserving
    full-history KPI totals, margin breakdown, locations, and purchase profile.

    Returns None if the product doesn't exist.
    """
    item = Item.objects.filter(id=item_id).select_related('category', 'brand').first()
    if not item:
        return None

    paid_statuses = [OrderStatus.PAID, OrderStatus.SHIPPED, OrderStatus.DELIVERED]

    paid_items_qs = OrderItem.objects.filter(
        item_id=item_id,
        order__status__in=paid_statuses,
    )

    cost_expr = ExpressionWrapper(
        F('unit_cost') * F('quantity'),
        output_field=DecimalField(max_digits=12, decimal_places=2)
    )
    agg = paid_items_qs.aggregate(
        item_count=Count('id'),
        rev=Sum('subtotal'),
        cost=Sum(cost_expr),
        units=Sum('quantity'),
    )

    # Monthly series bucketed in Python for SQLite/Postgres parity.
    monthly_rev = defaultdict(float)
    monthly_units = defaultdict(int)
    monthly_order_ids = defaultdict(set)
    month_max_days = {}

    dated_rows = paid_items_qs.filter(order__ordered_date__isnull=False).values_list(
        'order_id', 'order__ordered_date', 'subtotal', 'quantity'
    )
    for order_id, ordered_dt, subtotal, quantity in dated_rows:
        local_dt = _to_local_dt(ordered_dt)
        if local_dt is None:
            continue
        ym = (local_dt.year, local_dt.month)
        monthly_rev[ym] += float(subtotal or 0.0)
        monthly_units[ym] += int(quantity or 0)
        monthly_order_ids[ym].add(order_id)
        month_max_days[ym] = max(month_max_days.get(ym, 0), local_dt.day)

    sorted_yms = sorted(monthly_rev.keys() | monthly_units.keys() | monthly_order_ids.keys())
    full_months = [date(y, m, 1).strftime("%b '%y") for y, m in sorted_yms]
    full_month_keys = [f'{y:04d}-{m:02d}' for y, m in sorted_yms]
    full_revenue = [round(monthly_rev[ym], 2) for ym in sorted_yms]
    full_units = [monthly_units[ym] for ym in sorted_yms]
    total_orders = sum(len(monthly_order_ids[ym]) for ym in sorted_yms)
    full_total_revenue = round(sum(full_revenue), 2)
    full_total_units = sum(full_units)

    now_local = _to_local_dt(timezone.now())
    days_elapsed = None
    days_in_m = None
    full_rem_rev = [0.0] * len(sorted_yms)
    full_rem_units = [0] * len(sorted_yms)
    projected_total = None

    if sorted_yms:
        last_ym = sorted_yms[-1]
        ly, lm = last_ym
        days_in_m = calendar.monthrange(ly, lm)[1]
        obs_day = month_max_days[last_ym]
        if last_ym == (now_local.year, now_local.month):
            obs_day = min(days_in_m, max(obs_day, now_local.day))
        is_partial_last_month = (last_ym >= (now_local.year, now_local.month)) or (0 < obs_day < 25)
        if is_partial_last_month:
            days_elapsed = max(1, min(days_in_m, obs_day if obs_day > 0 else 1))
            w = min(0.75, days_elapsed / days_in_m)

            # Revenue projection (blended with prior-year same month when available).
            actual_rev = monthly_rev[last_ym]
            py_rev = monthly_rev.get((ly - 1, lm), 0.0)
            rr_rev = actual_rev * (days_in_m / days_elapsed)
            proj_rev = (
                max(actual_rev, w * rr_rev + (1.0 - w) * py_rev)
                if py_rev > 0
                else max(actual_rev, rr_rev)
            )
            proj_rev = round(proj_rev, 2)
            rem_rev = round(max(0.0, proj_rev - actual_rev), 2)

            # Units projection (blended with prior-year same month when available).
            actual_units = monthly_units[last_ym]
            py_units = float(monthly_units.get((ly - 1, lm), 0))
            rr_units = actual_units * (days_in_m / days_elapsed)
            proj_units = (
                max(actual_units, w * rr_units + (1.0 - w) * py_units)
                if py_units > 0
                else max(actual_units, rr_units)
            )
            proj_units = int(round(proj_units))
            rem_units = max(0, proj_units - int(actual_units))

            full_rem_rev[-1] = rem_rev
            full_rem_units[-1] = rem_units
            full_months[-1] = f"{full_months[-1]}*"
            projected_total = {
                'revenue': proj_rev,
                'units': proj_units,
            }
    else:
        is_partial_last_month = False

    # Slice chart arrays according to optional global period filter while keeping full-history totals.
    n_months = len(sorted_yms)
    has_period_param = any(
        val is not None and str(val).strip() != ''
        for val in (range_key, start_date, end_date, month)
    )
    if not has_period_param:
        keep_indices = list(range(n_months))
    else:
        active_range, parsed_start, parsed_end, _parsed_ym = _normalize_range(
            range_key, start_date, end_date, month=month
        )
        if active_range == '6m':
            keep_indices = list(range(max(0, n_months - 6), n_months))
        elif active_range in ('1y', 'latest', 'month'):
            keep_indices = list(range(max(0, n_months - 12), n_months))
        elif active_range == 'custom' and parsed_start and parsed_end:
            start_ym = (parsed_start.year, parsed_start.month)
            end_ym = (parsed_end.year, parsed_end.month)
            keep_indices = [
                idx for idx, ym in enumerate(sorted_yms)
                if start_ym <= ym <= end_ym
            ]
        else:
            keep_indices = list(range(n_months))

    months = [full_months[i] for i in keep_indices]
    month_keys = [full_month_keys[i] for i in keep_indices]
    revenue = [full_revenue[i] for i in keep_indices]
    units = [full_units[i] for i in keep_indices]
    rem_rev_list = [full_rem_rev[i] for i in keep_indices]
    rem_units_list = [full_rem_units[i] for i in keep_indices]

    if is_partial_last_month and sorted_yms and (n_months - 1) in keep_indices:
        partial_index = len(months) - 1
    else:
        partial_index = None
        is_partial_last_month = False
        projected_total = None
        days_elapsed = None
        days_in_m = None

    # Margin breakdown from paid OrderItems, falling back to unit margin when zero paid orders.
    if agg['item_count']:
        gross_rev = float(agg['rev'] or 0.0)
        gross_cost = round(float(agg['cost'] or 0.0), 2)
        gross_profit = round(gross_rev - gross_cost, 2)
        gross_margin_pct = round((gross_profit / gross_rev) * 100, 1) if gross_rev > 0 else 0.0
    else:
        unit_price = float(item.price or 0.0)
        unit_cost = float(item.cost or 0.0)
        gross_cost = round(unit_cost, 2)
        gross_profit = round(unit_price - unit_cost, 2)
        gross_margin_pct = round((gross_profit / unit_price) * 100, 1) if unit_price > 0 else 0.0

    # Top buyer locations from distinct paid orders containing this product.
    paid_orders = list(
        Order.objects.filter(
            id__in=paid_items_qs.values('order_id')
        ).select_related('user__profile')
    )
    total_loc_orders = len(paid_orders)
    top_locations = []
    if total_loc_orders > 0:
        loc_records = []
        for order in paid_orders:
            profile = getattr(order.user, 'profile', None)
            country = (profile.country or '').strip() if profile else ''
            province = (profile.province or '').strip() if profile else ''
            city = (profile.city or '').strip() if profile else ''
            loc_records.append((country, province, city))

        country_counts = Counter(c or 'Unspecified' for c, _p, _ci in loc_records)
        top_country, top_country_cnt = country_counts.most_common(1)[0]
        if top_country != 'Unspecified' and (top_country_cnt / total_loc_orders) > 0.90:
            if any(p for _c, p, _ci in loc_records):
                chosen_counts = Counter(p or 'Unspecified' for _c, p, _ci in loc_records)
            elif any(ci for _c, _p, ci in loc_records):
                chosen_counts = Counter(ci or 'Unspecified' for _c, _p, ci in loc_records)
            else:
                chosen_counts = country_counts
        else:
            chosen_counts = country_counts

        sorted_locs = sorted(chosen_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:4]
        top_locations = [
            {
                'label': label,
                'orders': count,
                'pct': round((count / total_loc_orders) * 100, 1),
            }
            for label, count in sorted_locs
        ]

    # Repeat-buyer purchase profile across the buyer's total paid order history.
    buyer_ids = {order.user_id for order in paid_orders if order.user_id is not None}
    if buyer_ids:
        buyer_counts = Order.objects.filter(
            user_id__in=buyer_ids,
            status__in=paid_statuses,
        ).values('user_id').annotate(cnt=Count('id'))
        returning_buyers_count = sum(1 for row in buyer_counts if row['cnt'] >= 2)
        new_buyers_count = sum(1 for row in buyer_counts if row['cnt'] == 1)
        total_buyers = len(buyer_ids)
        new_buyers_pct = round((new_buyers_count / total_buyers) * 100, 1) if total_buyers > 0 else 0.0
        returning_buyers_pct = round((returning_buyers_count / total_buyers) * 100, 1) if total_buyers > 0 else 0.0
        total_units_all = int(agg['units'] or 0)
        avg_units_per_order = round(total_units_all / total_loc_orders, 1) if total_loc_orders > 0 else 0.0
    else:
        new_buyers_count = 0
        returning_buyers_count = 0
        new_buyers_pct = 0.0
        returning_buyers_pct = 0.0
        avg_units_per_order = 0.0

    return {
        'item_id': item_id,
        'title': item.title,
        'category': _clean_category_label(item.category.name if item.category else None),
        'brand': item.brand.name if item.brand else 'Generic',
        'price': float(item.price),
        'months': months,
        'month_keys': month_keys,
        'is_partial_last_month': is_partial_last_month,
        'partial_index': partial_index,
        'partial_days_elapsed': days_elapsed if partial_index is not None else None,
        'partial_days_in_month': days_in_m if partial_index is not None else None,
        'revenue': revenue,
        'units': units,
        'projected_remaining': {
            'revenue': rem_rev_list,
            'units': rem_units_list,
        },
        'projected_total': projected_total,
        'total_revenue': full_total_revenue,
        'total_units': full_total_units,
        'total_orders': total_orders,
        'gross_cost': gross_cost,
        'gross_profit': gross_profit,
        'gross_margin_pct': gross_margin_pct,
        'top_locations': top_locations,
        'purchase_profile': {
            'new_buyers_count': new_buyers_count,
            'returning_buyers_count': returning_buyers_count,
            'new_buyers_pct': new_buyers_pct,
            'returning_buyers_pct': returning_buyers_pct,
            'avg_units_per_order': avg_units_per_order,
        },
    }


def _format_top_products(top_products_raw: list) -> list:
    formatted = []
    for p in top_products_raw:
        formatted.append({
            'product_id': p.get('item__id'),
            'title': p.get('item__title'),
            'category': p.get('item__category__name'),
            'price': float(p.get('item__price') or 0.0),
            'total_units_sold': int(p.get('total_units_sold') or 0),
            'total_revenue_generated': float(p.get('total_revenue_generated') or 0.0),
        })
    return formatted


def _format_top_product_star(star_raw: dict) -> dict:
    if not star_raw:
        return None
    return {
        'product_id': star_raw.get('item__id'),
        'title': star_raw.get('item__title'),
        'category': star_raw.get('item__category__name'),
        'price': float(star_raw.get('item__price') or 0.0),
        'total_units_sold': int(star_raw.get('total_units_sold') or 0),
        'total_revenue_generated': float(star_raw.get('total_revenue_generated') or 0.0),
    }


def get_internal_metrics_service(metric_type: str = 'overview') -> tuple:
    """
    Internal business metrics service for AI orchestrator consumption.
    """
    from apps.analytics.services.forecast_service import get_forecast_data

    cleaned_type = (metric_type or 'overview').lower().strip()

    valid_types = {
        'overview', 'kpis', 'forecast', 'sales_trend',
        'category_distribution', 'top_products', 'all'
    }

    if cleaned_type not in valid_types:
        return {
            'error': 'Bad Request',
            'detail': 'Invalid metric_type. Supported values: overview, kpis, forecast, sales_trend, category_distribution, top_products, all',
        }, 400

    if cleaned_type in ('overview', 'kpis'):
        kpis = get_dashboard_kpis()
        monthly_rev = float(kpis['monthly_revenue'])
        payload = {
            'metric_type': cleaned_type,
            'current_month': kpis['current_month_name'],
            'monthly_revenue': monthly_rev,
            'revenue_basis': kpis.get('revenue_basis', 'product_subtotal'),
            'product_revenue': float(kpis.get('product_revenue', monthly_rev)),
            'order_revenue': float(kpis.get('order_revenue', monthly_rev)),
            'total_discounts': float(kpis.get('total_discounts', 0.0)),
            'monthly_orders': int(kpis['monthly_orders_count']),
            'avg_order_value': float(kpis['avg_order_value']),
            'active_customers': int(kpis['active_customers_count']),
            'abandoned_carts': int(kpis['abandoned_carts_count']),
            'top_product_star': _format_top_product_star(kpis['top_product_star']),
        }
        return payload, 200

    elif cleaned_type in ('forecast', 'sales_trend'):
        forecast_data = get_forecast_data()
        payload = {
            'metric_type': cleaned_type,
            'revenue_basis': 'order_total',
            'historical_trend': {
                'months': forecast_data['months_labels'],
                'revenue': [float(r) for r in forecast_data['historical_revenue']],
            },
            'forecast_3_months': {
                'months': forecast_data['forecast_months'],
                'projected_revenue': [float(r) for r in forecast_data['forecast_revenue']],
                'upper_bound': [float(r) for r in forecast_data['forecast_upper']],
                'lower_bound': [float(r) for r in forecast_data['forecast_lower']],
            },
            'next_month_projected': float(forecast_data['next_month_projected']),
            'mom_growth_pct': float(forecast_data['mom_growth']),
            'seasonality_index': float(forecast_data['seasonality_index']),
        }
        return payload, 200

    elif cleaned_type == 'category_distribution':
        forecast_data = get_forecast_data()
        categories_data = [
            {'category': label, 'revenue': float(rev)}
            for label, rev in zip(
                forecast_data['category_labels'], forecast_data['category_revenues'], strict=False
            )
        ]
        payload = {
            'metric_type': 'category_distribution',
            'revenue_basis': 'product_subtotal',
            'categories': categories_data,
            'total_category_revenue': round(sum(float(r) for r in forecast_data['category_revenues']), 2),
        }
        return payload, 200

    elif cleaned_type == 'top_products':
        kpis = get_dashboard_kpis()
        top_prods = _format_top_products(kpis['top_products'])
        payload = {
            'metric_type': 'top_products',
            'revenue_basis': 'product_subtotal',
            'total_returned': len(top_prods),
            'top_products': top_prods,
        }
        return payload, 200

    elif cleaned_type == 'all':
        kpis = get_dashboard_kpis()
        forecast_data = get_forecast_data()
        categories_data = [
            {'category': label, 'revenue': float(rev)}
            for label, rev in zip(
                forecast_data['category_labels'], forecast_data['category_revenues'], strict=False
            )
        ]
        monthly_rev = float(kpis['monthly_revenue'])
        payload = {
            'metric_type': 'all',
            'overview': {
                'current_month': kpis['current_month_name'],
                'monthly_revenue': monthly_rev,
                'revenue_basis': kpis.get('revenue_basis', 'product_subtotal'),
                'product_revenue': float(kpis.get('product_revenue', monthly_rev)),
                'order_revenue': float(kpis.get('order_revenue', monthly_rev)),
                'total_discounts': float(kpis.get('total_discounts', 0.0)),
                'monthly_orders': int(kpis['monthly_orders_count']),
                'avg_order_value': float(kpis['avg_order_value']),
                'active_customers': int(kpis['active_customers_count']),
                'abandoned_carts': int(kpis['abandoned_carts_count']),
                'top_product_star': _format_top_product_star(kpis['top_product_star']),
            },
            'forecast': {
                'revenue_basis': 'order_total',
                'historical_trend': {
                    'months': forecast_data['months_labels'],
                    'revenue': [float(r) for r in forecast_data['historical_revenue']],
                },
                'forecast_3_months': {
                    'months': forecast_data['forecast_months'],
                    'projected_revenue': [float(r) for r in forecast_data['forecast_revenue']],
                    'upper_bound': [float(r) for r in forecast_data['forecast_upper']],
                    'lower_bound': [float(r) for r in forecast_data['forecast_lower']],
                },
                'next_month_projected': float(forecast_data['next_month_projected']),
                'mom_growth_pct': float(forecast_data['mom_growth']),
                'seasonality_index': float(forecast_data['seasonality_index']),
            },
            'category_distribution': {
                'revenue_basis': 'product_subtotal',
                'categories': categories_data,
                'total_category_revenue': round(sum(float(r) for r in forecast_data['category_revenues']), 2),
            },
            'top_products': _format_top_products(kpis['top_products']),
        }
        return payload, 200

    return {
        'error': 'Bad Request',
        'detail': 'Invalid metric_type. Supported values: overview, kpis, forecast, sales_trend, category_distribution, top_products, all',
    }, 400
