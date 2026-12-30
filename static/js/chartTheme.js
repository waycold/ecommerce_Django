/*
 * static/js/chartTheme.js
 *
 * Centralized Chart.js theme, formatting helpers, hatch pattern builder,
 * crosshair plugin, and dataset defaults shared across all Analytics Portal views.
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
        borderGrid: 'rgba(255, 255, 255, 0.05)',
        textPrimary: '#F4F4F6',
        textSecondary: '#B4B4C0',
        textMuted: '#888896',
        sliderTrackFill: '#D4D4DC',
        accentBrand: '#F4F4F6',
        accentBrandHover: '#FFFFFF',
        accentBrandMuted: 'rgba(244, 244, 246, 0.14)',
        // Purposeful data colors
        revenue: '#26A69A',
        orders: '#E09F3E',
        profit: '#34B37E',
        negative: '#E05260',
        baseline: '#64748B',
        // Aliases for legacy callers
        accentPrimary: '#26A69A',
        accentPrimaryHover: '#34B37E',
        accentPrimaryMuted: 'rgba(38, 166, 154, 0.16)',
        accentBarMuted: 'rgba(38, 166, 154, 0.28)',
        semanticPositive: '#34B37E',
        semanticWarning: '#E09F3E',
        semanticNegative: '#E05260',
        // 8-color categorical palette (Top 8 + Other) aligned with tokens.css
        categorical: [
            '#26A69A', // Sober Teal
            '#E09F3E', // Warm Amber
            '#34B37E', // Emerald
            '#D96B78', // Muted Coral
            '#7C8CE0', // Muted Periwinkle
            '#A584C8', // Desaturated Plum
            '#58B4D1', // Soft Cyan
            '#C78C5E', // Warm Terracotta
        ],
        catOther: '#6E7385',
        movingAvg: 'rgba(244, 244, 246, 0.45)',
        revenueBackdrop: 'rgba(255, 255, 255, 0.07)',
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

    function formatCompactCurrencyFixed(value, decimals) {
        const d = typeof decimals === 'number' ? decimals : 1;
        const num = Number(value) || 0;
        const abs = Math.abs(num);
        const sign = num < 0 ? '-' : '';
        if (abs >= 1000000) {
            return sign + '$' + (abs / 1000000).toFixed(d) + 'M';
        }
        if (abs >= 1000) {
            return sign + '$' + (abs / 1000).toFixed(d) + 'k';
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
        if (!color) return 'rgba(38, 166, 154, ' + alpha + ')';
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

    const _hatchCache = Object.create(null);

    /**
     * Generates a crisp 45-degree diagonal hatch CanvasPattern for projected MTD bar segments.
     * No outer dashed border — blends seamlessly atop the solid MTD bar.
     */
    function createDiagonalHatchPattern(color, alpha, bgAlpha) {
        const stripeAlpha = typeof alpha === 'number' ? alpha : 0.35;
        const fillAlpha = typeof bgAlpha === 'number' ? bgAlpha : 0.08;
        const cacheKey = String(color) + '|' + stripeAlpha + '|' + fillAlpha;
        if (_hatchCache[cacheKey]) return _hatchCache[cacheKey];

        if (typeof document === 'undefined') {
            return toRgba(color, stripeAlpha);
        }

        const size = 10;
        const canvas = document.createElement('canvas');
        canvas.width = size;
        canvas.height = size;
        const ctx = canvas.getContext('2d');
        if (!ctx) return toRgba(color, stripeAlpha);

        ctx.fillStyle = toRgba(color, fillAlpha);
        ctx.fillRect(0, 0, size, size);

        ctx.strokeStyle = toRgba(color, stripeAlpha);
        ctx.lineWidth = 2;
        ctx.beginPath();
        // Draw overlapping 45° lines so the tile repeats seamlessly
        ctx.moveTo(-size, size);
        ctx.lineTo(size, -size);
        ctx.moveTo(0, size);
        ctx.lineTo(size, 0);
        ctx.moveTo(0, size * 2);
        ctx.lineTo(size * 2, 0);
        ctx.stroke();

        const pattern = ctx.createPattern(canvas, 'repeat');
        if (pattern) {
            _hatchCache[cacheKey] = pattern;
            return pattern;
        }
        return toRgba(color, stripeAlpha);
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
     * Legacy no-op export retained for backward compatibility with callers that
     * reference `ChartTheme.dashedProjectionBarPlugin`. Projection segments now
     * use `createDiagonalHatchPattern()` with no outer dashed border.
     */
    const dashedProjectionBarPlugin = {
        id: 'dashedProjectionBar',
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
            bodyColor: '#E2E2EA',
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
        formatCompactCurrencyFixed: formatCompactCurrencyFixed,
        formatExactCurrency: formatExactCurrency,
        formatCompactNumber: formatCompactNumber,
        formatPercent: formatPercent,
        formatCategoryLabel: formatCategoryLabel,
        toRgba: toRgba,
        createDiagonalHatchPattern: createDiagonalHatchPattern,
        verticalCrosshairPlugin: verticalCrosshairPlugin,
        dashedProjectionBarPlugin: dashedProjectionBarPlugin,
        buildTooltipOptions: buildTooltipOptions,
        buildCartesianScales: buildCartesianScales,
        barDatasetDefaults: barDatasetDefaults,
        lineDatasetDefaults: lineDatasetDefaults,
        donutDefaults: donutDefaults,
    };
})(window);
