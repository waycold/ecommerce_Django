/*
 * static/js/bi_assistant_renderer.js
 *
 * Markdown rendering (marked + DOMPurify), category slug hygiene,
 * smart table-to-chart eligibility analysis, and ChartTheme-aligned
 * Chart.js configuration builder for the BI Assistant view.
 *
 * Exposed as window.BiAssistantRenderer in browsers and module.exports in Node.js.
 */

(function (global, factory) {
    'use strict';
    const api = factory(global);
    if (typeof module === 'object' && module.exports) {
        module.exports = api;
    }
    if (global) {
        global.BiAssistantRenderer = api;
    }
})(typeof window !== 'undefined' ? window : globalThis, function (global) {
    'use strict';

    const DEFAULT_THEME = {
        palette: {
            bgCanvas: '#09090C',
            bgSurface: '#17171D',
            bgElevated: '#21212A',
            bgActive: '#2B2B36',
            borderStructural: 'rgba(255, 255, 255, 0.08)',
            borderGrid: 'rgba(255, 255, 255, 0.05)',
            textPrimary: '#F4F4F6',
            textSecondary: '#B4B4C0',
            textMuted: '#888896',
            accentPrimary: '#26A69A',
            accentPrimaryHover: '#34B37E',
            categorical: ['#26A69A', '#E09F3E', '#34B37E', '#D96B78', '#7C8CE0', '#A584C8'],
            catOther: '#6E7385',
        },
        fonts: {
            sans: "'DM Sans', 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif",
            mono: "'DM Mono', 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace",
        },
        formatCompactCurrency: function (value) {
            const num = Number(value) || 0;
            const abs = Math.abs(num);
            const sign = num < 0 ? '-' : '';
            if (abs >= 1000000) return sign + '$' + (abs / 1000000).toFixed(1).replace(/\.0$/, '') + 'M';
            if (abs >= 1000) {
                const decimals = abs >= 100000 || abs % 1000 === 0 ? 0 : 1;
                return sign + '$' + (abs / 1000).toFixed(decimals).replace(/\.0$/, '') + 'k';
            }
            return sign + '$' + Math.round(abs).toString();
        },
        formatExactCurrency: function (value) {
            const num = Number(value) || 0;
            const abs = Math.abs(num);
            const sign = num < 0 ? '-' : '';
            return sign + '$' + abs.toLocaleString('en-US', {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
            });
        },
        formatCompactNumber: function (value) {
            const num = Number(value) || 0;
            const abs = Math.abs(num);
            const sign = num < 0 ? '-' : '';
            if (abs >= 1000000) return sign + (abs / 1000000).toFixed(1).replace(/\.0$/, '') + 'M';
            if (abs >= 1000) return sign + (abs / 1000).toFixed(abs >= 10000 ? 0 : 1).replace(/\.0$/, '') + 'k';
            return sign + Math.round(abs).toLocaleString('en-US');
        },
        formatPercent: function (value, decimals) {
            const d = typeof decimals === 'number' ? decimals : 1;
            const num = Number(value) || 0;
            return num.toFixed(d) + '%';
        },
        formatCategoryLabel: function (rawName) {
            if (!rawName || !String(rawName).trim()) return 'Uncategorized';
            return String(rawName)
                .replace(/_/g, ' ')
                .replace(/\s+/g, ' ')
                .trim()
                .replace(/\s+and\s+/gi, ' & ');
        },
        toRgba: function (color, alpha) {
            const hex = String(color || '#26A69A').replace('#', '');
            if (hex.length !== 6) return 'rgba(38, 166, 154, ' + alpha + ')';
            const r = parseInt(hex.slice(0, 2), 16);
            const g = parseInt(hex.slice(2, 4), 16);
            const b = parseInt(hex.slice(4, 6), 16);
            return 'rgba(' + r + ', ' + g + ', ' + b + ', ' + alpha + ')';
        },
        barDatasetDefaults: {
            borderRadius: { topLeft: 3, topRight: 3 },
            borderSkipped: 'bottom',
            borderWidth: 0,
            barPercentage: 0.65,
            categoryPercentage: 0.85,
        },
        lineDatasetDefaults: {
            borderWidth: 2,
            tension: 0.25,
            pointRadius: 0,
            pointHoverRadius: 5,
            pointHoverBorderColor: '#F4F4F6',
            pointHoverBorderWidth: 1.5,
        },
        donutDefaults: {
            cutout: '72%',
            borderColor: '#17171D',
            borderWidth: 2,
            hoverOffset: 3,
        },
    };

    const SANITIZE_CONFIG = {
        ALLOWED_TAGS: [
            'p', 'br', 'strong', 'b', 'em', 'i', 'del', 's',
            'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'hr',
            'ul', 'ol', 'li', 'blockquote', 'pre', 'code', 'a',
            'table', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td',
            'div', 'span',
        ],
        ALLOWED_ATTR: ['href', 'title', 'class', 'align', 'data-lang', 'data-direct-chart'],
        ADD_URI_SAFE_ATTR: ['data-lang', 'data-direct-chart', 'align'],
        ALLOW_DATA_ATTR: false,
        ALLOWED_URI_REGEXP: /^(?:https?:\/\/|mailto:|#)/i,
    };

    const TITLE_SNAKE_CASE_RE = /^[A-Z][a-z]+(?:_[A-Za-z]+)+$/;
    const IDENTIFIER_HEADER_RE = /^(?:#|no\.?|nro\.?|rank|ranking|pos(?:ition|ici[oó]n)?|id|sku|c[oó]digo|code|order[\s_-]*id|index)$/i;
    const PERCENT_HEADER_RE = /(%|margin|margen|rate|tasa|share|participaci[oó]n|conversion|conversi[oó]n|growth|crecimiento|pct|roi)/i;
    const CURRENCY_HEADER_RE = /(\$|€|usd|revenue|ingresos?|sales|ventas?|cost|costos?|profit|ganancia|price|precio|aov|ticket|billed|facturado|amount|monto)/i;
    const TEMPORAL_LABEL_RE = new RegExp(
        [
            '^\\d{4}-\\d{2}(?:-\\d{2})?$',
            '^(?:19|20)\\d{2}$',
            "^(?:Q|T)[1-4](?:[\\s'-]*\\d{2,4})?$",
            '^\\d{4}[\\s-]*(?:Q|T)[1-4]$',
            '^(?:W|Week|Sem(?:ana)?)\\s*\\d{1,2}(?:[\\s\'-]*\\d{2,4})?$',
            '^(?:Mes|Month)\\s*\\d{1,2}$',
            "^(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t|tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|Ene(?:ro)?|Febrero|Marzo|Abr(?:il)?|Mayo|Junio|Julio|Ago(?:sto)?|Septiembre|Octubre|Noviembre|Dic(?:iembre)?)(?:[\\s'-]*\\d{2,4})?$",
        ].join('|'),
        'i'
    );

    const CHART_TYPE_META = {
        bar: { label: 'Bar', icon: 'fa-solid fa-chart-column' },
        line: { label: 'Line', icon: 'fa-solid fa-chart-line' },
        doughnut: { label: 'Doughnut', icon: 'fa-solid fa-circle-notch' },
    };

    const tableAnalyses = {};
    let elementCounter = 0;

    function getTheme(customTheme) {
        return customTheme || global.ChartTheme || DEFAULT_THEME;
    }

    function escapeHtml(str) {
        if (str === null || str === undefined) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    function formatCategorySlug(text, customTheme) {
        if (text === null || text === undefined) return '';
        const trimmed = String(text).trim();
        if (!trimmed || !TITLE_SNAKE_CASE_RE.test(trimmed)) {
            return String(text);
        }
        const theme = getTheme(customTheme);
        if (typeof theme.formatCategoryLabel === 'function') {
            return theme.formatCategoryLabel(trimmed);
        }
        return DEFAULT_THEME.formatCategoryLabel(trimmed);
    }

    function truncateLabel(text, maxLen) {
        const limit = typeof maxLen === 'number' ? maxLen : 28;
        const str = String(text || '').trim();
        if (str.length <= limit) return str;
        return str.slice(0, limit - 1).trimEnd() + '…';
    }

    function resolveMarkedInstance(markedLib) {
        if (!markedLib) return null;

        const createCodeRenderer = function (rawCodeOrToken, maybeLang) {
            let codeText = '';
            let rawLang = '';
            if (rawCodeOrToken && typeof rawCodeOrToken === 'object') {
                codeText = rawCodeOrToken.text || '';
                rawLang = rawCodeOrToken.lang || '';
            } else {
                codeText = rawCodeOrToken || '';
                rawLang = maybeLang || '';
            }
            const lang = String(rawLang).trim().split(/\s+/)[0].toLowerCase();
            if (lang === 'chart' || lang === 'json-chart') {
                const encoded = encodeURIComponent(String(codeText).trim());
                return '<div class="direct-chart-placeholder" data-direct-chart="' + encoded + '"></div>\n';
            }
            const safeLang = escapeHtml(lang || 'code');
            return '<pre data-lang="' + safeLang + '"><code>' + escapeHtml(codeText) + '</code></pre>\n';
        };

        if (typeof markedLib.Marked === 'function') {
            return new markedLib.Marked({
                gfm: true,
                breaks: true,
                renderer: {
                    code: createCodeRenderer,
                },
            });
        }

        if (typeof markedLib.parse === 'function') {
            return markedLib;
        }
        if (markedLib.marked && typeof markedLib.marked.parse === 'function') {
            return markedLib.marked;
        }
        return null;
    }

    function renderMarkdownToSafeHtml(rawText, options) {
        if (!rawText) return '';
        const opts = options || {};
        const markedLib = opts.marked || global.marked;
        const purifier = opts.domPurify || global.DOMPurify;
        const parser = resolveMarkedInstance(markedLib);

        if (!parser) {
            return '<p>' + escapeHtml(rawText).replace(/\n/g, '<br>') + '</p>';
        }

        const rawHtml = parser.parse(String(rawText));

        if (purifier && typeof purifier.sanitize === 'function') {
            return purifier.sanitize(rawHtml, SANITIZE_CONFIG);
        }

        if (opts.allowUnsanitizedForUnitTest === true) {
            return rawHtml;
        }

        // Fail-safe: never inject unsanitized HTML into the DOM.
        return '<p>' + escapeHtml(rawText).replace(/\n/g, '<br>') + '</p>';
    }

    function parseNumericValue(rawText) {
        if (rawText === null || rawText === undefined) return null;
        const trimmed = String(rawText).trim();
        if (!trimmed || trimmed === '-' || trimmed === '--' || trimmed.toLowerCase() === 'n/a') {
            return null;
        }
        const hasCurrency = /[$€]/.test(trimmed);
        const hasPercent = /%/.test(trimmed);
        const cleaned = trimmed
            .replace(/[$€%,\s]/g, '');

        if (!/^[+-]?(?:\d+\.?\d*|\.\d+)$/.test(cleaned)) {
            return null;
        }
        const value = Number(cleaned);
        if (!Number.isFinite(value)) return null;
        return { value: value, hasCurrency: hasCurrency, hasPercent: hasPercent };
    }

    function isIdentifierColumn(header) {
        const clean = String(header || '').trim();
        if (!clean) return false;
        return IDENTIFIER_HEADER_RE.test(clean);
    }

    function detectColumnUnit(header, parsedCells) {
        const valid = parsedCells.filter(Boolean);
        const pctCount = valid.filter(function (c) { return c.hasPercent; }).length;
        const currCount = valid.filter(function (c) { return c.hasCurrency; }).length;
        const headerStr = String(header || '').trim();

        if ((valid.length > 0 && pctCount / valid.length >= 0.5) || PERCENT_HEADER_RE.test(headerStr)) {
            return 'percent';
        }
        if ((valid.length > 0 && currCount / valid.length >= 0.5) || CURRENCY_HEADER_RE.test(headerStr)) {
            return 'currency';
        }
        return 'number';
    }

    function isTemporalSeries(labels) {
        if (!Array.isArray(labels) || labels.length < 2) return false;
        const nonEmpty = labels.map(function (l) { return String(l || '').trim(); }).filter(Boolean);
        if (nonEmpty.length < 2) return false;
        const matches = nonEmpty.filter(function (l) { return TEMPORAL_LABEL_RE.test(l); }).length;
        return matches / nonEmpty.length >= 0.7;
    }

    function analyzeTableData(headers, rows, customTheme) {
        const safeHeaders = Array.isArray(headers) ? headers : [];
        const safeRows = Array.isArray(rows) ? rows : [];

        if (safeHeaders.length < 2 || safeRows.length === 0) {
            return { eligible: false, reason: 'insufficient_data', numericColIndices: [], metrics: [] };
        }

        const colMeta = safeHeaders.map(function (header, colIdx) {
            const rawCells = safeRows.map(function (r) {
                return r && r[colIdx] !== undefined ? String(r[colIdx]).trim() : '';
            });
            const nonEmpty = rawCells.filter(Boolean);
            const parsed = rawCells.map(parseNumericValue);
            const numericCount = parsed.filter(Boolean).length;
            const isNumeric = nonEmpty.length > 0 && numericCount / nonEmpty.length >= 0.7;
            const isId = isIdentifierColumn(header);
            return {
                colIdx: colIdx,
                header: String(header || '').trim(),
                rawCells: rawCells,
                parsed: parsed,
                isNumeric: isNumeric,
                isId: isId,
            };
        });

        const numericColIndices = colMeta
            .filter(function (c) { return c.isNumeric && !c.isId; })
            .map(function (c) { return c.colIdx; });

        if (safeRows.length < 2 || safeRows.length > 15) {
            return {
                eligible: false,
                reason: 'row_count',
                numericColIndices: numericColIndices,
                metrics: [],
            };
        }

        let labelCol = colMeta.find(function (c) { return !c.isNumeric && !c.isId; });
        if (!labelCol) {
            labelCol = colMeta.find(function (c) { return !c.isId; });
        }
        if (!labelCol) {
            return {
                eligible: false,
                reason: 'no_label_column',
                numericColIndices: numericColIndices,
                metrics: [],
            };
        }

        const rawLabels = labelCol.rawCells;
        const validLabelCount = rawLabels.filter(Boolean).length;
        if (validLabelCount < 2) {
            return {
                eligible: false,
                reason: 'insufficient_labels',
                numericColIndices: numericColIndices,
                metrics: [],
            };
        }

        const metrics = [];
        colMeta.forEach(function (c) {
            if (!c.isNumeric || c.isId || c.colIdx === labelCol.colIdx) return;
            const validParsed = c.parsed.filter(Boolean);
            if (validParsed.length < 2) return;
            const values = c.parsed.map(function (p) { return p ? p.value : 0; });
            if (!values.some(function (v) { return v !== 0; })) return;
            metrics.push({
                colIdx: c.colIdx,
                label: c.header || ('Metric ' + (metrics.length + 1)),
                unit: detectColumnUnit(c.header, c.parsed),
                values: values,
            });
        });

        if (metrics.length === 0) {
            return {
                eligible: false,
                reason: 'no_valid_metrics',
                numericColIndices: numericColIndices,
                metrics: [],
            };
        }

        const labels = rawLabels.map(function (raw) {
            const trimmed = raw || 'Item';
            return formatCategorySlug(trimmed, customTheme);
        });

        const maxLen = labels.reduce(function (m, l) { return Math.max(m, l.length); }, 0);
        const avgLen = labels.reduce(function (s, l) { return s + l.length; }, 0) / labels.length;
        const isHorizontal = labels.length > 6 || maxLen > 18 || avgLen > 12;

        let defaultMetricIndex = metrics.findIndex(function (m) { return m.unit === 'currency'; });
        if (defaultMetricIndex === -1) {
            defaultMetricIndex = metrics.findIndex(function (m) { return m.unit === 'percent'; });
        }
        if (defaultMetricIndex === -1) {
            defaultMetricIndex = 0;
        }

        return {
            eligible: true,
            labelColIdx: labelCol.colIdx,
            labels: labels,
            rawLabels: rawLabels,
            metrics: metrics,
            numericColIndices: numericColIndices,
            defaultMetricIndex: defaultMetricIndex,
            isHorizontal: isHorizontal,
            isTemporal: isTemporalSeries(labels),
        };
    }

    function getAllowedChartTypes(analysis, metricIdx) {
        if (!analysis || !analysis.eligible || !analysis.metrics || analysis.metrics.length === 0) {
            return [];
        }
        const safeIdx = Math.max(0, Math.min(Number(metricIdx) || 0, analysis.metrics.length - 1));
        const metric = analysis.metrics[safeIdx];
        const allowed = ['bar'];

        if (analysis.isTemporal || isTemporalSeries(analysis.labels)) {
            allowed.push('line');
        }

        const count = analysis.labels.length;
        const allNonNegative = metric.values.every(function (v) { return Number.isFinite(v) && v >= 0; });
        const total = metric.values.reduce(function (sum, v) { return sum + (Number.isFinite(v) ? v : 0); }, 0);
        if (count >= 2 && count <= 6 && metric.unit !== 'percent' && allNonNegative && total > 0) {
            allowed.push('doughnut');
        }

        return allowed;
    }

    function getUnitFormatters(unit, theme) {
        if (unit === 'currency') {
            return {
                axis: function (v) { return theme.formatCompactCurrency(v); },
                tooltip: function (v) { return theme.formatExactCurrency(v); },
            };
        }
        if (unit === 'percent') {
            return {
                axis: function (v) { return theme.formatPercent(v, 0); },
                tooltip: function (v) { return theme.formatPercent(v, 2); },
            };
        }
        return {
            axis: function (v) { return theme.formatCompactNumber(v); },
            tooltip: function (v) {
                const n = Number(v) || 0;
                return n.toLocaleString('en-US', { maximumFractionDigits: 2 });
            },
        };
    }

    function buildChartConfig(analysis, metricIdx, chartType, customTheme) {
        if (!analysis || !analysis.eligible) return null;
        const theme = getTheme(customTheme);
        const palette = theme.palette || DEFAULT_THEME.palette;
        const fonts = theme.fonts || DEFAULT_THEME.fonts;

        const safeIdx = Math.max(0, Math.min(Number(metricIdx) || 0, analysis.metrics.length - 1));
        const metric = analysis.metrics[safeIdx];
        const allowedTypes = getAllowedChartTypes(analysis, safeIdx);
        const activeType = allowedTypes.indexOf(chartType) !== -1 ? chartType : allowedTypes[0];
        const fmt = getUnitFormatters(metric.unit, theme);

        const baseTooltip = {
            backgroundColor: palette.bgElevated,
            titleColor: palette.textPrimary,
            bodyColor: '#E2E2E8',
            borderColor: palette.borderStructural,
            borderWidth: 1,
            padding: 10,
            cornerRadius: 8,
            displayColors: activeType === 'doughnut',
            boxWidth: 8,
            boxHeight: 8,
            boxPadding: 5,
            titleFont: { family: fonts.sans, size: 12, weight: '600' },
            bodyFont: { family: fonts.mono, size: 12, weight: '400' },
        };

        if (activeType === 'doughnut') {
            const catColors = (palette.categorical || DEFAULT_THEME.palette.categorical).concat([
                palette.catOther || DEFAULT_THEME.palette.catOther,
            ]);
            const total = metric.values.reduce(function (s, v) { return s + (Number(v) || 0); }, 0);

            return {
                type: 'doughnut',
                data: {
                    labels: analysis.labels.map(function (l) { return truncateLabel(l, 26); }),
                    datasets: [
                        {
                            label: metric.label,
                            data: metric.values,
                            backgroundColor: analysis.labels.map(function (_, i) {
                                return catColors[i % catColors.length];
                            }),
                            borderColor: palette.bgSurface,
                            borderWidth: 2,
                            hoverOffset: 3,
                        },
                    ],
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    cutout: (theme.donutDefaults && theme.donutDefaults.cutout) || '72%',
                    plugins: {
                        legend: {
                            display: true,
                            position: 'right',
                            labels: {
                                color: palette.textSecondary,
                                boxWidth: 10,
                                boxHeight: 10,
                                padding: 12,
                                font: { size: 11.5, family: fonts.sans },
                            },
                        },
                        tooltip: Object.assign({}, baseTooltip, {
                            callbacks: {
                                title: function (items) {
                                    if (!items || !items.length) return '';
                                    return analysis.labels[items[0].dataIndex] || '';
                                },
                                label: function (ctx) {
                                    const val = Number(ctx.raw) || 0;
                                    const share = total > 0 ? ((val / total) * 100).toFixed(1) : '0.0';
                                    return metric.label + ': ' + fmt.tooltip(val) + ' (' + share + '%)';
                                },
                            },
                        }),
                    },
                },
                recommendedHeight: 240,
            };
        }

        if (activeType === 'line') {
            const fillRgba = typeof theme.toRgba === 'function'
                ? theme.toRgba(palette.accentPrimary, 0.12)
                : 'rgba(38, 166, 154, 0.12)';
            const scales = typeof theme.buildCartesianScales === 'function'
                ? theme.buildCartesianScales({ yFormatter: fmt.axis, maxTicksLimit: 5, xMaxTicksLimit: 8 })
                : {
                    x: {
                        grid: { display: false },
                        border: { display: false },
                        ticks: { color: palette.textMuted, maxRotation: 0, font: { family: fonts.mono, size: 11 } },
                    },
                    y: {
                        beginAtZero: true,
                        grid: { color: palette.borderGrid, drawTicks: false },
                        border: { display: false },
                        ticks: { color: palette.textMuted, maxTicksLimit: 5, font: { family: fonts.mono, size: 11 }, callback: fmt.axis },
                    },
                };

            return {
                type: 'line',
                data: {
                    labels: analysis.labels,
                    datasets: [
                        Object.assign({}, theme.lineDatasetDefaults || DEFAULT_THEME.lineDatasetDefaults, {
                            label: metric.label,
                            data: metric.values,
                            borderColor: palette.accentPrimary,
                            backgroundColor: fillRgba,
                            fill: true,
                            pointHoverBackgroundColor: palette.accentPrimary,
                        }),
                    ],
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    interaction: { mode: 'index', intersect: false },
                    plugins: {
                        legend: { display: false },
                        tooltip: Object.assign({}, baseTooltip, {
                            callbacks: {
                                title: function (items) {
                                    if (!items || !items.length) return '';
                                    return analysis.labels[items[0].dataIndex] || '';
                                },
                                label: function (ctx) {
                                    return metric.label + ': ' + fmt.tooltip(ctx.raw);
                                },
                            },
                        }),
                    },
                    scales: scales,
                },
                recommendedHeight: 250,
            };
        }

        // Bar chart (horizontal automatically for long labels or > 6 rows)
        if (analysis.isHorizontal) {
            return {
                type: 'bar',
                data: {
                    labels: analysis.labels,
                    datasets: [
                        {
                            label: metric.label,
                            data: metric.values,
                            backgroundColor: palette.accentPrimary,
                            hoverBackgroundColor: palette.accentPrimaryHover || '#34B37E',
                            borderRadius: { topRight: 3, bottomRight: 3 },
                            borderSkipped: 'left',
                            borderWidth: 0,
                            barPercentage: 0.68,
                            categoryPercentage: 0.82,
                        },
                    ],
                },
                options: {
                    indexAxis: 'y',
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: { display: false },
                        tooltip: Object.assign({}, baseTooltip, {
                            callbacks: {
                                title: function (items) {
                                    if (!items || !items.length) return '';
                                    return analysis.labels[items[0].dataIndex] || '';
                                },
                                label: function (ctx) {
                                    return metric.label + ': ' + fmt.tooltip(ctx.raw);
                                },
                            },
                        }),
                    },
                    scales: {
                        x: {
                            beginAtZero: true,
                            grid: { color: palette.borderGrid, drawTicks: false },
                            border: { display: false },
                            ticks: {
                                color: palette.textMuted,
                                maxTicksLimit: 5,
                                padding: 6,
                                font: { family: fonts.mono, size: 11 },
                                callback: fmt.axis,
                            },
                        },
                        y: {
                            grid: { display: false },
                            border: { display: false },
                            ticks: {
                                color: palette.textSecondary,
                                autoSkip: false,
                                padding: 8,
                                font: { family: fonts.sans, size: 11.5 },
                                callback: function (_, index) {
                                    return truncateLabel(analysis.labels[index], 28);
                                },
                            },
                        },
                    },
                },
                recommendedHeight: Math.max(220, analysis.labels.length * 34 + 56),
            };
        }

        const verticalScales = typeof theme.buildCartesianScales === 'function'
            ? theme.buildCartesianScales({ yFormatter: fmt.axis, maxTicksLimit: 5, xMaxTicksLimit: 6 })
            : {
                x: {
                    grid: { display: false },
                    border: { display: false },
                    ticks: { color: palette.textMuted, maxRotation: 0, font: { family: fonts.sans, size: 11 } },
                },
                y: {
                    beginAtZero: true,
                    grid: { color: palette.borderGrid, drawTicks: false },
                    border: { display: false },
                    ticks: { color: palette.textMuted, maxTicksLimit: 5, font: { family: fonts.mono, size: 11 }, callback: fmt.axis },
                },
            };

        return {
            type: 'bar',
            data: {
                labels: analysis.labels.map(function (l) { return truncateLabel(l, 18); }),
                datasets: [
                    Object.assign({}, theme.barDatasetDefaults || DEFAULT_THEME.barDatasetDefaults, {
                        label: metric.label,
                        data: metric.values,
                        backgroundColor: palette.accentPrimary,
                        hoverBackgroundColor: palette.accentPrimaryHover || '#34B37E',
                    }),
                ],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: false },
                    tooltip: Object.assign({}, baseTooltip, {
                        callbacks: {
                            title: function (items) {
                                if (!items || !items.length) return '';
                                return analysis.labels[items[0].dataIndex] || '';
                            },
                            label: function (ctx) {
                                return metric.label + ': ' + fmt.tooltip(ctx.raw);
                            },
                        },
                    }),
                },
                scales: verticalScales,
            },
            recommendedHeight: 250,
        };
    }

    function mergeDirectChartConfig(rawConfig, customTheme) {
        if (!rawConfig || typeof rawConfig !== 'object') return rawConfig;
        const theme = getTheme(customTheme);
        const palette = theme.palette || DEFAULT_THEME.palette;
        const fonts = theme.fonts || DEFAULT_THEME.fonts;
        const config = Object.assign({}, rawConfig);
        const isCircular = config.type === 'pie' || config.type === 'doughnut';
        const catColors = (palette.categorical || DEFAULT_THEME.palette.categorical).concat([
            palette.catOther || DEFAULT_THEME.palette.catOther,
        ]);

        if (config.data && Array.isArray(config.data.datasets)) {
            config.data = Object.assign({}, config.data, {
                datasets: config.data.datasets.map(function (ds, idx) {
                    const next = Object.assign({}, ds);
                    if (!next.backgroundColor) {
                        next.backgroundColor = isCircular
                            ? catColors.slice(0, Array.isArray(next.data) ? next.data.length : catColors.length)
                            : catColors[idx % catColors.length];
                    }
                    if (!next.borderColor && config.type === 'line') {
                        next.borderColor = catColors[idx % catColors.length];
                    }
                    return next;
                }),
            });
        }

        const userOptions = config.options || {};
        const userPlugins = userOptions.plugins || {};
        config.options = Object.assign({}, userOptions, {
            responsive: true,
            maintainAspectRatio: false,
            plugins: Object.assign({}, userPlugins, {
                legend: Object.assign({
                    labels: {
                        color: palette.textSecondary,
                        font: { size: 11.5, family: fonts.sans },
                    },
                }, userPlugins.legend || {}),
                tooltip: Object.assign({
                    backgroundColor: palette.bgElevated,
                    titleColor: palette.textPrimary,
                    bodyColor: '#E2E2E8',
                    borderColor: palette.borderStructural,
                    borderWidth: 1,
                    padding: 10,
                    cornerRadius: 8,
                    titleFont: { family: fonts.sans, size: 12, weight: '600' },
                    bodyFont: { family: fonts.mono, size: 12, weight: '400' },
                }, userPlugins.tooltip || {}),
            }),
        });

        if (!isCircular && !userOptions.scales) {
            config.options.scales = {
                x: {
                    grid: { display: false },
                    border: { display: false },
                    ticks: { color: palette.textMuted, maxRotation: 0, font: { family: fonts.sans, size: 11 } },
                },
                y: {
                    grid: { color: palette.borderGrid, drawTicks: false },
                    border: { display: false },
                    ticks: { color: palette.textMuted, maxTicksLimit: 5, font: { family: fonts.mono, size: 11 } },
                },
            };
        }

        return config;
    }

    function getTableAnalysis(tableId) {
        return tableAnalyses[tableId] || null;
    }

    function clearTableAnalyses() {
        Object.keys(tableAnalyses).forEach(function (k) {
            delete tableAnalyses[k];
        });
    }

    function buildChartTypeButtonsHtml(tableId, allowedTypes, activeType) {
        return allowedTypes.map(function (t) {
            const meta = CHART_TYPE_META[t] || { label: t, icon: 'fa-solid fa-chart-column' };
            const isActive = t === activeType ? ' active' : '';
            return (
                '<button type="button" class="btn btn-sm' + isActive + '" data-chart-type="' + t + '" data-table-id="' + tableId + '">' +
                    '<i class="' + meta.icon + '" aria-hidden="true"></i> ' + meta.label +
                '</button>'
            );
        }).join('');
    }

    function enhanceMessageElement(containerEl, options) {
        if (!containerEl || !containerEl.querySelectorAll) return;
        const opts = options || {};
        const doc = containerEl.ownerDocument || global.document;
        if (!doc) return;
        const theme = getTheme(opts.chartTheme);

        // 1. Harden external links
        containerEl.querySelectorAll('a[href]').forEach(function (anchor) {
            const href = anchor.getAttribute('href') || '';
            if (/^https?:\/\//i.test(href)) {
                anchor.setAttribute('target', '_blank');
                anchor.setAttribute('rel', 'noopener noreferrer');
            }
        });

        // 2. Enhance fenced code blocks with minimal header + Copy button
        containerEl.querySelectorAll('pre').forEach(function (preEl) {
            if (preEl.getAttribute('data-enhanced') === 'true') return;
            const codeEl = preEl.querySelector('code');
            if (!codeEl) return;

            const rawLang = preEl.getAttribute('data-lang') ||
                ((codeEl.className || '').match(/language-([a-zA-Z0-9_-]+)/) || [])[1] ||
                'code';
            const rawCode = codeEl.textContent || '';

            const wrapper = doc.createElement('div');
            wrapper.className = 'code-block-wrapper';

            const header = doc.createElement('div');
            header.className = 'code-block-header';
            header.innerHTML =
                '<span>' + escapeHtml(rawLang) + '</span>' +
                '<button type="button" class="copy-code-btn" data-code="' + encodeURIComponent(rawCode) + '">' +
                    '<i class="fa-regular fa-copy" aria-hidden="true"></i> Copy' +
                '</button>';

            preEl.setAttribute('data-enhanced', 'true');
            preEl.parentNode.insertBefore(wrapper, preEl);
            wrapper.appendChild(header);
            wrapper.appendChild(preEl);
        });

        // 3. Convert direct JSON chart placeholders into chart cards
        containerEl.querySelectorAll('.direct-chart-placeholder[data-direct-chart]').forEach(function (ph) {
            if (ph.getAttribute('data-enhanced') === 'true') return;
            elementCounter++;
            const chartId = 'dchart_' + elementCounter;
            const rawEncoded = ph.getAttribute('data-direct-chart') || '';

            const box = doc.createElement('div');
            box.className = 'direct-chart-box';
            box.id = 'box_' + chartId;
            box.innerHTML =
                '<div class="direct-chart-box__title">' +
                    '<i class="fa-solid fa-chart-column" aria-hidden="true"></i> Chart' +
                '</div>' +
                '<div class="chart-canvas-wrapper">' +
                    '<canvas id="canvas_' + chartId + '" data-direct-chart="' + escapeHtml(rawEncoded) + '"></canvas>' +
                '</div>';

            ph.setAttribute('data-enhanced', 'true');
            ph.parentNode.replaceChild(box, ph);
        });

        // 4. Convert tables into ultra-clean borderless cards with hover-only overlay actions
        containerEl.querySelectorAll('table').forEach(function (tableEl) {
            if (tableEl.getAttribute('data-enhanced') === 'true') return;

            const thEls = Array.from(tableEl.querySelectorAll('thead th'));
            const trEls = Array.from(tableEl.querySelectorAll('tbody tr'));
            const headers = thEls.map(function (th) { return (th.textContent || '').trim(); });
            const rows = trEls.map(function (tr) {
                return Array.from(tr.querySelectorAll('td')).map(function (td) {
                    return (td.textContent || '').trim();
                });
            });

            elementCounter++;
            const tableId = 'tbl_' + elementCounter + '_' + Math.random().toString(36).slice(2, 7);
            const analysis = analyzeTableData(headers, rows, theme);
            tableAnalyses[tableId] = analysis;

            // Apply category slug formatting (skipping cells with inline <code>)
            trEls.forEach(function (tr) {
                Array.from(tr.querySelectorAll('td')).forEach(function (td, colIdx) {
                    if (!td.querySelector('code, a, strong, em')) {
                        const raw = (td.textContent || '').trim();
                        const cleaned = formatCategorySlug(raw, theme);
                        if (cleaned !== raw) {
                            td.textContent = cleaned;
                        }
                    }
                    if (analysis.numericColIndices && analysis.numericColIndices.indexOf(colIdx) !== -1) {
                        td.classList.add('text-end', 'bi-num-cell');
                    }
                });
            });

            thEls.forEach(function (th, colIdx) {
                if (analysis.numericColIndices && analysis.numericColIndices.indexOf(colIdx) !== -1) {
                    th.classList.add('text-end');
                }
            });

            tableEl.id = tableId;
            tableEl.classList.add('table-custom');
            tableEl.setAttribute('data-enhanced', 'true');

            const card = doc.createElement('div');
            card.className = 'table-container-card';
            card.id = 'card_' + tableId;

            const floatingActions = doc.createElement('div');
            floatingActions.className = 'table-floating-actions';
            floatingActions.setAttribute('aria-label', 'Table actions');
            floatingActions.innerHTML =
                (analysis.eligible
                    ? '<button type="button" class="btn-table-action btn-table-chart" data-table-id="' + tableId + '" title="View as chart">' +
                        '<i class="fa-solid fa-chart-column" aria-hidden="true"></i> Chart' +
                      '</button>'
                    : '') +
                '<button type="button" class="btn-table-action btn-table-copy" data-table-id="' + tableId + '" title="Copy table">' +
                    '<i class="fa-regular fa-copy" aria-hidden="true"></i> Copy' +
                '</button>' +
                '<button type="button" class="btn-table-action btn-table-csv" data-table-id="' + tableId + '" title="Export CSV">' +
                    '<i class="fa-solid fa-file-csv" aria-hidden="true"></i> CSV' +
                '</button>';

            const tableView = doc.createElement('div');
            tableView.className = 'table-view-content';
            tableView.id = 'table_view_' + tableId;

            const responsive = doc.createElement('div');
            responsive.className = 'table-responsive';

            tableEl.parentNode.insertBefore(card, tableEl);
            card.appendChild(floatingActions);
            responsive.appendChild(tableEl);
            tableView.appendChild(responsive);
            card.appendChild(tableView);

            if (analysis.eligible) {
                const defaultIdx = analysis.defaultMetricIndex;
                const allowedTypes = getAllowedChartTypes(analysis, defaultIdx);
                const chartView = doc.createElement('div');
                chartView.className = 'chart-view-content d-none';
                chartView.id = 'chart_view_' + tableId;

                let metricSelectHtml = '';
                if (analysis.metrics.length > 1) {
                    const optionsHtml = analysis.metrics.map(function (m, idx) {
                        const selected = idx === defaultIdx ? ' selected' : '';
                        return '<option value="' + idx + '"' + selected + '>' + escapeHtml(m.label) + '</option>';
                    }).join('');
                    metricSelectHtml =
                        '<select class="bi-chart-metric-select" data-table-id="' + tableId + '" aria-label="Select metric">' +
                            optionsHtml +
                        '</select>';
                }

                const selectorHidden = allowedTypes.length <= 1 ? ' d-none' : '';
                chartView.innerHTML =
                    '<div class="chart-controls-bar">' +
                        '<div class="chart-controls-left">' +
                            metricSelectHtml +
                            '<div class="chart-type-selector' + selectorHidden + '" data-table-id="' + tableId + '" role="group" aria-label="Chart type">' +
                                buildChartTypeButtonsHtml(tableId, allowedTypes, allowedTypes[0]) +
                            '</div>' +
                        '</div>' +
                        '<button type="button" class="btn-switch-to-table" data-table-id="' + tableId + '">' +
                            '<i class="fa-solid fa-table" aria-hidden="true"></i> Table' +
                        '</button>' +
                    '</div>' +
                    '<div class="chart-canvas-wrapper">' +
                        '<canvas id="canvas_' + tableId + '"></canvas>' +
                    '</div>';

                card.appendChild(chartView);
            }
        });
    }

    return {
        SANITIZE_CONFIG: SANITIZE_CONFIG,
        escapeHtml: escapeHtml,
        formatCategorySlug: formatCategorySlug,
        truncateLabel: truncateLabel,
        renderMarkdownToSafeHtml: renderMarkdownToSafeHtml,
        parseNumericValue: parseNumericValue,
        isIdentifierColumn: isIdentifierColumn,
        detectColumnUnit: detectColumnUnit,
        isTemporalSeries: isTemporalSeries,
        analyzeTableData: analyzeTableData,
        getAllowedChartTypes: getAllowedChartTypes,
        buildChartConfig: buildChartConfig,
        buildChartTypeButtonsHtml: buildChartTypeButtonsHtml,
        mergeDirectChartConfig: mergeDirectChartConfig,
        getTableAnalysis: getTableAnalysis,
        clearTableAnalyses: clearTableAnalyses,
        enhanceMessageElement: enhanceMessageElement,
    };
});
