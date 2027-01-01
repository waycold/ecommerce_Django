"""
apps/analytics/services/query_engine_service.py

Dynamic multidimensional sales query and aggregation engine.
Allows slicing and dicing sales metrics across temporal (day, week, month, quarter)
and catalog/customer dimensions (product, category, brand, supplier, payment_method, country).
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Sum, Value
from django.db.models.functions import (
    Coalesce,
    TruncDate,
    TruncMonth,
    TruncQuarter,
    TruncWeek,
)
from django.utils.dateparse import parse_date

from apps.orders.models import Order, OrderItem, OrderStatus

VALID_GROUP_BY_DIMENSIONS = {
    'day',
    'week',
    'month',
    'quarter',
    'product',
    'category',
    'brand',
    'supplier',
    'payment_method',
    'country',
}

TEMPORAL_GROUP_BY_DIMENSIONS = {'day', 'week', 'month', 'quarter'}

VALID_SORT_BYS = {'revenue', 'units', 'orders', 'profit'}

_SORT_BY_FIELD_MAP = {
    'revenue': '-revenue',
    'units': '-units_sold',
    'orders': '-orders_count',
    'profit': '-gross_profit',
}


def dynamic_sales_query_service(
    date_from: str | date | datetime | None = None,
    date_to: str | date | datetime | None = None,
    group_by: str = "category",
    metrics: str = "revenue,orders,units",
    status: str | None = None,
    limit: int = 20,
    sort_by: str | None = None,
) -> dict[str, Any]:
    """
    Executes dynamic database aggregations across dimensions and date windows.

    Args:
        date_from (str, optional): ISO date string 'YYYY-MM-DD' or date/datetime object
        date_to (str, optional): ISO date string 'YYYY-MM-DD' or date/datetime object
        group_by (str): Dimension to group by
            ('day'|'week'|'month'|'quarter'|'product'|'category'|'brand'|'supplier'|'payment_method'|'country')
        metrics (str): Comma-separated list of metrics to include
        status (str, optional): Order status filter. Defaults to completed paid orders if omitted.
        limit (int): Max rows returned (clamped between 1 and 100).
        sort_by (str, optional): Optional ranking metric ('revenue'|'units'|'orders'|'profit').
            Temporal dimensions default to newest-first unless sort_by is explicitly provided.

    Returns:
        dict: {query_metadata, summary, revenue_reconciliation, data}
    """
    effective_limit = max(1, min(int(limit), 100))
    cleaned_group_by = str(group_by or "category").lower().strip()
    if cleaned_group_by not in VALID_GROUP_BY_DIMENSIONS:
        cleaned_group_by = "category"

    cleaned_sort_by = str(sort_by).lower().strip() if sort_by else None
    if cleaned_sort_by not in VALID_SORT_BYS:
        cleaned_sort_by = None

    # Base queryset
    queryset = OrderItem.objects.all()

    # Status filter
    if status:
        status_clean = str(status).upper().strip()
        queryset = queryset.filter(order__status=status_clean)
    else:
        paid_statuses = [OrderStatus.PAID, OrderStatus.SHIPPED, OrderStatus.DELIVERED]
        queryset = queryset.filter(order__status__in=paid_statuses)

    # Date range filters
    if date_from:
        if isinstance(date_from, (datetime, date)):
            parsed_from = date_from.date() if isinstance(date_from, datetime) else date_from
        else:
            parsed_from = parse_date(str(date_from).strip())
        if parsed_from:
            queryset = queryset.filter(order__ordered_date__date__gte=parsed_from)

    if date_to:
        if isinstance(date_to, (datetime, date)):
            parsed_to = date_to.date() if isinstance(date_to, datetime) else date_to
        else:
            parsed_to = parse_date(str(date_to).strip())
        if parsed_to:
            queryset = queryset.filter(order__ordered_date__date__lte=parsed_to)

    cost_expr = ExpressionWrapper(
        F('unit_cost') * F('quantity'),
        output_field=DecimalField(max_digits=12, decimal_places=2)
    )
    profit_expr = ExpressionWrapper(
        F('subtotal') - (F('unit_cost') * F('quantity')),
        output_field=DecimalField(max_digits=12, decimal_places=2)
    )

    if cleaned_sort_by is not None:
        primary_order_field = _SORT_BY_FIELD_MAP[cleaned_sort_by]
        effective_sort_by = cleaned_sort_by
    elif cleaned_group_by in TEMPORAL_GROUP_BY_DIMENSIONS:
        primary_order_field = '-group_key'
        effective_sort_by = 'chronological'
    else:
        primary_order_field = '-revenue'
        effective_sort_by = 'revenue'

    # Grouping Annotation & Aggregation
    if cleaned_group_by == 'product':
        order_fields = [primary_order_field]
        if primary_order_field != '-revenue':
            order_fields.append('-revenue')
        order_fields.append('item_id')

        aggregated_data = (
            queryset.values(
                'item_id',
                'item__title',
                'item__category__name',
                'item__brand__name',
            )
            .annotate(
                revenue=Sum('subtotal'),
                orders_count=Count('order_id', distinct=True),
                units_sold=Sum('quantity'),
                total_cost=Sum(cost_expr),
                gross_profit=Sum(profit_expr),
            )
            .order_by(*order_fields)
        )
    else:
        if cleaned_group_by == 'day':
            grouped_qs = queryset.annotate(group_key=TruncDate('order__ordered_date'))
        elif cleaned_group_by == 'week':
            grouped_qs = queryset.annotate(group_key=TruncWeek('order__ordered_date'))
        elif cleaned_group_by == 'month':
            grouped_qs = queryset.annotate(group_key=TruncMonth('order__ordered_date'))
        elif cleaned_group_by == 'quarter':
            grouped_qs = queryset.annotate(group_key=TruncQuarter('order__ordered_date'))
        elif cleaned_group_by == 'category':
            grouped_qs = queryset.annotate(
                group_key=Coalesce('item__category__name', Value('Uncategorized'))
            )
        elif cleaned_group_by == 'brand':
            grouped_qs = queryset.annotate(
                group_key=Coalesce('item__brand__name', Value('Generic'))
            )
        elif cleaned_group_by == 'supplier':
            grouped_qs = queryset.annotate(
                group_key=Coalesce('item__supplier__name', Value('Unknown'))
            )
        elif cleaned_group_by == 'payment_method':
            grouped_qs = queryset.annotate(
                group_key=Coalesce('order__payment_method', Value('CREDIT_CARD'))
            )
        elif cleaned_group_by == 'country':
            grouped_qs = queryset.annotate(
                group_key=Coalesce('order__user__profile__country', Value('United States'))
            )
        else:
            grouped_qs = queryset.annotate(
                group_key=Coalesce('item__category__name', Value('Uncategorized'))
            )

        order_fields = [primary_order_field]
        if primary_order_field not in ('-group_key', '-revenue'):
            order_fields.append('-revenue')

        aggregated_data = (
            grouped_qs.values('group_key')
            .annotate(
                revenue=Sum('subtotal'),
                orders_count=Count('order_id', distinct=True),
                units_sold=Sum('quantity'),
                total_cost=Sum(cost_expr),
                gross_profit=Sum(profit_expr),
            )
            .order_by(*order_fields)
        )

    # Format data list
    data_rows: list[dict[str, Any]] = []

    for row in aggregated_data[:effective_limit]:
        rev = Decimal(str(row['revenue'] or 0.0))
        cost = Decimal(str(row['total_cost'] or 0.0))
        profit = Decimal(str(row['gross_profit'] or 0.0))
        units = int(row['units_sold'] or 0)
        orders = int(row['orders_count'] or 0)

        margin_pct = float(round((profit / rev) * 100, 2)) if rev > 0 else 0.0
        avg_basket = float(round(rev / orders, 2)) if orders > 0 else 0.0

        if cleaned_group_by == 'product':
            row_payload: dict[str, Any] = {
                'dimension': row['item__title'] or 'Unknown Product',
                'item_id': row['item_id'],
                'category': row['item__category__name'] or 'Uncategorized',
                'brand': row['item__brand__name'] or 'Generic',
                'revenue': float(round(rev, 2)),
                'orders_count': orders,
                'units_sold': units,
                'total_cost': float(round(cost, 2)),
                'gross_profit': float(round(profit, 2)),
                'gross_margin_pct': margin_pct,
                'avg_order_value': avg_basket,
            }
        else:
            key_val = row['group_key']
            if hasattr(key_val, 'isoformat'):
                dimension_label = key_val.isoformat()
            else:
                dimension_label = str(key_val) if key_val is not None else "Unknown"

            row_payload = {
                'dimension': dimension_label,
                'revenue': float(round(rev, 2)),
                'orders_count': orders,
                'units_sold': units,
                'total_cost': float(round(cost, 2)),
                'gross_profit': float(round(profit, 2)),
                'gross_margin_pct': margin_pct,
                'avg_order_value': avg_basket,
            }

        data_rows.append(row_payload)

    # Summary over the whole filtered queryset (OrderItem.subtotal = Product Revenue)
    summary_agg = queryset.aggregate(
        total_rev=Sum('subtotal'),
        total_orders=Count('order_id', distinct=True),
        total_units=Sum('quantity'),
        total_cost=Sum(cost_expr),
        total_profit=Sum(profit_expr),
    )

    tot_rev = Decimal(str(summary_agg['total_rev'] or 0.0))
    tot_orders = int(summary_agg['total_orders'] or 0)
    tot_units = int(summary_agg['total_units'] or 0)
    tot_profit = Decimal(str(summary_agg['total_profit'] or 0.0))
    tot_margin = float(round((tot_profit / tot_rev) * 100, 2)) if tot_rev > 0 else 0.0
    tot_aov = float(round(tot_rev / tot_orders, 2)) if tot_orders > 0 else 0.0

    # Order-level reconciliation across distinct matched orders (net of discounts)
    order_reconciliation_agg = Order.objects.filter(
        id__in=queryset.values('order_id').distinct()
    ).aggregate(
        order_revenue=Sum('total'),
        total_discounts=Sum('discount'),
    )
    tot_order_rev = Decimal(str(order_reconciliation_agg['order_revenue'] or 0.0))
    tot_discounts = Decimal(str(order_reconciliation_agg['total_discounts'] or 0.0))

    return {
        'query_metadata': {
            'group_by': cleaned_group_by,
            'sort_by': effective_sort_by,
            'metrics': metrics,
            'date_from': date_from,
            'date_to': date_to,
            'status': status,
            'limit': effective_limit,
            'total_groups': len(aggregated_data),
            'revenue_basis': 'product_subtotal',
        },
        'summary': {
            'total_revenue': float(round(tot_rev, 2)),
            'total_orders': tot_orders,
            'total_units': tot_units,
            'avg_order_value': tot_aov,
            'total_gross_profit': float(round(tot_profit, 2)),
            'avg_gross_margin_pct': tot_margin,
        },
        'revenue_reconciliation': {
            'revenue_basis': 'product_subtotal',
            'product_revenue': float(round(tot_rev, 2)),
            'order_revenue': float(round(tot_order_rev, 2)),
            'total_discounts': float(round(tot_discounts, 2)),
        },
        'data': data_rows,
    }
