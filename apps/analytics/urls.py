from django.urls import path
from apps.analytics.views import (
    DashboardView,
    ScenarioLabView,
    ScenarioBaselineView,
    ScenarioExportExcelView,
    ScenarioExportPdfView,
    SimulatorView,
    AnalyticsChatView,
    ExportSalesExcelView,
    SimulatorConfigView,
    GenerateDatasetView,
    GenerationProgressView,
    ProductPerformanceView
)

app_name = 'analytics'

urlpatterns = [
    path('dashboard/', DashboardView.as_view(), name='dashboard'),
    path('scenario-lab/', ScenarioLabView.as_view(), name='scenario_lab'),
    path('api/scenario-baseline/', ScenarioBaselineView.as_view(), name='scenario_baseline'),
    path('api/scenario-export/excel/', ScenarioExportExcelView.as_view(), name='scenario_export_excel'),
    path('scenario-lab/export-pdf/', ScenarioExportPdfView.as_view(), name='scenario_export_pdf'),
    path('forecast/', ScenarioLabView.as_view(), name='forecast'),
    path('simulator/', SimulatorView.as_view(), name='simulator'),
    path('chat/', AnalyticsChatView.as_view(), name='ai_chat'),
    path('export/excel/', ExportSalesExcelView.as_view(), name='export_excel'),
    path('api/simulator-config/', SimulatorConfigView.as_view(), name='simulator_config'),
    path('api/generate-dataset/', GenerateDatasetView.as_view(), name='generate_dataset'),
    path('api/generation-progress/', GenerationProgressView.as_view(), name='generation_progress'),
    path('api/product-performance/<int:item_id>/', ProductPerformanceView.as_view(), name='product_performance'),
]
