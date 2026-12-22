/*
 * static/js/chartTheme.js
 *
 * Centralized Chart.js theme, formatting helpers, crosshair plugin, and dataset defaults
 * shared across all Analytics Portal views.
 * Source of truth: DESIGN.md Section 3.7.
 */

(function (global) {
    'use strict';

    const PALETTE = {
        bgCanvas: '#09090C',
        bgRail: '#070709',
        bgSurface: '#17171D',
        bgElevated: '#21212A',
        bgActive: '#2B2B36',
        borderStructural: 'rgba(255, 255, 255, 0.08)',
        borderGrid: 'rgba(255, 255, 255, 0.04)',
        textPrimary: '#F2F2F5',
        textSecondary: '#9A9AA6',
        textMuted: '#656572',
        accentPrimary: '#5B8DEF',
        accentPrimaryHover: '#73A0F5',
        accentPrimaryMuted: 'rgba(91, 141, 239, 0.14)',
        accentBarMuted: 'rgba(91, 141, 239, 0.28)',
        semanticPositive: '#34B37E',
        semanticWarning: '#D99B26',
        semanticNegative: '#E05260',
        categorical: [
            '#5B8DEF', // Steel Blue
            '#34B37E', // Sage Emerald
            '#D99B26', // Warm Amber
            '#D96B78', // Muted Coral
            '#4EA8B8', // Slate Teal
        ],
        catOther: '#6E7385',
    };

    const FONTS = {
        sans: "'DM Sans', 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
        mono: "'DM Mono', 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace",
    };

    function formatCompactCurrency(value) {
        const num = Number(value) || 0;
        const abs = Math.abs(num);
        const sign = num < 0 ? '-' : '';
        if (abs >= 1000000) {
            return sign + '$' + (abs / 1000000).toFixed(1).replace(/\.0$/, '') + 'M';
        }
        if (abs >= 1000) {
            const decimals = abs >= 100000 || abs % 1000 === 0 ? 0 : 1;
            return sign + '$' + (abs / 1000).toFixed(decimals).replace(/\.0$/, '') + 'k';
        }
        return sign + '$' + Math.round(abs).toString();
    }

    function formatExactCurrency(value) {
        const num = Number(value) || 0;
        const abs = Math.abs(num);
        const sign = num < 0 ? '-' : '';
        return sign + '$' + abs.toLocaleString('en-US', {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
        });
    }

    function formatCompactNumber(value) {
        const num = Number(value) || 0;
        const abs = Math.abs(num);
        const sign = num < 0 ? '-' : '';
        if (abs >= 1000000) {
            return sign + (abs / 1000000).toFixed(1).replace(/\.0$/, '') + 'M';
        }
        if (abs >= 1000) {
            return sign + (abs / 1000).toFixed(abs >= 10000 ? 0 : 1).replace(/\.0$/, '') + 'k';
        }
        return sign + Math.round(abs).toLocaleString('en-US');
    }

    function formatPercent(value, decimals) {
        const d = typeof decimals === 'number' ? decimals : 1;
        const num = Number(value) || 0;
        return num.toFixed(d) + '%';
    }

    function formatCategoryLabel(rawName) {
        if (!rawName || !String(rawName).trim()) return 'Uncategorized';
        return String(rawName)
            .replace(/_/g, ' ')
            .replace(/\s+/g, ' ')
            .trim()
            .replace(/\s+and\s+/gi, ' & ');
    }

    function toRgba(color, alpha) {
        if (!color) return 'rgba(91, 141, 239, ' + alpha + ')';
        const trimmed = String(color).trim();
        if (trimmed.startsWith('rgb(')) {
            return trimmed.replace('rgb(', 'rgba(').replace(')', ', ' + alpha + ')');
        }
        if (trimmed.startsWith('rgba(')) {
            const parts = trimmed.slice(5, -1).split(',').map(function (p) { return p.trim(); });
            return 'rgba(' + parts[0] + ', ' + parts[1] + ', ' + parts[2] + ', ' + alpha + ')';
        }
        let hex = trimmed.replace('#', '');
        if (hex.length === 3) {
            hex = hex[0] + hex[0] + hex[1] + hex[1] + hex[2] + hex[2];
        }
        if (hex.length !== 6) return trimmed;
        const r = parseInt(hex.slice(0, 2), 16);
        const g = parseInt(hex.slice(2, 4), 16);
        const b = parseInt(hex.slice(4, 6), 16);
        if (Number.isNaN(r) || Number.isNaN(g) || Number.isNaN(b)) return trimmed;
        return 'rgba(' + r + ', ' + g + ', ' + b + ', ' + alpha + ')';
    }

    /**
     * Subtle vertical crosshair guide drawn behind tooltips on hover for bar/line charts.
     */
    const verticalCrosshairPlugin = {
        id: 'verticalCrosshair',
        beforeDatasetsDraw: function (chart) {
            const tooltip = chart.tooltip;
            if (!tooltip || !tooltip.getActiveElements) return;
            const active = tooltip.getActiveElements();
            if (!active || active.length === 0) return;

            const x = active[0].element.x;
            const area = chart.chartArea;
            if (!area) return;

            const ctx = chart.ctx;
            ctx.save();
            ctx.beginPath();
            ctx.moveTo(x, area.top);
            ctx.lineTo(x, area.bottom);
            ctx.lineWidth = 1;
            ctx.strokeStyle = PALETTE.borderStructural;
            ctx.stroke();
            ctx.restore();
        },
    };

    /**
     * Draws a crisp 1px dashed Steel Blue outline around non-zero bars in any
     * dataset flagged with `isProjection: true` (used for stacked MTD run-rate segments).
     */
    const dashedProjectionBarPlugin = {
        id: 'dashedProjectionBar',
        afterDatasetsDraw: function (chart) {
            const ctx = chart.ctx;
            chart.data.datasets.forEach(function (dataset, datasetIndex) {
                if (!dataset || !dataset.isProjection) return;
                const meta = chart.getDatasetMeta(datasetIndex);
                if (!meta || meta.hidden) return;
                meta.data.forEach(function (bar, idx) {
                    const rawVal = Number(dataset.data && dataset.data[idx]);
                    if (!rawVal || rawVal <= 0 || !bar) return;
                    const props = bar.getProps(['x', 'y', 'base', 'width'], true);
                    const x = props.x - props.width / 2;
                    const top = Math.min(props.y, props.base);
                    const height = Math.abs(props.base - props.y);
                    if (height < 1 || props.width < 1) return;
                    const r = Math.min(3, props.width / 2, height / 2);

                    ctx.save();
                    ctx.beginPath();
                    ctx.setLineDash([4, 3]);
                    ctx.lineWidth = 1;
                    ctx.strokeStyle = 'rgba(91, 141, 239, 0.65)';
                    ctx.moveTo(x + r, top);
                    ctx.lineTo(x + props.width - r, top);
                    ctx.quadraticCurveTo(x + props.width, top, x + props.width, top + r);
                    ctx.lineTo(x + props.width, top + height);
                    ctx.lineTo(x, top + height);
                    ctx.lineTo(x, top + r);
                    ctx.quadraticCurveTo(x, top, x + r, top);
                    ctx.stroke();
                    ctx.restore();
                });
            });
        },
    };

    function buildTooltipOptions(valueFormatter, titleFormatter) {
        const callbacks = {};
        if (typeof titleFormatter === 'function') {
            callbacks.title = function (items) {
                return titleFormatter(items);
            };
        }
        if (typeof valueFormatter === 'function') {
            callbacks.label = function (ctxItem) {
                return valueFormatter(ctxItem);
            };
        }

        return {
            backgroundColor: PALETTE.bgElevated,
            titleColor: PALETTE.textPrimary,
            bodyColor: '#D8D8E0',
            borderColor: PALETTE.borderStructural,
            borderWidth: 1,
            padding: 10,
            cornerRadius: 8,
            displayColors: true,
            boxWidth: 8,
            boxHeight: 8,
            boxPadding: 5,
            titleFont: { family: FONTS.sans, size: 12, weight: '600' },
            bodyFont: { family: FONTS.mono, size: 12, weight: '400' },
            callbacks: callbacks,
        };
    }

    function buildCartesianScales(options) {
        const cfg = options || {};
        const yFormatter = typeof cfg.yFormatter === 'function'
            ? cfg.yFormatter
            : formatCompactCurrency;
        const maxTicksLimit = typeof cfg.maxTicksLimit === 'number' ? cfg.maxTicksLimit : 5;
        const xMaxTicksLimit = typeof cfg.xMaxTicksLimit === 'number' ? cfg.xMaxTicksLimit : 10;

        return {
            x: {
                grid: { display: false },
                border: { display: false },
                ticks: {
                    color: PALETTE.textMuted,
                    maxRotation: 0,
                    minRotation: 0,
                    autoSkip: true,
                    maxTicksLimit: xMaxTicksLimit,
                    autoSkipPadding: 10,
                    font: { family: FONTS.mono, size: 11 },
                },
            },
            y: {
                position: 'left',
                beginAtZero: true,
                grid: {
                    color: PALETTE.borderGrid,
                    drawTicks: false,
                },
                border: { display: false },
                ticks: {
                    color: PALETTE.textMuted,
                    maxTicksLimit: maxTicksLimit,
                    padding: 8,
                    font: { family: FONTS.mono, size: 11 },
                    callback: function (val) {
                        return yFormatter(val);
                    },
                },
            },
        };
    }

    const barDatasetDefaults = {
        borderRadius: { topLeft: 3, topRight: 3 },
        borderSkipped: 'bottom',
        borderWidth: 0,
        barPercentage: 0.65,
        categoryPercentage: 0.85,
    };

    const lineDatasetDefaults = {
        borderWidth: 2,
        tension: 0.25,
        pointRadius: 0,
        pointHoverRadius: 5,
        pointHoverBorderColor: PALETTE.textPrimary,
        pointHoverBorderWidth: 1.5,
    };

    const donutDefaults = {
        cutout: '72%',
        borderColor: PALETTE.bgSurface,
        borderWidth: 2,
        hoverOffset: 3,
    };

    global.ChartTheme = {
        palette: PALETTE,
        fonts: FONTS,
        formatCompactCurrency: formatCompactCurrency,
        formatExactCurrency: formatExactCurrency,
        formatCompactNumber: formatCompactNumber,
        formatPercent: formatPercent,
        formatCategoryLabel: formatCategoryLabel,
        toRgba: toRgba,
        verticalCrosshairPlugin: verticalCrosshairPlugin,
        dashedProjectionBarPlugin: dashedProjectionBarPlugin,
        buildTooltipOptions: buildTooltipOptions,
        buildCartesianScales: buildCartesianScales,
        barDatasetDefaults: barDatasetDefaults,
        lineDatasetDefaults: lineDatasetDefaults,
        donutDefaults: donutDefaults,
    };
})(window);
