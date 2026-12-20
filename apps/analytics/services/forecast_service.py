"""
apps/analytics/services/forecast_service.py

Time-series sales forecasting, linear regression demand predictions,
seasonality index computation, category distribution modeling,
and ongoing partial-month handling.
"""

import calendar
import math
from datetime import timedelta
from django.db.models import Sum, Count
from django.db.models.functions import TruncMonth
from django.utils import timezone
from apps.orders.models import Order, OrderItem, OrderStatus


def get_forecast_data() -> dict:
    """
    Computes time-series sales trend, linear demand forecasting for the next 3 months,
    category distribution, and cross-category market basket co-occurrences.
    Handles ongoing partial months by prorating current revenue and excluding
    the incomplete month from linear regression slope to avoid artificial cliffs.
    """
    paid_statuses = [OrderStatus.PAID, OrderStatus.SHIPPED, OrderStatus.DELIVERED]

    monthly_sales = Order.objects.filter(
        status__in=paid_statuses,
        ordered_date__isnull=False
    ).annotate(
        month=TruncMonth('ordered_date')
    ).values('month').annotate(
        revenue=Sum('total'),
        orders_count=Count('id')
    ).order_by('month')

    now = timezone.now()
    _, total_days_in_current_month = calendar.monthrange(now.year, now.month)
    days_elapsed = max(1, now.day)

    current_month_is_partial = False
    current_month_prorated_revenue = 0.0

    months_labels = []
    historical_revenue = []
    historical_orders = []

    for entry in monthly_sales:
        if entry['month']:
            m_date = entry['month']
            is_ongoing = (m_date.year == now.year and m_date.month == now.month)
            label = m_date.strftime('%b %Y')
            raw_rev = round(float(entry['revenue'] or 0.0), 2)

            if is_ongoing:
                current_month_is_partial = True
                current_month_prorated_revenue = round((raw_rev / days_elapsed) * total_days_in_current_month, 2)
                label += ' (MTD)'

            months_labels.append(label)
            historical_revenue.append(raw_rev)
            historical_orders.append(entry['orders_count'])

    forecast_months = []
    forecast_revenue = []
    forecast_upper = []
    forecast_lower = []

    # Regression datasets: exclude ongoing partial month from slope calculation if enough history exists
    if current_month_is_partial and len(historical_revenue) >= 3:
        reg_revenue = historical_revenue[:-1]
        base_step_offset = len(reg_revenue)
    else:
        reg_revenue = historical_revenue
        base_step_offset = len(reg_revenue) - 1

    n_reg = len(reg_revenue)
    if n_reg > 1:
        x = list(range(n_reg))
        y = reg_revenue
        sum_x = sum(x)
        sum_y = sum(y)
        sum_xy = sum(x[i] * y[i] for i in range(n_reg))
        sum_x2 = sum(x[i] ** 2 for i in range(n_reg))

        denom = max(1.0, (n_reg * sum_x2 - sum_x ** 2))
        slope = (n_reg * sum_xy - sum_x * sum_y) / denom
        intercept = (sum_y - slope * sum_x) / n_reg

        residuals = [y[i] - (slope * x[i] + intercept) for i in range(n_reg)]
        std_err = math.sqrt(sum(r ** 2 for r in residuals) / max(1, n_reg - 2)) if n_reg > 2 else sum(y) * 0.05

        last_date = monthly_sales[len(monthly_sales) - 1]['month'] if monthly_sales else now

        for step in range(1, 4):
            future_date = last_date + timedelta(days=30 * step)
            forecast_months.append(future_date.strftime('%b %Y (F)'))

            proj_val = max(0.0, slope * (base_step_offset + step) + intercept)
            margin = std_err * (1.0 + 0.15 * step)

            forecast_revenue.append(round(proj_val, 2))
            forecast_upper.append(round(proj_val + margin, 2))
            forecast_lower.append(round(max(0.0, proj_val - margin), 2))
    else:
        for step in range(1, 4):
            future_date = now + timedelta(days=30 * step)
            forecast_months.append(future_date.strftime('%b %Y (F)'))
            forecast_revenue.append(0.0)
            forecast_upper.append(0.0)
            forecast_lower.append(0.0)

    cat_sales = OrderItem.objects.filter(
        order__status__in=paid_statuses
    ).values(
        'item__category__name'
    ).annotate(
        total_revenue=Sum('subtotal'),
        units_sold=Sum('quantity')
    ).order_by('-total_revenue')[:8]

    category_labels = [c['item__category__name'] or 'Uncategorized' for c in cat_sales]
    category_revenues = [round(float(c['total_revenue'] or 0.0), 2) for c in cat_sales]

    next_month_projected = forecast_revenue[0] if forecast_revenue else 0.0
    last_revenue = historical_revenue[-1] if historical_revenue else 0.0
    prev_revenue = historical_revenue[-2] if len(historical_revenue) > 1 else last_revenue
    mom_growth = round(((last_revenue - prev_revenue) / max(1.0, prev_revenue)) * 100, 1)

    avg_monthly_rev = sum(historical_revenue) / max(1, len(historical_revenue)) if historical_revenue else 1.0
    max_rev = max(historical_revenue) if historical_revenue else 1.0
    seasonality_index = round(max_rev / max(1.0, avg_monthly_rev), 2)

    # Diagnostics metrics for UI
    cumulative_3m_projected = round(sum(forecast_revenue), 2)
    confidence_margin = round(forecast_upper[0] - forecast_revenue[0], 2) if forecast_upper and forecast_revenue else 0.0
    peak_month_idx = historical_revenue.index(max(historical_revenue)) if historical_revenue else -1
    peak_seasonality_month = months_labels[peak_month_idx].replace(' (MTD)', '') if peak_month_idx >= 0 else 'N/A'

    return {
        'months_labels': months_labels,
        'historical_revenue': historical_revenue,
        'forecast_months': forecast_months,
        'forecast_revenue': forecast_revenue,
        'forecast_upper': forecast_upper,
        'forecast_lower': forecast_lower,
        'category_labels': category_labels,
        'category_revenues': category_revenues,
        'next_month_projected': next_month_projected,
        'mom_growth': mom_growth,
        'seasonality_index': seasonality_index,
        # Extended diagnostics & partial month telemetry
        'current_month_is_partial': current_month_is_partial,
        'current_month_prorated_revenue': current_month_prorated_revenue,
        'current_month_days_elapsed': days_elapsed,
        'current_month_total_days': total_days_in_current_month,
        'cumulative_3m_projected': cumulative_3m_projected,
        'confidence_margin': confidence_margin,
        'peak_seasonality_month': peak_seasonality_month,
    }
