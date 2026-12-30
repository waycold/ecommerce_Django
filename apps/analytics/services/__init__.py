"""
apps.analytics.services package initialization.
Exports all domain services across KPIs, Forecasting, ETL, Data Simulation,
Dynamic Sales Query Engine, Margins, Funnel & Promotions, and AI Internal Contracts.
"""

from .etl_service import export_sales_to_excel
from .forecast_service import get_forecast_data
from .funnel_service import calculate_funnel_and_promotions_service
from .generator_service import (
    CATEGORIES_LIST,
    SIMULATOR_LOCK_KEY,
    SIMULATOR_STATUS_KEY,
    generate_dataset_pipeline,
    get_config_filepath,
    get_generation_progress,
    get_simulator_config,
    is_prod_simulator_allowed,
    is_production_environment,
    is_simulator_execution_allowed,
    save_simulator_config,
    start_async_dataset_generation,
    update_progress,
    validate_simulator_config,
)
from .kpi_service import (
    _format_top_product_star,
    _format_top_products,
    get_dashboard_kpis,
    get_internal_metrics_service,
    get_product_performance_series,
)
from .margins_service import calculate_margins_service
from .query_engine_service import dynamic_sales_query_service
from .scenario_service import (
    export_scenario_to_excel,
    export_scenario_to_pdf,
    get_scenario_baseline,
)

__all__ = [
    'get_dashboard_kpis',
    'get_internal_metrics_service',
    'get_product_performance_series',
    '_format_top_products',
    '_format_top_product_star',
    'get_forecast_data',
    'get_scenario_baseline',
    'export_scenario_to_excel',
    'export_scenario_to_pdf',
    'export_sales_to_excel',
    'is_production_environment',
    'is_prod_simulator_allowed',
    'is_simulator_execution_allowed',
    'get_config_filepath',
    'get_simulator_config',
    'validate_simulator_config',
    'save_simulator_config',
    'get_generation_progress',
    'update_progress',
    'generate_dataset_pipeline',
    'start_async_dataset_generation',
    'SIMULATOR_LOCK_KEY',
    'SIMULATOR_STATUS_KEY',
    'CATEGORIES_LIST',
    'dynamic_sales_query_service',
    'calculate_margins_service',
    'calculate_funnel_and_promotions_service',
]
