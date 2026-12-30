/*
 * static/js/analytics_dashboard.js
 *
 * Vanilla JS controller for the Management Dashboard (Iteration 2.3).
 * Built strictly on window.ChartTheme for uniform visual standards.
 *
 * Responsibilities:
 *  1. Unified Date Range Picker dropdown
 *  2. Client-side Map cache + instant AJAX cross-filtering + popstate history
 *  3. Differentiated Trend chart:
 *     - Revenue: Sober Teal bars + 45° diagonal hatch MTD projection + 3M moving average
 *     - Orders: Warm Amber line + area gradient + dashed MTD projection + 3M moving average
 *     - Gross Profit: Emerald bars centered over ghosted Revenue backdrop + diagonal hatch projection + 3M moving average
 *  4. Interactive Revenue by Category Donut (center readout only, all slices including Other clickable)
 *  5. Business Signals Strip interactive actions
 *  6. Tabbed Products Table (Top Revenue | Low Margin | Slow Movers) with search, category sync & Show more
 *  7. Non-modal Slide-Over Drawer (<dialog>) with focus restoration, Revenue/Units switcher,
 *     diagonal hatch MTD run-rate projection, Top Buyer Locations, and Purchase Profile
 *  8. Shared viewport-clamped .info-tip methodology popover
 */

(function () {
    'use strict';

    const DEFAULT_VISIBLE_ROWS = 8;

    function parseJsonScript(id, fallback) {
        const el = document.getElementById(id);
        if (!el) return fallback;
        const raw = (el.textContent || '').trim();
        if (!raw) return fallback;
        try {
            return JSON.parse(raw);
        } catch (_err) {
            return fallback;
        }
    }

    function maybeParseJson(value, fallback) {
        if (value === null || value === undefined) return fallback;
        if (typeof value === 'object') return value;
        if (typeof value === 'string') {
            const trimmed = value.trim();
            if (!trimmed) return fallback;
            try {
                return JSON.parse(trimmed);
            } catch (_err) {
                return fallback;
            }
        }
        return fallback;
    }

    function escapeAttr(str) {
        return String(str || '').trim();
    }

    function formatSignedNumber(num, decimals) {
        const val = Number(num) || 0;
        const fixed = val.toFixed(decimals);
        return val > 0 ? '+' + fixed : fixed;
    }

    function getDisplayCategoryLabel(catValue) {
        const raw = String(catValue || '').trim();
        if (!raw) return '';
        return raw.toLowerCase() === '__other__' ? 'Other' : raw;
    }

    function isSameCategory(a, b) {
        return getDisplayCategoryLabel(a).toLowerCase() === getDisplayCategoryLabel(b).toLowerCase();
    }

    function toQueryCategory(catValue) {
        const raw = String(catValue || '').trim();
        if (!raw) return '';
        const lower = raw.toLowerCase();
        return (lower === 'other' || lower === '__other__') ? '__other__' : raw;
    }

    function makeCacheKey(params) {
        const range = params.range || 'latest';
        const month = params.month || '';
        const start = params.start || '';
        const end = params.end || '';
        const category = params.category || '';
        return [range, month, start, end, category].join('|');
    }

    function isModifiedClick(event) {
        return Boolean(
            event.defaultPrevented ||
            event.button !== 0 ||
            event.metaKey ||
            event.ctrlKey ||
            event.shiftKey ||
            event.altKey
        );
    }

    function initDashboard() {
        const CT = window.ChartTheme;
        if (!CT) return;

        const P = CT.palette;
        const root = document.getElementById('dashboardRoot');
        const baseUrl = root ? (root.getAttribute('data-base-url') || window.location.pathname) : window.location.pathname;

        // Mutable filter state synced with #dashboardRoot and URL history
        let activeRange = root ? (root.getAttribute('data-active-range') || 'latest') : 'latest';
        let activeMonth = root ? (root.getAttribute('data-active-month') || '') : '';
        let filterStart = root ? (root.getAttribute('data-filter-start') || '') : '';
        let filterEnd = root ? (root.getAttribute('data-filter-end') || '') : '';
        let activeCategory = root ? (root.getAttribute('data-active-category') || '') : '';

        // Client-side Map cache for instant 0ms cross-filtering and Back/Forward
        const dashboardCache = new Map();
        let activeNavAbort = null;
        let activeNavRequestId = 0;

        function resolveNavParams(overrides) {
            const opts = overrides || {};
            const rangeVal = opts.range !== undefined ? opts.range : activeRange;
            const monthVal = opts.month !== undefined ? opts.month : (rangeVal === 'month' ? activeMonth : '');
            const startVal = opts.start !== undefined ? opts.start : (rangeVal === 'custom' ? filterStart : '');
            const endVal = opts.end !== undefined ? opts.end : (rangeVal === 'custom' ? filterEnd : '');
            const catVal = opts.category !== undefined ? opts.category : activeCategory;
            return {
                range: rangeVal || 'latest',
                month: rangeVal === 'month' ? (monthVal || '') : '',
                start: rangeVal === 'custom' ? (startVal || '') : '',
                end: rangeVal === 'custom' ? (endVal || '') : '',
                category: (catVal || '').trim(),
            };
        }

        function buildNavUrl(params) {
            const p = params.range !== undefined ? params : resolveNavParams(params);
            const search = new URLSearchParams();
            if (p.range) search.set('range', p.range);
            if (p.range === 'month' && p.month) {
                search.set('month', p.month);
            } else if (p.range === 'custom' && p.start && p.end) {
                search.set('start', p.start);
                search.set('end', p.end);
            }
            if (p.category) search.set('category', p.category);
            const qs = search.toString();
            return qs ? baseUrl + '?' + qs : baseUrl;
        }

        function parseParamsFromLocation() {
            const sp = new URLSearchParams(window.location.search);
            const range = sp.get('range') || 'latest';
            return {
                range: range,
                month: range === 'month' ? (sp.get('month') || '') : '',
                start: range === 'custom' ? (sp.get('start') || '') : '',
                end: range === 'custom' ? (sp.get('end') || '') : '',
                category: (sp.get('category') || '').trim(),
            };
        }

        // ------------------------------------------------------------------
        // DOM Element References
        // ------------------------------------------------------------------
        const dashSubtitleText = document.getElementById('dashSubtitleText');
        const mtdBadge = document.getElementById('mtdBadge');
        const dashHeaderChips = document.getElementById('dashHeaderChips');

        const dateContainer = document.getElementById('datePickerContainer');
        const dateTrigger = document.getElementById('datePickerTrigger');
        const datePickerLabel = document.getElementById('datePickerLabel');
        const dateMenu = document.getElementById('datePickerMenu');
        const dateRangeForm = document.getElementById('dateRangeForm');
        const dateRangeCategoryInput = document.getElementById('dateRangeCategoryInput');
        const dateRangeStart = document.getElementById('dateRangeStart');
        const dateRangeEnd = document.getElementById('dateRangeEnd');

        const kpiRevenueValue = document.getElementById('kpiRevenueValue');
        const kpiRevenueDelta = document.getElementById('kpiRevenueDelta');
        const kpiRevenueContext = document.getElementById('kpiRevenueContext');
        const kpiOrdersValue = document.getElementById('kpiOrdersValue');
        const kpiOrdersDelta = document.getElementById('kpiOrdersDelta');
        const kpiOrdersContext = document.getElementById('kpiOrdersContext');
        const kpiAovValue = document.getElementById('kpiAovValue');
        const kpiAovDelta = document.getElementById('kpiAovDelta');
        const kpiAovContext = document.getElementById('kpiAovContext');
        const kpiAbandonmentValue = document.getElementById('kpiAbandonmentValue');
        const kpiAbandonmentDelta = document.getElementById('kpiAbandonmentDelta');
        const kpiAbandonmentContext = document.getElementById('kpiAbandonmentContext');

        const trendCanvas = document.getElementById('trendChart');
        const trendEmpty = document.getElementById('trendEmptyState');
        const trendSubtitle = document.getElementById('trendSubtitle');
        const trendMetaSummary = document.getElementById('trendMetaSummary');
        const trendMetricBtns = Array.from(document.querySelectorAll('[data-trend-metric]'));

        const donutLayout = document.getElementById('categoryDonutLayout');
        const donutEmpty = document.getElementById('categoryEmptyState');
        const donutCanvas = document.getElementById('categoryDonutChart');
        const donutCenterLabel = document.getElementById('donutCenterLabel');
        const donutCenterValue = document.getElementById('donutCenterValue');
        const donutCenterSub = document.getElementById('donutCenterSub');
        const legendList = document.getElementById('categoryLegend');

        const sigCatalog = document.getElementById('signalActiveCatalog');
        const sigCatalogText = document.getElementById('signalActiveCatalogText');
        const sigConcentration = document.getElementById('signalConcentration');
        const sigConcentrationText = document.getElementById('signalConcentrationText');
        const sigMargin = document.getElementById('signalMarginAlert');
        const sigMarginText = document.getElementById('signalMarginAlertText');

        const tabButtons = Array.from(document.querySelectorAll('[data-product-tab]'));
        const productsSection = document.getElementById('productsSection');
        const tbody = document.getElementById('topProductsBody');
        const searchInput = document.getElementById('productSearchInput');
        const categorySelect = document.getElementById('categoryFilterSelect');
        const showingCount = document.getElementById('productsShowingCount');
        const showMoreBtn = document.getElementById('productsShowMoreBtn');

        // ------------------------------------------------------------------
        // 1. Unified Date Range Picker Dropdown
        // ------------------------------------------------------------------
        function closeDateMenu() {
            if (!dateMenu || !dateTrigger) return;
            dateMenu.hidden = true;
            dateTrigger.setAttribute('aria-expanded', 'false');
        }

        if (dateTrigger && dateMenu) {
            dateTrigger.addEventListener('click', function (e) {
                e.stopPropagation();
                const willOpen = dateMenu.hidden;
                dateMenu.hidden = !willOpen;
                dateTrigger.setAttribute('aria-expanded', String(willOpen));
            });

            document.addEventListener('click', function (e) {
                if (dateContainer && !dateContainer.contains(e.target)) {
                    closeDateMenu();
                }
            });

            document.addEventListener('keydown', function (e) {
                if (e.key === 'Escape' && !dateMenu.hidden) {
                    closeDateMenu();
                    dateTrigger.focus();
                }
            });

            // Intercept preset and month links for instant AJAX cross-filtering
            dateMenu.addEventListener('click', function (e) {
                const link = e.target.closest ? e.target.closest('a.date-picker__item') : null;
                if (!link || isModifiedClick(e)) return;
                const href = link.getAttribute('href') || '';
                const sp = new URLSearchParams(href.startsWith('?') ? href.slice(1) : href.split('?')[1] || '');
                const nextRange = link.getAttribute('data-range') || sp.get('range') || 'latest';
                const nextMonth = link.getAttribute('data-month') || sp.get('month') || '';
                e.preventDefault();
                closeDateMenu();
                navigateWithUrl({
                    range: nextRange,
                    month: nextRange === 'month' ? nextMonth : '',
                    start: '',
                    end: '',
                    category: activeCategory,
                });
            });
        }

        if (dateRangeForm) {
            dateRangeForm.addEventListener('submit', function (e) {
                const startVal = dateRangeStart ? dateRangeStart.value.trim() : '';
                const endVal = dateRangeEnd ? dateRangeEnd.value.trim() : '';
                if (!startVal || !endVal) return;
                e.preventDefault();
                closeDateMenu();
                navigateWithUrl({
                    range: 'custom',
                    month: '',
                    start: startVal,
                    end: endVal,
                    category: activeCategory,
                });
            });
        }

        // ------------------------------------------------------------------
        // 2. Differentiated Trend Chart (Revenue | Orders | Gross Profit)
        // ------------------------------------------------------------------
        let trendPayload = parseJsonScript('bi-trend-data', {});
        let trendChart = null;
        let currentTrendMetric = 'revenue';

        function formatPeriodLabel(label) {
            return String(label || '').replace(/\*+$/, '').trim();
        }

        function computeMovingAverage(values, windowSize, partialIndex, projectedEndVal) {
            if (!Array.isArray(values) || values.length === 0 || windowSize < 1) return null;
            const buffer = [];
            const output = [];
            let validCount = 0;

            for (let i = 0; i < values.length; i += 1) {
                let rawVal = values[i];
                if (partialIndex !== null && partialIndex !== undefined && i === partialIndex) {
                    if (projectedEndVal !== null && projectedEndVal !== undefined && projectedEndVal !== '' && Number.isFinite(Number(projectedEndVal))) {
                        rawVal = projectedEndVal;
                    }
                }
                const num = (rawVal === null || rawVal === undefined || rawVal === '') ? NaN : Number(rawVal);
                if (!Number.isFinite(num)) {
                    output.push(null);
                    continue;
                }
                validCount += 1;
                buffer.push(num);
                if (buffer.length > windowSize) {
                    buffer.shift();
                }
                const sum = buffer.reduce(function (acc, v) { return acc + v; }, 0);
                output.push(Number((sum / buffer.length).toFixed(2)));
            }
            return validCount >= 1 ? output : null;
        }

        function getTrendState() {
            const payload = trendPayload && typeof trendPayload === 'object' ? trendPayload : {};
            const labels = Array.isArray(payload.labels) ? payload.labels : [];
            const monthKeys = Array.isArray(payload.month_keys) ? payload.month_keys : [];
            const granularity = payload.granularity || 'month';
            const activeIndex = typeof payload.active_index === 'number' ? payload.active_index : null;
            const partialIndex = (typeof payload.partial_index === 'number' && payload.partial_index >= 0)
                ? payload.partial_index
                : null;
            const projRemaining = (payload.projected_remaining && typeof payload.projected_remaining === 'object')
                ? payload.projected_remaining
                : {};
            const projTotal = (payload.projected_total && typeof payload.projected_total === 'object')
                ? payload.projected_total
                : {};
            const daysElapsed = payload.partial_days_elapsed;
            const daysInMonth = payload.partial_days_in_month;

            return {
                labels: labels,
                monthKeys: monthKeys,
                granularity: granularity,
                activeIndex: activeIndex,
                partialIndex: partialIndex,
                projRemaining: projRemaining,
                projTotal: projTotal,
                daysElapsed: daysElapsed,
                daysInMonth: daysInMonth,
                revenueSeries: Array.isArray(payload.revenue) ? payload.revenue : [],
                metrics: {
                    revenue: {
                        label: 'Net Revenue',
                        series: Array.isArray(payload.revenue) ? payload.revenue : [],
                        color: P.revenue || P.accentPrimary,
                        hoverColor: '#31BDB0',
                        yFormatter: CT.formatCompactCurrency,
                        compactFormatter: CT.formatCompactCurrency,
                        valueFormatter: CT.formatExactCurrency,
                    },
                    orders: {
                        label: 'Completed Orders',
                        series: Array.isArray(payload.orders) ? payload.orders : [],
                        color: P.orders || '#E09F3E',
                        hoverColor: '#EBB054',
                        yFormatter: CT.formatCompactNumber,
                        compactFormatter: CT.formatCompactNumber,
                        valueFormatter: function (val) {
                            return Math.round(Number(val) || 0).toLocaleString('en-US') + ' orders';
                        },
                    },
                    gross_profit: {
                        label: 'Gross Profit',
                        series: Array.isArray(payload.gross_profit) ? payload.gross_profit : [],
                        color: P.profit || '#34B37E',
                        hoverColor: '#42C58E',
                        yFormatter: CT.formatCompactCurrency,
                        compactFormatter: CT.formatCompactCurrency,
                        valueFormatter: CT.formatExactCurrency,
                    },
                },
            };
        }

        function updateTrendSubtitle(state, metricKey) {
            if (!trendSubtitle) return;
            const isMonthly = state.granularity === 'month' && state.monthKeys.length > 0;
            if (metricKey === 'orders') {
                trendSubtitle.textContent = isMonthly
                    ? 'Completed order volume · click a point to focus month'
                    : 'Daily completed order volume for the active date range';
            } else if (metricKey === 'gross_profit') {
                trendSubtitle.textContent = isMonthly
                    ? 'Gross profit vs. revenue backdrop · click a bar to focus month'
                    : 'Gross profit vs. revenue backdrop for the active date range';
            } else {
                trendSubtitle.textContent = isMonthly
                    ? 'Monthly net revenue · click a bar to focus month'
                    : 'Daily net revenue for the active date range';
            }
        }

        function updateTrendMetaSummary(state, meta) {
            if (!trendMetaSummary) return;
            const values = meta.series;
            if (!state.labels.length || !values.length) {
                trendMetaSummary.hidden = true;
                trendMetaSummary.innerHTML = '';
                return;
            }

            const hasComplete = state.labels.some(function (_lbl, idx) {
                return idx !== state.partialIndex;
            });
            let sum = 0;
            let count = 0;
            let peakVal = -Infinity;
            let peakLabel = '';

            for (let i = 0; i < Math.min(state.labels.length, values.length); i += 1) {
                if (hasComplete && i === state.partialIndex) continue;
                const val = Number(values[i]) || 0;
                sum += val;
                count += 1;
                if (val > peakVal) {
                    peakVal = val;
                    peakLabel = formatPeriodLabel(state.labels[i]);
                }
            }

            if (count === 0) {
                trendMetaSummary.hidden = true;
                trendMetaSummary.innerHTML = '';
                return;
            }

            const avg = sum / count;
            const unitSuffix = state.granularity === 'month'
                ? '/mo'
                : (state.granularity === 'day' ? '/day' : '');

            trendMetaSummary.innerHTML = '';

            const avgLbl = document.createElement('span');
            avgLbl.textContent = 'Avg: ';
            const avgVal = document.createElement('span');
            avgVal.className = 'dash-trend-meta__val';
            avgVal.textContent = meta.compactFormatter(avg) + unitSuffix;

            const sep = document.createElement('span');
            sep.className = 'dash-trend-meta__sep';
            sep.setAttribute('aria-hidden', 'true');
            sep.textContent = '·';

            const peakLbl = document.createElement('span');
            peakLbl.textContent = 'Peak: ';
            const peakValEl = document.createElement('span');
            peakValEl.className = 'dash-trend-meta__val';
            peakValEl.textContent = peakLabel || '—';

            trendMetaSummary.appendChild(avgLbl);
            trendMetaSummary.appendChild(avgVal);
            trendMetaSummary.appendChild(sep);
            trendMetaSummary.appendChild(peakLbl);
            trendMetaSummary.appendChild(peakValEl);
            trendMetaSummary.hidden = false;
        }

        function getBarColors(values, baseColor, activeIndex, useNegativeColor) {
            const negColor = P.negative || '#E05260';
            return values.map(function (v, i) {
                const c = (useNegativeColor && Number(v) < 0) ? negColor : baseColor;
                if (activeIndex === null || i === activeIndex) {
                    return c;
                }
                return CT.toRgba(c, 0.28);
            });
        }

        function renderTrendChart(metricKey) {
            if (!trendCanvas || typeof Chart === 'undefined') return;
            const key = (metricKey === 'orders' || metricKey === 'gross_profit') ? metricKey : 'revenue';
            const state = getTrendState();
            const meta = state.metrics[key];
            const values = meta.series;

            updateTrendSubtitle(state, key);
            updateTrendMetaSummary(state, meta);

            if (state.labels.length === 0 || values.length === 0) {
                if (trendChart) {
                    trendChart.destroy();
                    trendChart = null;
                }
                trendCanvas.hidden = true;
                if (trendEmpty) trendEmpty.hidden = false;
                return;
            }

            trendCanvas.hidden = false;
            if (trendEmpty) trendEmpty.hidden = true;

            const isOrdersLine = key === 'orders';
            const isGrossProfit = key === 'gross_profit';
            const chartType = isOrdersLine ? 'line' : 'bar';

            const projRemRaw = state.projRemaining[key];
            const projRemSeries = Array.isArray(projRemRaw) ? projRemRaw : [];
            const projTotalRaw = state.projTotal[key];
            const projTotalVal = (state.partialIndex !== null && Array.isArray(projTotalRaw))
                ? projTotalRaw[state.partialIndex]
                : (typeof projTotalRaw === 'number' ? projTotalRaw : null);

            const actualMtd = state.partialIndex !== null ? (Number(values[state.partialIndex]) || 0) : 0;
            const projRemAtPartial = state.partialIndex !== null ? Math.max(0, Number(projRemSeries[state.partialIndex]) || 0) : 0;
            const projEndVal = projTotalVal !== null ? Number(projTotalVal) : (actualMtd + projRemAtPartial);
            const hasProjection = (
                state.partialIndex !== null &&
                state.partialIndex < state.labels.length &&
                projRemAtPartial > 0 &&
                projEndVal > actualMtd
            );

            // Use floating bars + grouped:false on bar charts so backdrop bars, hatch projections,
            // and the 3M moving average line never collide with Chart.js stacking.
            const scales = CT.buildCartesianScales({
                yFormatter: meta.yFormatter,
                maxTicksLimit: 5,
                xMaxTicksLimit: 12,
            });
            scales.x.stacked = false;
            scales.y.stacked = false;

            const tooltip = CT.buildTooltipOptions(function (ctxItem) {
                const idx = ctxItem.dataIndex;
                const ds = ctxItem.dataset || {};
                if (ds.isMovingAvg) {
                    const y = ctxItem.parsed ? ctxItem.parsed.y : null;
                    if (y === null || y === undefined) return '';
                    return ' 3M Moving Avg: ' + meta.valueFormatter(y);
                }
                if (ds.isBackdrop) {
                    return ' Revenue: ' + CT.formatExactCurrency(ctxItem.parsed.y);
                }
                if (ds.isProjection) {
                    if (!hasProjection || idx !== state.partialIndex) return '';
                    return ' Projected Full Month: ' + meta.valueFormatter(projEndVal);
                }
                if (hasProjection && idx === state.partialIndex) {
                    return ' Actual (MTD): ' + meta.valueFormatter(ctxItem.parsed.y);
                }
                return ' ' + meta.label + ': ' + meta.valueFormatter(ctxItem.parsed.y);
            }, function (items) {
                if (!items || !items.length) return '';
                const idx = items[0].dataIndex;
                const baseTitle = state.labels[idx] || '';
                if (idx === state.partialIndex && state.daysElapsed && state.daysInMonth) {
                    return baseTitle + ' (' + state.daysElapsed + '/' + state.daysInMonth + ' days)';
                }
                return baseTitle;
            });

            tooltip.filter = function (item) {
                const ds = item.dataset || {};
                if (ds.isProjection) {
                    return hasProjection && item.dataIndex === state.partialIndex;
                }
                if (ds.isMovingAvg) {
                    return item.parsed && item.parsed.y !== null && item.parsed.y !== undefined;
                }
                return true;
            };

            const datasets = [];
            const activeColor = meta.color;

            if (isOrdersLine) {
                const actualPointRadii = state.labels.map(function (_lbl, idx) {
                    return (hasProjection && idx === state.partialIndex) ? 4 : 0;
                });

                datasets.push(Object.assign({}, CT.lineDatasetDefaults, {
                    label: meta.label,
                    data: values,
                    order: 2,
                    borderColor: activeColor,
                    borderWidth: 2,
                    tension: 0.25,
                    fill: 'origin',
                    backgroundColor: function (context) {
                        const chart = context.chart;
                        const area = chart.chartArea;
                        if (!area) return CT.toRgba(activeColor, 0.08);
                        const grad = chart.ctx.createLinearGradient(0, area.top, 0, area.bottom);
                        grad.addColorStop(0, CT.toRgba(activeColor, 0.12));
                        grad.addColorStop(1, CT.toRgba(activeColor, 0.0));
                        return grad;
                    },
                    pointRadius: actualPointRadii,
                    pointBackgroundColor: activeColor,
                    pointBorderColor: activeColor,
                    pointBorderWidth: 0,
                    pointHoverRadius: 5,
                    pointHoverBackgroundColor: activeColor,
                    pointHoverBorderColor: P.textPrimary,
                    pointHoverBorderWidth: 1.5,
                }));

                if (hasProjection) {
                    const projLineData = state.labels.map(function (_lbl, idx) {
                        if (idx === state.partialIndex) return projEndVal;
                        if (state.partialIndex > 0 && idx === state.partialIndex - 1) {
                            return Number(values[idx]) || 0;
                        }
                        return null;
                    });
                    const projPointRadii = state.labels.map(function (_lbl, idx) {
                        return idx === state.partialIndex ? 4 : 0;
                    });
                    datasets.push({
                        label: 'Projected Full Month',
                        data: projLineData,
                        isProjection: true,
                        order: 1,
                        borderColor: activeColor,
                        borderWidth: 2,
                        borderDash: [4, 4],
                        tension: 0,
                        fill: false,
                        spanGaps: false,
                        pointRadius: projPointRadii,
                        pointBackgroundColor: P.bgSurface,
                        pointBorderColor: activeColor,
                        pointBorderWidth: 2,
                        pointHoverRadius: state.labels.map(function (_lbl, idx) {
                            return idx === state.partialIndex ? 6 : 0;
                        }),
                        pointHoverBackgroundColor: P.bgSurface,
                        pointHoverBorderColor: activeColor,
                        pointHoverBorderWidth: 2,
                    });
                }
            } else {
                const barPct = isGrossProfit ? 0.54 : CT.barDatasetDefaults.barPercentage;
                const catPct = CT.barDatasetDefaults.categoryPercentage;

                if (isGrossProfit) {
                    datasets.push({
                        label: 'Revenue',
                        data: state.revenueSeries,
                        isBackdrop: true,
                        grouped: false,
                        order: 3,
                        backgroundColor: P.revenueBackdrop || 'rgba(255, 255, 255, 0.07)',
                        hoverBackgroundColor: 'rgba(255, 255, 255, 0.11)',
                        borderRadius: { topLeft: 3, topRight: 3 },
                        borderSkipped: 'bottom',
                        borderWidth: 0,
                        barPercentage: 0.78,
                        categoryPercentage: catPct,
                    });
                }

                const barColors = getBarColors(values, activeColor, state.activeIndex, isGrossProfit);
                const actualBorderRadius = function (ctx) {
                    const val = Number(ctx.raw);
                    if (hasProjection && ctx.dataIndex === state.partialIndex && val >= 0) {
                        return { topLeft: 0, topRight: 0, bottomLeft: 0, bottomRight: 0 };
                    }
                    if (val < 0) {
                        return { topLeft: 0, topRight: 0, bottomLeft: 3, bottomRight: 3 };
                    }
                    return { topLeft: 3, topRight: 3, bottomLeft: 0, bottomRight: 0 };
                };

                datasets.push(Object.assign({}, CT.barDatasetDefaults, {
                    label: meta.label,
                    data: values,
                    grouped: false,
                    order: 2,
                    backgroundColor: barColors,
                    hoverBackgroundColor: values.map(function (v) {
                        return (isGrossProfit && Number(v) < 0) ? '#E86A76' : meta.hoverColor;
                    }),
                    borderRadius: actualBorderRadius,
                    borderSkipped: false,
                    barPercentage: barPct,
                    categoryPercentage: catPct,
                }));

                if (hasProjection) {
                    const floatingProj = state.labels.map(function (_lbl, idx) {
                        return idx === state.partialIndex ? [actualMtd, projEndVal] : null;
                    });
                    const hatchFill = typeof CT.createDiagonalHatchPattern === 'function'
                        ? CT.createDiagonalHatchPattern(activeColor, 0.35)
                        : CT.toRgba(activeColor, 0.28);
                    const hatchHover = typeof CT.createDiagonalHatchPattern === 'function'
                        ? CT.createDiagonalHatchPattern(activeColor, 0.5)
                        : CT.toRgba(activeColor, 0.4);

                    datasets.push({
                        label: 'Projected Remaining',
                        data: floatingProj,
                        isProjection: true,
                        grouped: false,
                        order: 1,
                        backgroundColor: hatchFill,
                        hoverBackgroundColor: hatchHover,
                        borderRadius: { topLeft: 3, topRight: 3 },
                        borderSkipped: 'bottom',
                        borderWidth: 0,
                        barPercentage: barPct,
                        categoryPercentage: catPct,
                    });
                }
            }

            // 3-month moving average trendline spanning edge-to-edge (progressive initial window + projected MTD endpoint)
            const maSeries = computeMovingAverage(values, 3, state.partialIndex, hasProjection ? projEndVal : null);
            if (maSeries) {
                datasets.push({
                    type: 'line',
                    label: '3M Moving Avg',
                    data: maSeries,
                    isMovingAvg: true,
                    order: 0,
                    borderColor: P.movingAvg || 'rgba(244, 244, 246, 0.45)',
                    borderWidth: 1.5,
                    borderDash: [4, 4],
                    tension: 0.25,
                    fill: false,
                    spanGaps: false,
                    pointRadius: 0,
                    pointHoverRadius: 3,
                    pointHoverBackgroundColor: P.textPrimary,
                    pointHoverBorderColor: P.bgSurface,
                    pointHoverBorderWidth: 1,
                });
            }

            if (trendChart) {
                trendChart.destroy();
                trendChart = null;
            }

            const ctx2d = trendCanvas.getContext('2d');
            trendChart = new Chart(ctx2d, {
                type: chartType,
                data: {
                    labels: state.labels,
                    datasets: datasets,
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    animation: false,
                    interaction: {
                        mode: 'index',
                        intersect: false,
                    },
                    onHover: function (event, elements) {
                        const target = event && event.native ? event.native.target : null;
                        if (!target) return;
                        const st = getTrendState();
                        const clickable = st.granularity === 'month' && elements && elements.length > 0 && st.monthKeys[elements[0].index];
                        target.style.cursor = clickable ? 'pointer' : 'default';
                    },
                    onClick: function (_event, elements) {
                        const st = getTrendState();
                        if (st.granularity !== 'month' || !elements || elements.length === 0) return;
                        const mk = st.monthKeys[elements[0].index];
                        if (mk) {
                            navigateWithUrl({ range: 'month', month: mk, start: '', end: '', category: activeCategory });
                        }
                    },
                    plugins: {
                        legend: { display: false },
                        tooltip: tooltip,
                    },
                    scales: scales,
                },
                plugins: [CT.verticalCrosshairPlugin],
            });
        }

        trendMetricBtns.forEach(function (btn) {
            btn.addEventListener('click', function () {
                const metric = btn.getAttribute('data-trend-metric');
                if (!metric || metric === currentTrendMetric) return;
                currentTrendMetric = metric;
                trendMetricBtns.forEach(function (b) {
                    const active = b === btn;
                    b.classList.toggle('is-active', active);
                    b.setAttribute('aria-pressed', String(active));
                });
                renderTrendChart(metric);
            });
        });

        renderTrendChart(currentTrendMetric);

        // ------------------------------------------------------------------
        // 3. Revenue by Category Donut (No Overlapping Hover Tooltip)
        // ------------------------------------------------------------------
        let rawCatPayload = parseJsonScript('bi-category-data', []);
        let categories = [];
        let totalCategoryRevenue = 0;
        let categoryColorMap = {};
        let restingCatIdx = null;
        let currentHighlightIdx = null;
        let donutChart = null;

        function normalizeCategories(rawPayload) {
            const list = Array.isArray(rawPayload)
                ? rawPayload
                : (rawPayload && Array.isArray(rawPayload.categories) ? rawPayload.categories : []);

            const parsed = list
                .map(function (item, idx) {
                    const rawLabel = item.label || item.category || item.name || 'Other';
                    const label = CT.formatCategoryLabel(rawLabel);
                    const revenue = Number(item.revenue) || 0;
                    const isOther = label.toLowerCase() === 'other';
                    const color = item.color || (isOther ? P.catOther : P.categorical[idx % P.categorical.length]);
                    const rawPct = item.pct !== undefined
                        ? item.pct
                        : (item.share_pct !== undefined ? item.share_pct : item.share);
                    return {
                        rawName: item.raw_name || rawLabel,
                        label: label,
                        revenue: revenue,
                        color: color,
                        pct: rawPct !== undefined ? Number(rawPct) : null,
                    };
                })
                .filter(function (c) { return c.revenue > 0; });

            const total = parsed.reduce(function (sum, c) { return sum + c.revenue; }, 0);
            parsed.forEach(function (c) {
                if (c.pct === null || Number.isNaN(c.pct)) {
                    c.pct = total > 0 ? (c.revenue / total) * 100 : 0;
                }
            });

            const colorMap = {};
            parsed.forEach(function (c) {
                colorMap[c.label.toLowerCase()] = c.color;
            });

            return { list: parsed, total: total, colorMap: colorMap };
        }

        function updateDonutCenter(index) {
            if (!donutCenterLabel || !donutCenterValue || !donutCenterSub) return;
            if (index === null || index === undefined || !categories[index]) {
                donutCenterLabel.textContent = 'Total Revenue';
                donutCenterValue.textContent = CT.formatCompactCurrency(totalCategoryRevenue);
                donutCenterSub.textContent = categories.length + (categories.length === 1 ? ' category' : ' categories');
                return;
            }
            const cat = categories[index];
            donutCenterLabel.textContent = cat.label;
            donutCenterValue.textContent = CT.formatCompactCurrency(cat.revenue);
            donutCenterSub.textContent = cat.pct.toFixed(1) + '% share';
        }

        function applyDonutVisualState(highlightIdx) {
            currentHighlightIdx = highlightIdx;
            if (donutChart) {
                const bgColors = categories.map(function (c, i) {
                    if (highlightIdx === null || i === highlightIdx) return c.color;
                    return CT.toRgba(c.color, 0.25);
                });
                donutChart.data.datasets[0].backgroundColor = bgColors;
                donutChart.update('none');
            }
            if (legendList) {
                legendList.querySelectorAll('.dash-legend-item').forEach(function (btn, i) {
                    btn.classList.toggle('is-active', highlightIdx !== null && i === highlightIdx);
                    btn.classList.toggle('is-dimmed', highlightIdx !== null && i !== highlightIdx);
                });
            }
            updateDonutCenter(highlightIdx);
        }

        function resetDonutState() {
            if (currentHighlightIdx !== restingCatIdx) {
                applyDonutVisualState(restingCatIdx);
            }
        }

        function renderCategoryDonut(rawPayload) {
            const norm = normalizeCategories(rawPayload);
            categories = norm.list;
            totalCategoryRevenue = norm.total;
            categoryColorMap = norm.colorMap;

            const activeIdx = activeCategory
                ? categories.findIndex(function (c) {
                    return isSameCategory(c.label, activeCategory);
                })
                : -1;
            restingCatIdx = activeIdx >= 0 ? activeIdx : null;
            currentHighlightIdx = restingCatIdx;

            if (categories.length === 0) {
                if (donutChart) {
                    donutChart.destroy();
                    donutChart = null;
                }
                if (donutLayout) donutLayout.hidden = true;
                if (donutEmpty) donutEmpty.hidden = false;
                if (legendList) legendList.innerHTML = '';
                return;
            }

            if (donutLayout) donutLayout.hidden = false;
            if (donutEmpty) donutEmpty.hidden = true;

            const sliceColors = categories.map(function (c, i) {
                if (restingCatIdx === null || i === restingCatIdx) return c.color;
                return CT.toRgba(c.color, 0.25);
            });

            updateDonutCenter(restingCatIdx);

            if (donutCanvas && typeof Chart !== 'undefined') {
                if (donutChart) {
                    donutChart.data.labels = categories.map(function (c) { return c.label; });
                    donutChart.data.datasets[0] = Object.assign({}, CT.donutDefaults, {
                        data: categories.map(function (c) { return c.revenue; }),
                        backgroundColor: sliceColors,
                    });
                    donutChart.update();
                } else {
                    donutChart = new Chart(donutCanvas.getContext('2d'), {
                        type: 'doughnut',
                        data: {
                            labels: categories.map(function (c) { return c.label; }),
                            datasets: [Object.assign({}, CT.donutDefaults, {
                                data: categories.map(function (c) { return c.revenue; }),
                                backgroundColor: sliceColors,
                            })],
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: true,
                            animation: { duration: 360 },
                            plugins: {
                                legend: { display: false },
                                tooltip: { enabled: false },
                            },
                            onHover: function (event, elements) {
                                const target = event && event.native ? event.native.target : null;
                                if (target) {
                                    target.style.cursor = elements && elements.length > 0 ? 'pointer' : 'default';
                                }
                                if (elements && elements.length > 0) {
                                    const idx = elements[0].index;
                                    if (currentHighlightIdx !== idx) {
                                        applyDonutVisualState(idx);
                                    }
                                } else {
                                    resetDonutState();
                                }
                            },
                            onClick: function (_event, elements) {
                                if (!elements || elements.length === 0) return;
                                const cat = categories[elements[0].index];
                                if (cat) {
                                    toggleCategoryFilter(cat.label);
                                }
                            },
                        },
                    });
                    donutCanvas.addEventListener('mouseleave', resetDonutState);
                }
            }

            if (legendList) {
                legendList.innerHTML = '';
                categories.forEach(function (cat, idx) {
                    const li = document.createElement('li');
                    const btn = document.createElement('button');
                    btn.type = 'button';
                    btn.className = 'dash-legend-item';
                    if (restingCatIdx !== null) {
                        btn.classList.toggle('is-active', idx === restingCatIdx);
                        btn.classList.toggle('is-dimmed', idx !== restingCatIdx);
                    }
                    btn.setAttribute('aria-pressed', String(restingCatIdx === idx));
                    btn.title = 'Cross-filter dashboard by ' + cat.label;

                    const left = document.createElement('span');
                    left.className = 'dash-legend-item__left';

                    const dot = document.createElement('span');
                    dot.className = 'dash-legend-item__dot';
                    dot.style.backgroundColor = cat.color;
                    dot.setAttribute('aria-hidden', 'true');

                    const name = document.createElement('span');
                    name.className = 'dash-legend-item__name';
                    name.textContent = cat.label;

                    const stats = document.createElement('span');
                    stats.className = 'dash-legend-item__stats';

                    const rev = document.createElement('span');
                    rev.className = 'dash-legend-item__rev';
                    rev.textContent = CT.formatCompactCurrency(cat.revenue);

                    const pct = document.createElement('span');
                    pct.className = 'dash-legend-item__pct';
                    pct.textContent = cat.pct.toFixed(1) + '%';

                    left.appendChild(dot);
                    left.appendChild(name);
                    stats.appendChild(rev);
                    stats.appendChild(pct);
                    btn.appendChild(left);
                    btn.appendChild(stats);
                    li.appendChild(btn);

                    btn.addEventListener('mouseenter', function () { applyDonutVisualState(idx); });
                    btn.addEventListener('mouseleave', resetDonutState);
                    btn.addEventListener('focus', function () { applyDonutVisualState(idx); });
                    btn.addEventListener('blur', resetDonutState);
                    btn.addEventListener('click', function () {
                        toggleCategoryFilter(cat.label);
                    });

                    legendList.appendChild(li);
                });
            }
        }

        function toggleCategoryFilter(categoryLabel) {
            const raw = (categoryLabel || '').trim();
            const isClearing = !raw || isSameCategory(raw, activeCategory);
            navigateWithUrl({ category: isClearing ? '' : toQueryCategory(raw) });
        }

        renderCategoryDonut(rawCatPayload);

        // ------------------------------------------------------------------
        // 4. Tabbed Products Table (Client-Side Tabs + Search + Show More)
        // ------------------------------------------------------------------
        let tabsPayload = parseJsonScript('bi-products-tabs-data', {});
        let tabRows = {
            top_revenue: Array.isArray(tabsPayload.top_revenue) ? tabsPayload.top_revenue : null,
            low_margin: Array.isArray(tabsPayload.low_margin) ? tabsPayload.low_margin : null,
            slow_movers: Array.isArray(tabsPayload.slow_movers) ? tabsPayload.slow_movers : null,
        };
        let tabTotals = (tabsPayload && typeof tabsPayload.totals === 'object' && tabsPayload.totals)
            ? tabsPayload.totals
            : {};

        let activeProductTab = 'top_revenue';
        let showAllRows = false;
        let selectedRow = null;
        let lastInvokingRow = null;

        function bindRowInteractions(row) {
            row.addEventListener('click', function (e) {
                openProductDrawer(row, e.detail === 0);
            });
            row.addEventListener('keydown', function (e) {
                if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    openProductDrawer(row, true);
                }
            });
        }

        function createMarginSpan(marginPct) {
            const span = document.createElement('span');
            if (marginPct === null || marginPct === undefined || Number.isNaN(Number(marginPct))) {
                span.className = 'dash-margin-muted';
                span.textContent = '—';
                return span;
            }
            const m = Number(marginPct);
            if (m >= 30) {
                span.className = 'dash-margin-positive';
            } else if (m >= 15) {
                span.className = 'dash-margin-warning';
            } else {
                span.className = 'dash-margin-negative';
            }
            span.textContent = m.toFixed(1) + '%';
            return span;
        }

        function getNormalizedTabRows(tabKey) {
            const list = tabRows[tabKey];
            if (!Array.isArray(list)) return null;
            return list.map(function (item, idx) {
                const rawTitle = item.title || item.item__title || 'Untitled Product';
                const rawCat = item.category_label || item.category || item.item__category__name || 'Uncategorized';
                const catLabel = CT.formatCategoryLabel(rawCat);
                const rev = Number(item.total_revenue_generated !== undefined ? item.total_revenue_generated : item.revenue) || 0;
                const unitCost = (item.unit_cost !== undefined && item.unit_cost !== null) ? item.unit_cost : item.cost;
                const price = Number(item.price !== undefined ? item.price : item.item__price) || 0;
                const units = Number(item.total_units_sold !== undefined ? item.total_units_sold : item.units) || 0;
                const marginPct = (item.unit_margin_pct !== undefined && item.unit_margin_pct !== null)
                    ? item.unit_margin_pct
                    : (item.gross_margin_pct !== undefined && item.gross_margin_pct !== null ? item.gross_margin_pct : item.margin_pct);
                const barPct = item.revenue_bar_pct !== undefined ? Number(item.revenue_bar_pct) : null;
                const color = item.category_color || categoryColorMap[catLabel.toLowerCase()] || P.categorical[idx % P.categorical.length];

                return {
                    id: item.item_id !== undefined ? item.item_id : item.item__id,
                    rank: item.rank_padded || String(idx + 1).padStart(2, '0'),
                    title: rawTitle,
                    categoryLabel: catLabel,
                    categoryColor: color,
                    price: price,
                    unitCost: unitCost !== null && unitCost !== undefined && unitCost !== '' && Number.isFinite(Number(unitCost)) ? Number(unitCost) : null,
                    marginPct: marginPct !== null && marginPct !== undefined && marginPct !== '' && Number.isFinite(Number(marginPct)) ? Number(marginPct) : null,
                    units: units,
                    revenue: rev,
                    barPct: barPct,
                };
            });
        }

        function renderEmptyTableRow(message) {
            if (!tbody) return;
            tbody.innerHTML = '';
            const tr = document.createElement('tr');
            const td = document.createElement('td');
            td.colSpan = 9;
            td.className = 'dash-table-empty';
            td.textContent = message;
            tr.appendChild(td);
            tbody.appendChild(tr);
        }

        function renderProductTable() {
            if (!tbody) return;
            const rowsData = getNormalizedTabRows(activeProductTab);

            if (rowsData === null) {
                const existingRows = Array.from(tbody.querySelectorAll('.product-row'));
                const q = searchInput ? searchInput.value.trim().toLowerCase() : '';
                let shown = 0;
                existingRows.forEach(function (r) {
                    const txt = (r.textContent || '').toLowerCase();
                    const match = !q || txt.includes(q);
                    r.hidden = !match;
                    if (match) shown += 1;
                });
                if (showingCount) {
                    showingCount.textContent = 'Showing ' + shown + ' of ' + existingRows.length + ' products';
                }
                if (showMoreBtn) showMoreBtn.hidden = true;
                return;
            }

            const query = searchInput ? searchInput.value.trim().toLowerCase() : '';
            const filtered = query
                ? rowsData.filter(function (r) {
                    return r.title.toLowerCase().includes(query) || r.categoryLabel.toLowerCase().includes(query);
                })
                : rowsData;

            const totalAvailable = query
                ? filtered.length
                : (typeof tabTotals[activeProductTab] === 'number' ? tabTotals[activeProductTab] : filtered.length);

            if (filtered.length === 0) {
                renderEmptyTableRow(
                    query
                        ? 'No products match your search query.'
                        : 'No products found for this view.'
                );
                if (showingCount) {
                    showingCount.textContent = 'Showing 0 of ' + totalAvailable.toLocaleString('en-US') + ' products';
                }
                if (showMoreBtn) showMoreBtn.hidden = true;
                return;
            }

            const limit = showAllRows ? filtered.length : Math.min(DEFAULT_VISIBLE_ROWS, filtered.length);
            const slice = filtered.slice(0, limit);
            const maxRev = Math.max.apply(null, filtered.map(function (r) { return r.revenue; }).concat([0]));

            tbody.innerHTML = '';
            slice.forEach(function (prod, idx) {
                const tr = document.createElement('tr');
                tr.className = 'product-row';
                tr.setAttribute('data-item-id', escapeAttr(prod.id));
                tr.setAttribute('data-product-title', escapeAttr(prod.title));
                tr.tabIndex = 0;
                tr.setAttribute('aria-label', 'Inspect performance for ' + prod.title);

                const tdRank = document.createElement('td');
                tdRank.className = 'dash-rank';
                tdRank.textContent = query ? String(idx + 1).padStart(2, '0') : prod.rank;
                tr.appendChild(tdRank);

                const tdProd = document.createElement('td');
                const titleSpan = document.createElement('span');
                titleSpan.className = 'dash-product-name';
                titleSpan.title = prod.title;
                titleSpan.textContent = prod.title;
                tdProd.appendChild(titleSpan);
                tr.appendChild(tdProd);

                const tdCat = document.createElement('td');
                const pill = document.createElement('span');
                pill.className = 'cat-pill';
                const dot = document.createElement('span');
                dot.className = 'cat-pill__dot';
                dot.style.backgroundColor = prod.categoryColor;
                dot.setAttribute('aria-hidden', 'true');
                const catTxt = document.createElement('span');
                catTxt.textContent = prod.categoryLabel;
                pill.appendChild(dot);
                pill.appendChild(catTxt);
                tdCat.appendChild(pill);
                tr.appendChild(tdCat);

                const tdPrice = document.createElement('td');
                tdPrice.className = 'num';
                tdPrice.textContent = CT.formatExactCurrency(prod.price);
                tr.appendChild(tdPrice);

                const tdCost = document.createElement('td');
                tdCost.className = 'num';
                tdCost.textContent = prod.unitCost !== null ? CT.formatExactCurrency(prod.unitCost) : '—';
                tr.appendChild(tdCost);

                const tdMargin = document.createElement('td');
                tdMargin.className = 'num';
                tdMargin.appendChild(createMarginSpan(prod.marginPct));
                tr.appendChild(tdMargin);

                const tdUnits = document.createElement('td');
                tdUnits.className = 'num';
                tdUnits.textContent = Math.round(prod.units).toLocaleString('en-US');
                tr.appendChild(tdUnits);

                const tdRev = document.createElement('td');
                tdRev.className = 'num';
                const revCell = document.createElement('div');
                revCell.className = 'rev-bar-cell';
                const revVal = document.createElement('span');
                revVal.textContent = CT.formatExactCurrency(prod.revenue);
                const track = document.createElement('div');
                track.className = 'rev-bar-track';
                track.setAttribute('aria-hidden', 'true');
                const fill = document.createElement('div');
                fill.className = 'rev-bar-fill';
                const computedPct = prod.barPct !== null
                    ? prod.barPct
                    : (maxRev > 0 ? Math.max(0, Math.min(100, (prod.revenue / maxRev) * 100)) : 0);
                fill.style.width = computedPct.toFixed(1) + '%';
                track.appendChild(fill);
                revCell.appendChild(revVal);
                revCell.appendChild(track);
                tdRev.appendChild(revCell);
                tr.appendChild(tdRev);

                const tdChev = document.createElement('td');
                tdChev.className = 'dash-chevron-col';
                tdChev.setAttribute('aria-hidden', 'true');
                const chev = document.createElement('span');
                chev.className = 'row-chevron';
                chev.textContent = '›';
                tdChev.appendChild(chev);
                tr.appendChild(tdChev);

                bindRowInteractions(tr);
                tbody.appendChild(tr);
            });

            if (showingCount) {
                showingCount.textContent = 'Showing ' + slice.length.toLocaleString('en-US') + ' of ' + totalAvailable.toLocaleString('en-US') + ' products';
            }
            if (showMoreBtn) {
                const hasMore = filtered.length > DEFAULT_VISIBLE_ROWS;
                showMoreBtn.hidden = !hasMore;
                showMoreBtn.textContent = showAllRows
                    ? 'Show fewer'
                    : 'Show more (' + (filtered.length - DEFAULT_VISIBLE_ROWS) + ')';
            }
        }

        function switchProductTab(tabKey, shouldScroll) {
            activeProductTab = tabKey;
            showAllRows = false;
            tabButtons.forEach(function (btn) {
                const active = btn.getAttribute('data-product-tab') === tabKey;
                btn.classList.toggle('is-active', active);
                btn.setAttribute('aria-selected', String(active));
            });
            renderProductTable();
            if (shouldScroll && productsSection) {
                productsSection.scrollIntoView({ behavior: 'smooth', block: 'start' });
            }
        }

        tabButtons.forEach(function (btn) {
            btn.addEventListener('click', function () {
                const tabKey = btn.getAttribute('data-product-tab');
                if (tabKey) switchProductTab(tabKey, false);
            });
        });

        if (searchInput) {
            searchInput.addEventListener('input', function () {
                showAllRows = false;
                renderProductTable();
            });
        }

        if (showMoreBtn) {
            showMoreBtn.addEventListener('click', function () {
                showAllRows = !showAllRows;
                renderProductTable();
            });
        }

        if (categorySelect) {
            categorySelect.addEventListener('change', function () {
                const nextCat = categorySelect.value.trim();
                navigateWithUrl({ category: toQueryCategory(nextCat) });
            });
        }

        // Delegate click on dismissible .filter-chip (handles dynamically created chips)
        if (dashHeaderChips) {
            dashHeaderChips.addEventListener('click', function (e) {
                const chip = e.target.closest ? e.target.closest('.filter-chip') : null;
                if (!chip || isModifiedClick(e)) return;
                e.preventDefault();
                navigateWithUrl({ category: '' });
            });
        }

        // Bind server-rendered rows in case products_tabs_json is absent
        Array.from(document.querySelectorAll('#topProductsBody .product-row')).forEach(bindRowInteractions);
        if (tabRows.top_revenue !== null) {
            renderProductTable();
        }

        // ------------------------------------------------------------------
        // 5. Business Signals Strip Actions
        // ------------------------------------------------------------------
        if (sigCatalog && productsSection) {
            sigCatalog.addEventListener('click', function () {
                productsSection.scrollIntoView({ behavior: 'smooth', block: 'start' });
            });
        }

        if (sigConcentration) {
            sigConcentration.addEventListener('click', function () {
                const topCat = sigConcentration.getAttribute('data-category') || '';
                if (topCat) {
                    toggleCategoryFilter(topCat);
                }
            });
        }

        if (sigMargin) {
            sigMargin.addEventListener('click', function () {
                switchProductTab('low_margin', true);
            });
        }

        // ------------------------------------------------------------------
        // 6. Client-Side Payload Application & Instant AJAX Navigation
        // ------------------------------------------------------------------
        function applyDeltaPill(el, value, options) {
            if (!el) return;
            const opts = options || {};
            el.classList.remove('positive', 'negative', 'warning', 'neutral');
            if (value !== null && value !== undefined && !Number.isNaN(Number(value))) {
                const num = Number(value);
                const invert = Boolean(opts.invert);
                const suffix = opts.suffix || '%';
                if (num > 0) {
                    el.classList.add(invert ? 'negative' : 'positive');
                } else if (num < 0) {
                    el.classList.add(invert ? 'positive' : 'negative');
                } else {
                    el.classList.add('neutral');
                }
                el.textContent = formatSignedNumber(num, 1) + suffix;
                el.title = opts.comparisonLabel || '';
            } else if (opts.isAllTime) {
                el.classList.add('neutral');
                el.textContent = 'All-time';
                el.title = '';
            } else {
                el.classList.add(opts.fallbackClass || 'neutral');
                el.textContent = opts.fallbackText || 'New';
                el.title = '';
            }
        }

        function syncHeaderChips() {
            if (!dashHeaderChips) return;
            dashHeaderChips.innerHTML = '';
            const displayCat = getDisplayCategoryLabel(activeCategory);
            if (!displayCat) {
                dashHeaderChips.hidden = true;
                return;
            }
            const clearHref = buildNavUrl({ category: '' });
            const chip = document.createElement('a');
            chip.href = clearHref;
            chip.className = 'filter-chip';
            chip.id = 'clearCategoryChip';
            chip.setAttribute('aria-label', 'Clear category filter ' + displayCat);

            const label = document.createElement('span');
            label.textContent = 'Category: ' + displayCat;

            const close = document.createElement('span');
            close.className = 'filter-chip__close';
            close.setAttribute('aria-hidden', 'true');
            close.innerHTML = '&times;';

            chip.appendChild(label);
            chip.appendChild(close);
            dashHeaderChips.appendChild(chip);
            dashHeaderChips.hidden = false;
        }

        function syncDatePickerControls(rangeLabel) {
            if (datePickerLabel && rangeLabel) {
                datePickerLabel.textContent = rangeLabel;
            }
            if (dateRangeCategoryInput) {
                dateRangeCategoryInput.value = toQueryCategory(activeCategory);
            }
            if (dateRangeStart) {
                dateRangeStart.value = filterStart;
            }
            if (dateRangeEnd) {
                dateRangeEnd.value = filterEnd;
            }
            if (dateMenu) {
                dateMenu.querySelectorAll('a.date-picker__item').forEach(function (link) {
                    const linkRange = link.getAttribute('data-range') || 'latest';
                    const linkMonth = link.getAttribute('data-month') || '';
                    const isActive = linkRange === 'month'
                        ? (activeRange === 'month' && activeMonth === linkMonth)
                        : (activeRange === linkRange);
                    link.classList.toggle('is-active', isActive);
                    link.setAttribute('href', buildNavUrl({
                        range: linkRange,
                        month: linkRange === 'month' ? linkMonth : '',
                        start: '',
                        end: '',
                        category: activeCategory,
                    }).replace(baseUrl, '') || '?range=' + encodeURIComponent(linkRange));
                });
            }
        }

        function syncCategorySelect(productCategories) {
            if (!categorySelect) return;
            if (Array.isArray(productCategories)) {
                categorySelect.innerHTML = '';
                const allOpt = document.createElement('option');
                allOpt.value = '';
                allOpt.textContent = 'All Categories';
                categorySelect.appendChild(allOpt);
                productCategories.forEach(function (catName) {
                    const opt = document.createElement('option');
                    opt.value = catName;
                    opt.textContent = catName;
                    categorySelect.appendChild(opt);
                });
            }
            const displayCat = getDisplayCategoryLabel(activeCategory);
            if (!displayCat) {
                categorySelect.value = '';
                return;
            }
            const matchingOpt = Array.from(categorySelect.options).find(function (opt) {
                return isSameCategory(opt.value, displayCat);
            });
            if (matchingOpt) {
                categorySelect.value = matchingOpt.value;
            } else if (displayCat.toLowerCase() === 'other') {
                const otherOpt = document.createElement('option');
                otherOpt.value = 'Other';
                otherOpt.textContent = 'Other';
                categorySelect.appendChild(otherOpt);
                categorySelect.value = 'Other';
            } else {
                categorySelect.value = '';
            }
        }

        function captureInitialSnapshot() {
            const catOptions = categorySelect
                ? Array.from(categorySelect.options)
                    .map(function (o) { return o.value; })
                    .filter(Boolean)
                : [];
            return {
                _isDomSnapshot: true,
                active_range: activeRange,
                active_month_key: activeMonth,
                filter_start: filterStart,
                filter_end: filterEnd,
                active_category: activeCategory,
                subtitle_text: dashSubtitleText ? dashSubtitleText.textContent : '',
                range_label: datePickerLabel ? datePickerLabel.textContent : '',
                is_partial_month: mtdBadge ? !mtdBadge.hidden : false,
                product_categories: catOptions,
                kpis_dom: {
                    revVal: kpiRevenueValue ? kpiRevenueValue.textContent : '',
                    revDeltaClass: kpiRevenueDelta ? kpiRevenueDelta.className : '',
                    revDeltaText: kpiRevenueDelta ? kpiRevenueDelta.textContent.trim() : '',
                    revDeltaTitle: kpiRevenueDelta ? kpiRevenueDelta.title : '',
                    revCtx: kpiRevenueContext ? kpiRevenueContext.textContent.trim() : '',
                    revCtxTitle: kpiRevenueContext ? kpiRevenueContext.title : '',
                    ordVal: kpiOrdersValue ? kpiOrdersValue.textContent : '',
                    ordDeltaClass: kpiOrdersDelta ? kpiOrdersDelta.className : '',
                    ordDeltaText: kpiOrdersDelta ? kpiOrdersDelta.textContent.trim() : '',
                    ordDeltaTitle: kpiOrdersDelta ? kpiOrdersDelta.title : '',
                    ordCtx: kpiOrdersContext ? kpiOrdersContext.textContent.trim() : '',
                    ordCtxTitle: kpiOrdersContext ? kpiOrdersContext.title : '',
                    aovVal: kpiAovValue ? kpiAovValue.textContent : '',
                    aovDeltaClass: kpiAovDelta ? kpiAovDelta.className : '',
                    aovDeltaText: kpiAovDelta ? kpiAovDelta.textContent.trim() : '',
                    aovDeltaTitle: kpiAovDelta ? kpiAovDelta.title : '',
                    aovCtx: kpiAovContext ? kpiAovContext.textContent.trim() : '',
                    aovCtxTitle: kpiAovContext ? kpiAovContext.title : '',
                    abnVal: kpiAbandonmentValue ? kpiAbandonmentValue.textContent : '',
                    abnDeltaClass: kpiAbandonmentDelta ? kpiAbandonmentDelta.className : '',
                    abnDeltaText: kpiAbandonmentDelta ? kpiAbandonmentDelta.textContent.trim() : '',
                    abnDeltaTitle: kpiAbandonmentDelta ? kpiAbandonmentDelta.title : '',
                    abnCtx: kpiAbandonmentContext ? kpiAbandonmentContext.textContent.trim() : '',
                    abnCtxTitle: kpiAbandonmentContext ? kpiAbandonmentContext.title : '',
                },
                signals_dom: {
                    catalogText: sigCatalogText ? sigCatalogText.textContent.trim() : '',
                    concText: sigConcentrationText ? sigConcentrationText.textContent.trim() : '',
                    concWarning: sigConcentration ? sigConcentration.classList.contains('is-warning') : false,
                    concCategory: sigConcentration ? (sigConcentration.getAttribute('data-category') || '') : '',
                    marginText: sigMarginText ? sigMarginText.textContent.trim() : '',
                    marginWarning: sigMargin ? sigMargin.classList.contains('is-warning') : false,
                },
                trend_data: trendPayload,
                category_breakdown: rawCatPayload,
                products_tabs: tabsPayload,
            };
        }

        function applyDashboardPayload(data) {
            if (!data || typeof data !== 'object') return;

            activeRange = data.active_range || 'latest';
            activeMonth = data.active_month_key || '';
            filterStart = data.filter_start || '';
            filterEnd = data.filter_end || '';
            activeCategory = data.active_category || '';

            if (root) {
                root.setAttribute('data-active-range', activeRange);
                root.setAttribute('data-active-month', activeMonth);
                root.setAttribute('data-filter-start', filterStart);
                root.setAttribute('data-filter-end', filterEnd);
                root.setAttribute('data-active-category', activeCategory);
            }

            const rangeLabel = data.range_label || data.active_range_label || data.current_month_name || '';
            if (dashSubtitleText) {
                dashSubtitleText.textContent = data.subtitle_text
                    || ('Showing ' + rangeLabel + ' · Paid, shipped & delivered orders');
            }
            if (mtdBadge) {
                mtdBadge.hidden = !data.is_partial_month;
            }
            syncHeaderChips();
            syncDatePickerControls(rangeLabel);

            if (data._isDomSnapshot && data.kpis_dom) {
                const k = data.kpis_dom;
                if (kpiRevenueValue) kpiRevenueValue.textContent = k.revVal;
                if (kpiRevenueDelta) { kpiRevenueDelta.className = k.revDeltaClass; kpiRevenueDelta.textContent = k.revDeltaText; kpiRevenueDelta.title = k.revDeltaTitle; }
                if (kpiRevenueContext) { kpiRevenueContext.textContent = k.revCtx; kpiRevenueContext.title = k.revCtxTitle; }
                if (kpiOrdersValue) kpiOrdersValue.textContent = k.ordVal;
                if (kpiOrdersDelta) { kpiOrdersDelta.className = k.ordDeltaClass; kpiOrdersDelta.textContent = k.ordDeltaText; kpiOrdersDelta.title = k.ordDeltaTitle; }
                if (kpiOrdersContext) { kpiOrdersContext.textContent = k.ordCtx; kpiOrdersContext.title = k.ordCtxTitle; }
                if (kpiAovValue) kpiAovValue.textContent = k.aovVal;
                if (kpiAovDelta) { kpiAovDelta.className = k.aovDeltaClass; kpiAovDelta.textContent = k.aovDeltaText; kpiAovDelta.title = k.aovDeltaTitle; }
                if (kpiAovContext) { kpiAovContext.textContent = k.aovCtx; kpiAovContext.title = k.aovCtxTitle; }
                if (kpiAbandonmentValue) kpiAbandonmentValue.textContent = k.abnVal;
                if (kpiAbandonmentDelta) { kpiAbandonmentDelta.className = k.abnDeltaClass; kpiAbandonmentDelta.textContent = k.abnDeltaText; kpiAbandonmentDelta.title = k.abnDeltaTitle; }
                if (kpiAbandonmentContext) { kpiAbandonmentContext.textContent = k.abnCtx; kpiAbandonmentContext.title = k.abnCtxTitle; }
            } else {
                const isAllTime = activeRange === 'all';
                const compLabel = data.comparison_label || '';
                const gmPct = Number(data.gross_margin_pct || 0).toFixed(1);
                const gmProfit = Math.round(Number(data.gross_profit || 0)).toLocaleString('en-US');
                const revCtx = 'Gross Margin: ' + gmPct + '% ($' + gmProfit + ' profit)';

                if (kpiRevenueValue) kpiRevenueValue.textContent = CT.formatExactCurrency(data.monthly_revenue);
                applyDeltaPill(kpiRevenueDelta, data.monthly_revenue_mom_pct, { isAllTime: isAllTime, comparisonLabel: compLabel, fallbackClass: 'neutral', fallbackText: 'New' });
                if (kpiRevenueContext) { kpiRevenueContext.textContent = revCtx; kpiRevenueContext.title = revCtx; }

                const activeCustomers = Math.round(Number(data.active_customers_count || 0)).toLocaleString('en-US');
                const avgUnits = Number(data.avg_units_per_order || 0).toFixed(1);
                const ordCtx = activeCustomers + ' active customers · ' + avgUnits + ' avg units/order';

                if (kpiOrdersValue) kpiOrdersValue.textContent = Math.round(Number(data.monthly_orders_count || 0)).toLocaleString('en-US');
                applyDeltaPill(kpiOrdersDelta, data.monthly_orders_mom_pct, { isAllTime: isAllTime, comparisonLabel: compLabel, fallbackClass: 'neutral', fallbackText: 'New' });
                if (kpiOrdersContext) { kpiOrdersContext.textContent = ordCtx; kpiOrdersContext.title = ordCtx; }

                let aovContext;
                if (isAllTime) {
                    aovContext = 'Across ' + Math.round(Number(data.monthly_orders_count || 0)).toLocaleString('en-US') + ' paid orders';
                } else if (data.prior_aov !== undefined && data.prior_aov !== null) {
                    const priorAovVal = Number(data.prior_aov);
                    aovContext = priorAovVal > 0
                        ? 'vs. ' + CT.formatExactCurrency(priorAovVal) + ' prior period'
                        : 'No prior period orders';
                } else if (data.avg_order_value_mom_pct !== null && data.avg_order_value_mom_pct !== undefined) {
                    aovContext = compLabel || 'Prior period comparison';
                } else {
                    aovContext = 'No prior period orders';
                }

                if (kpiAovValue) kpiAovValue.textContent = CT.formatExactCurrency(data.avg_order_value);
                applyDeltaPill(kpiAovDelta, data.avg_order_value_mom_pct, { isAllTime: isAllTime, comparisonLabel: compLabel, fallbackClass: 'neutral', fallbackText: 'New' });
                if (kpiAovContext) { kpiAovContext.textContent = aovContext; kpiAovContext.title = aovContext; }

                const openCarts = Math.round(Number(data.abandoned_carts_count || 0)).toLocaleString('en-US');
                const potRev = Math.round(Number(data.abandoned_potential_revenue || 0)).toLocaleString('en-US');
                const abnCtx = openCarts + ' open carts · $' + potRev + ' potential revenue';

                if (kpiAbandonmentValue) kpiAbandonmentValue.textContent = Number(data.abandonment_rate_pct || 0).toFixed(1) + '%';
                applyDeltaPill(kpiAbandonmentDelta, data.abandonment_rate_delta_pp, { isAllTime: isAllTime, comparisonLabel: compLabel, invert: true, suffix: 'pp', fallbackClass: 'warning', fallbackText: 'Open' });
                if (kpiAbandonmentContext) { kpiAbandonmentContext.textContent = abnCtx; kpiAbandonmentContext.title = abnCtx; }
            }

            // Signals strip
            if (data._isDomSnapshot && data.signals_dom) {
                const sd = data.signals_dom;
                if (sigCatalogText) sigCatalogText.textContent = sd.catalogText;
                if (sigConcentrationText) sigConcentrationText.textContent = sd.concText;
                if (sigConcentration) {
                    sigConcentration.classList.toggle('is-warning', Boolean(sd.concWarning));
                    sigConcentration.setAttribute('data-category', sd.concCategory);
                }
                if (sigMarginText) sigMarginText.textContent = sd.marginText;
                if (sigMargin) sigMargin.classList.toggle('is-warning', Boolean(sd.marginWarning));
            } else if (data.signals && typeof data.signals === 'object') {
                const ac = data.signals.active_catalog;
                if (sigCatalogText) {
                    if (ac) {
                        sigCatalogText.textContent = Math.round(Number(ac.sold_skus || 0)).toLocaleString('en-US')
                            + ' / ' + Math.round(Number(ac.total_skus || 0)).toLocaleString('en-US')
                            + ' SKUs sold (' + Number(ac.sell_through_pct || 0).toFixed(1) + '%)';
                    } else {
                        sigCatalogText.textContent = '0 / ' + Math.round(Number(data.total_catalog_skus || 0)).toLocaleString('en-US') + ' SKUs sold (0.0%)';
                    }
                }
                const cr = data.signals.concentration_risk;
                if (sigConcentration) {
                    const topCat = cr && cr.top_category ? cr.top_category : '';
                    sigConcentration.classList.toggle('is-warning', Boolean(cr && cr.is_warning));
                    sigConcentration.setAttribute('data-category', topCat);
                    if (sigConcentrationText) {
                        sigConcentrationText.textContent = topCat
                            ? (topCat + ' = ' + Number(cr.top_category_pct || 0).toFixed(1) + '% of revenue')
                            : 'Balanced category mix';
                    }
                }
                const ma = data.signals.margin_alert;
                if (sigMargin) {
                    sigMargin.classList.toggle('is-warning', Boolean(ma && ma.is_warning));
                    if (sigMarginText) {
                        const lowCnt = ma ? Math.round(Number(ma.low_margin_count || 0)).toLocaleString('en-US') : '0';
                        sigMarginText.textContent = lowCnt + ' products below 20% margin';
                    }
                }
            }

            // Charts & Products Table
            trendPayload = maybeParseJson(
                data.trend_data !== undefined ? data.trend_data : data.trend_data_json,
                {}
            );
            rawCatPayload = maybeParseJson(
                data.category_breakdown !== undefined ? data.category_breakdown : data.category_breakdown_json,
                []
            );
            tabsPayload = maybeParseJson(
                data.products_tabs !== undefined ? data.products_tabs : data.products_tabs_json,
                {}
            );
            tabRows = {
                top_revenue: Array.isArray(tabsPayload.top_revenue) ? tabsPayload.top_revenue : null,
                low_margin: Array.isArray(tabsPayload.low_margin) ? tabsPayload.low_margin : null,
                slow_movers: Array.isArray(tabsPayload.slow_movers) ? tabsPayload.slow_movers : null,
            };
            tabTotals = (tabsPayload && typeof tabsPayload.totals === 'object' && tabsPayload.totals)
                ? tabsPayload.totals
                : {};

            renderTrendChart(currentTrendMetric);
            renderCategoryDonut(rawCatPayload);
            syncCategorySelect(data.product_categories);
            showAllRows = false;
            renderProductTable();
        }

        function setLoading(isLoading) {
            if (!root) return;
            root.classList.toggle('is-loading', Boolean(isLoading));
        }

        function navigateWithUrl(params, options) {
            const opts = options || {};
            const resolved = resolveNavParams(params);
            const url = buildNavUrl(resolved);
            const cacheKey = makeCacheKey(resolved);

            if (activeNavAbort) {
                activeNavAbort.abort();
                activeNavAbort = null;
            }

            // Instant 0ms cache hit
            if (dashboardCache.has(cacheKey)) {
                setLoading(false);
                applyDashboardPayload(dashboardCache.get(cacheKey));
                if (!opts.skipHistory) {
                    window.history.pushState(resolved, '', url);
                }
                return;
            }

            const fetchUrl = url + (url.indexOf('?') !== -1 ? '&' : '?') + 'format=json';
            const requestId = ++activeNavRequestId;
            const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
            activeNavAbort = controller;

            setLoading(true);
            fetch(fetchUrl, {
                headers: { 'X-Requested-With': 'XMLHttpRequest' },
                signal: controller ? controller.signal : undefined,
            })
                .then(function (resp) {
                    if (!resp.ok) throw new Error('Dashboard fetch failed: ' + resp.status);
                    return resp.json();
                })
                .then(function (payload) {
                    if (requestId !== activeNavRequestId) return;
                    activeNavAbort = null;
                    dashboardCache.set(cacheKey, payload);
                    applyDashboardPayload(payload);
                    if (!opts.skipHistory) {
                        window.history.pushState(resolved, '', url);
                    }
                    setLoading(false);
                })
                .catch(function (err) {
                    if (err && err.name === 'AbortError') return;
                    if (requestId !== activeNavRequestId) return;
                    activeNavAbort = null;
                    setLoading(false);
                    // Clean progressive-enhancement fallback on network/backend error
                    window.location.href = url;
                });
        }

        // Pre-seed initial server-rendered state into dashboardCache for instant 0ms Back navigation
        const initialParams = resolveNavParams();
        dashboardCache.set(makeCacheKey(initialParams), captureInitialSnapshot());
        window.history.replaceState(initialParams, '', buildNavUrl(initialParams));

        window.addEventListener('popstate', function (event) {
            const nextParams = (event.state && event.state.range)
                ? event.state
                : parseParamsFromLocation();
            navigateWithUrl(nextParams, { skipHistory: true });
        });

        // ------------------------------------------------------------------
        // 7. Non-Modal Slide-Over Drawer (<dialog>) with Stacked MTD Projection
        // ------------------------------------------------------------------
        const drawer = document.getElementById('productDrawer');
        const drawerCloseBtn = document.getElementById('drawerCloseBtn');
        const drawerTitle = document.getElementById('drawerProductTitle');
        const drawerCategory = document.getElementById('drawerCategory');
        const drawerCategoryDot = document.getElementById('drawerCategoryDot');
        const drawerBrand = document.getElementById('drawerBrand');
        const drawerLoading = document.getElementById('drawerLoading');
        const drawerError = document.getElementById('drawerError');
        const drawerContent = document.getElementById('drawerContent');
        const drawerPrice = document.getElementById('drawerPrice');
        const drawerRevenue = document.getElementById('drawerRevenue');
        const drawerMargin = document.getElementById('drawerMargin');
        const drawerUnits = document.getElementById('drawerUnits');
        const drawerOrders = document.getElementById('drawerOrders');
        const drawerChartWrap = document.getElementById('drawerChartWrap');
        const drawerChartCanvas = document.getElementById('drawerChart');
        const drawerEmpty = document.getElementById('drawerEmpty');
        const drawerMetricBtns = Array.from(document.querySelectorAll('[data-drawer-metric]'));
        const drawerLocationsSection = document.getElementById('drawerLocationsSection');
        const drawerLocationsList = document.getElementById('drawerLocationsList');
        const drawerProfileSection = document.getElementById('drawerProfileSection');
        const profileBarNew = document.getElementById('profileBarNew');
        const profileBarReturning = document.getElementById('profileBarReturning');
        const profileNewVal = document.getElementById('profileNewVal');
        const profileReturningVal = document.getElementById('profileReturningVal');
        const profileAvgUnits = document.getElementById('profileAvgUnits');
        const perfUrlTemplate = drawer ? (drawer.getAttribute('data-perf-url-template') || '') : '';

        let drawerChart = null;
        let activeDrawerData = null;
        let activeDrawerMetric = 'revenue';
        let activeFetchId = 0;

        function clearSelectedRow() {
            if (selectedRow) {
                selectedRow.classList.remove('is-selected');
                selectedRow = null;
            }
        }

        function closeDrawer() {
            if (!drawer || !drawer.open) return;
            drawer.close();
            clearSelectedRow();
            if (lastInvokingRow && typeof lastInvokingRow.focus === 'function') {
                lastInvokingRow.focus();
                lastInvokingRow = null;
            }
        }

        function renderDrawerChart(data, metricKey) {
            const metric = metricKey === 'units' ? 'units' : 'revenue';
            const months = Array.isArray(data.months) ? data.months : [];
            const values = metric === 'units'
                ? (Array.isArray(data.units) ? data.units : [])
                : (Array.isArray(data.revenue) ? data.revenue : []);

            const partialIdx = (typeof data.partial_index === 'number' && data.partial_index >= 0)
                ? data.partial_index
                : (data.is_partial_last_month ? months.length - 1 : -1);

            const projRemMap = (data.projected_remaining && typeof data.projected_remaining === 'object')
                ? data.projected_remaining
                : {};
            const projTotalMap = (data.projected_total && typeof data.projected_total === 'object')
                ? data.projected_total
                : {};
            const projRemSeries = Array.isArray(projRemMap[metric]) ? projRemMap[metric] : [];
            const projTotalRaw = projTotalMap[metric];
            const projTotalVal = Array.isArray(projTotalRaw)
                ? projTotalRaw[partialIdx]
                : (typeof projTotalRaw === 'number' ? projTotalRaw : null);
            const actualMtd = partialIdx >= 0 ? (Number(values[partialIdx]) || 0) : 0;
            const projRemAtPartial = partialIdx >= 0 ? Math.max(0, Number(projRemSeries[partialIdx]) || 0) : 0;
            const projEndVal = projTotalVal !== null ? Number(projTotalVal) : (actualMtd + projRemAtPartial);
            const hasProjection = (
                partialIdx >= 0 &&
                partialIdx < months.length &&
                projRemAtPartial > 0 &&
                projEndVal > actualMtd
            );

            const formatExactValue = metric === 'units'
                ? function (val) { return Math.round(Number(val) || 0).toLocaleString('en-US') + ' units'; }
                : CT.formatExactCurrency;
            const yFormatter = metric === 'units' ? CT.formatCompactNumber : CT.formatCompactCurrency;
            const seriesLabel = metric === 'units' ? 'Units Sold' : 'Revenue';
            const barColor = metric === 'units' ? (P.orders || '#E09F3E') : (P.revenue || P.accentPrimary);
            const barHoverColor = metric === 'units' ? '#EBB054' : '#31BDB0';

            if (months.length === 0 || values.length === 0) {
                if (drawerChart) {
                    drawerChart.destroy();
                    drawerChart = null;
                }
                if (drawerChartWrap) drawerChartWrap.hidden = true;
                if (drawerEmpty) drawerEmpty.hidden = false;
                return;
            }

            if (drawerChartWrap) drawerChartWrap.hidden = false;
            if (drawerEmpty) drawerEmpty.hidden = true;

            if (!drawerChartCanvas || typeof Chart === 'undefined') return;
            if (drawerChart) {
                drawerChart.destroy();
                drawerChart = null;
            }

            const scales = CT.buildCartesianScales({
                yFormatter: yFormatter,
                maxTicksLimit: 5,
                xMaxTicksLimit: 6,
            });
            scales.x.stacked = false;
            scales.y.stacked = false;

            const tooltipOptions = CT.buildTooltipOptions(function (ctxItem) {
                const idx = ctxItem.dataIndex;
                const ds = ctxItem.dataset || {};
                if (ds.isProjection) {
                    if (!hasProjection || idx !== partialIdx) return '';
                    return ' Projected Full Month: ' + formatExactValue(projEndVal);
                }
                if (idx === partialIdx) {
                    return ' Actual (MTD): ' + formatExactValue(ctxItem.parsed.y);
                }
                return ' ' + seriesLabel + ': ' + formatExactValue(ctxItem.parsed.y);
            }, function (items) {
                if (!items || !items.length) return '';
                const idx = items[0].dataIndex;
                const baseTitle = months[idx] || '';
                if (idx === partialIdx && data.partial_days_elapsed && data.partial_days_in_month) {
                    return baseTitle + ' (' + data.partial_days_elapsed + '/' + data.partial_days_in_month + ' days)';
                }
                return baseTitle;
            });

            tooltipOptions.filter = function (item) {
                if (item.dataset && item.dataset.isProjection) {
                    return hasProjection && item.dataIndex === partialIdx;
                }
                return true;
            };

            const actualBorderRadius = hasProjection
                ? function (ctx) {
                    return ctx.dataIndex === partialIdx
                        ? { topLeft: 0, topRight: 0 }
                        : { topLeft: 3, topRight: 3 };
                }
                : { topLeft: 3, topRight: 3 };

            const datasets = [
                Object.assign({}, CT.barDatasetDefaults, {
                    label: seriesLabel,
                    data: values,
                    grouped: false,
                    backgroundColor: barColor,
                    hoverBackgroundColor: barHoverColor,
                    borderRadius: actualBorderRadius,
                }),
            ];

            if (hasProjection) {
                const floatingProj = months.map(function (_lbl, idx) {
                    return idx === partialIdx ? [actualMtd, projEndVal] : null;
                });
                const hatchFill = typeof CT.createDiagonalHatchPattern === 'function'
                    ? CT.createDiagonalHatchPattern(barColor, 0.35)
                    : CT.toRgba(barColor, 0.28);
                const hatchHover = typeof CT.createDiagonalHatchPattern === 'function'
                    ? CT.createDiagonalHatchPattern(barColor, 0.5)
                    : CT.toRgba(barColor, 0.4);

                datasets.push({
                    label: 'Projected Remaining',
                    data: floatingProj,
                    isProjection: true,
                    grouped: false,
                    backgroundColor: hatchFill,
                    hoverBackgroundColor: hatchHover,
                    borderRadius: { topLeft: 3, topRight: 3 },
                    borderSkipped: 'bottom',
                    borderWidth: 0,
                    barPercentage: CT.barDatasetDefaults.barPercentage,
                    categoryPercentage: CT.barDatasetDefaults.categoryPercentage,
                });
            }

            drawerChart = new Chart(drawerChartCanvas.getContext('2d'), {
                type: 'bar',
                data: {
                    labels: months,
                    datasets: datasets,
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    animation: false,
                    interaction: { mode: 'index', intersect: false },
                    plugins: {
                        legend: { display: false },
                        tooltip: tooltipOptions,
                    },
                    scales: scales,
                },
                plugins: [CT.verticalCrosshairPlugin],
            });
        }

        function renderDrawerLocations(locations) {
            if (!drawerLocationsSection || !drawerLocationsList) return;
            if (!Array.isArray(locations) || locations.length === 0) {
                drawerLocationsSection.hidden = true;
                drawerLocationsList.innerHTML = '';
                return;
            }
            const topLocations = locations.slice(0, 4);
            const maxVal = Math.max.apply(null, topLocations.map(function (loc) {
                return Number(loc.pct !== undefined ? loc.pct : (loc.orders || loc.revenue || 0)) || 0;
            }).concat([1]));

            drawerLocationsList.innerHTML = '';
            topLocations.forEach(function (loc) {
                const row = document.createElement('div');
                row.className = 'location-row';

                const top = document.createElement('div');
                top.className = 'location-row__top';

                const name = document.createElement('span');
                name.className = 'location-row__name';
                name.textContent = loc.label || loc.location || loc.country || loc.city || 'Unknown';

                const val = document.createElement('span');
                val.className = 'location-row__val';
                if (loc.pct !== undefined) {
                    val.textContent = Number(loc.pct).toFixed(1) + '%';
                } else if (loc.orders !== undefined) {
                    val.textContent = Number(loc.orders).toLocaleString('en-US') + ' orders';
                } else {
                    val.textContent = CT.formatCompactCurrency(loc.revenue || 0);
                }

                const track = document.createElement('div');
                track.className = 'location-row__track';
                const fill = document.createElement('div');
                fill.className = 'location-row__fill';
                const metric = Number(loc.pct !== undefined ? loc.pct : (loc.orders || loc.revenue || 0)) || 0;
                const widthPct = maxVal > 0 ? Math.max(4, Math.min(100, (metric / maxVal) * 100)) : 0;
                fill.style.width = widthPct.toFixed(1) + '%';

                top.appendChild(name);
                top.appendChild(val);
                track.appendChild(fill);
                row.appendChild(top);
                row.appendChild(track);
                drawerLocationsList.appendChild(row);
            });

            drawerLocationsSection.hidden = false;
        }

        function renderDrawerProfile(profile) {
            if (!drawerProfileSection) return;
            if (!profile || typeof profile !== 'object') {
                drawerProfileSection.hidden = true;
                return;
            }
            const newPct = Math.max(0, Math.min(100, Number(profile.new_buyers_pct !== undefined ? profile.new_buyers_pct : 0) || 0));
            const retPct = Math.max(0, Math.min(100, Number(profile.returning_buyers_pct !== undefined ? profile.returning_buyers_pct : (100 - newPct)) || 0));
            const avgUnits = Number(profile.avg_units_per_order || 0);

            if (profileBarNew) profileBarNew.style.width = newPct.toFixed(1) + '%';
            if (profileBarReturning) profileBarReturning.style.width = retPct.toFixed(1) + '%';
            if (profileNewVal) profileNewVal.textContent = newPct.toFixed(1) + '%';
            if (profileReturningVal) profileReturningVal.textContent = retPct.toFixed(1) + '%';
            if (profileAvgUnits) profileAvgUnits.textContent = avgUnits.toFixed(1);

            drawerProfileSection.hidden = false;
        }

        function renderDrawerData(data) {
            activeDrawerData = data;
            if (drawerLoading) drawerLoading.hidden = true;
            if (drawerError) drawerError.hidden = true;
            if (drawerContent) drawerContent.hidden = false;

            const cleanCat = CT.formatCategoryLabel(data.category || 'Uncategorized');
            if (drawerTitle) {
                drawerTitle.textContent = data.title || 'Product Details';
                drawerTitle.title = data.title || '';
            }
            if (drawerCategory) drawerCategory.textContent = cleanCat;
            if (drawerCategoryDot) {
                drawerCategoryDot.style.backgroundColor = categoryColorMap[cleanCat.toLowerCase()] || P.revenue;
            }
            if (drawerBrand) drawerBrand.textContent = data.brand || 'Generic';
            if (drawerPrice) drawerPrice.textContent = CT.formatExactCurrency(data.price);
            if (drawerRevenue) drawerRevenue.textContent = CT.formatExactCurrency(data.total_revenue);

            if (drawerMargin) {
                if (data.gross_margin_pct !== undefined && data.gross_margin_pct !== null) {
                    const gmAmt = data.gross_profit !== undefined && data.gross_profit !== null
                        ? CT.formatCompactCurrency(data.gross_profit)
                        : '';
                    drawerMargin.textContent = (gmAmt ? gmAmt + ' · ' : '') + Number(data.gross_margin_pct).toFixed(1) + '%';
                } else {
                    drawerMargin.textContent = '—';
                }
            }

            if (drawerUnits) drawerUnits.textContent = Math.round(Number(data.total_units || 0)).toLocaleString('en-US');
            if (drawerOrders) drawerOrders.textContent = Math.round(Number(data.total_orders || 0)).toLocaleString('en-US');

            drawerMetricBtns.forEach(function (b) {
                const active = b.getAttribute('data-drawer-metric') === activeDrawerMetric;
                b.classList.toggle('is-active', active);
                b.setAttribute('aria-pressed', String(active));
            });

            renderDrawerChart(data, activeDrawerMetric);
            renderDrawerLocations(data.top_locations);
            renderDrawerProfile(data.purchase_profile);
        }

        function openProductDrawer(row, openedByKeyboard) {
            if (!drawer || !perfUrlTemplate) return;
            const itemId = row.getAttribute('data-item-id');
            const title = row.getAttribute('data-product-title');
            if (!itemId) return;

            clearSelectedRow();
            lastInvokingRow = row;
            selectedRow = row;
            selectedRow.classList.add('is-selected');

            if (drawerTitle) {
                drawerTitle.textContent = title || 'Product Details';
                drawerTitle.title = title || '';
            }
            if (drawerLoading) drawerLoading.hidden = false;
            if (drawerError) drawerError.hidden = true;
            if (drawerContent) drawerContent.hidden = true;
            if (drawerEmpty) drawerEmpty.hidden = true;

            if (!drawer.open) {
                drawer.show();
                if (!openedByKeyboard && document.activeElement === drawerCloseBtn) {
                    drawerCloseBtn.blur();
                }
            }

            const sp = new URLSearchParams();
            if (activeRange) sp.set('range', activeRange);
            if (activeRange === 'month' && activeMonth) {
                sp.set('month', activeMonth);
            } else if (activeRange === 'custom' && filterStart && filterEnd) {
                sp.set('start', filterStart);
                sp.set('end', filterEnd);
            }
            const qs = sp.toString();

            const requestId = ++activeFetchId;
            const url = perfUrlTemplate.replace('/0/', '/' + encodeURIComponent(itemId) + '/') + (qs ? '?' + qs : '');

            fetch(url, { headers: { 'X-Requested-With': 'XMLHttpRequest' } })
                .then(function (resp) {
                    if (!resp.ok) throw new Error('Request failed');
                    return resp.json();
                })
                .then(function (data) {
                    if (requestId !== activeFetchId) return;
                    renderDrawerData(data);
                })
                .catch(function () {
                    if (requestId !== activeFetchId) return;
                    if (drawerLoading) drawerLoading.hidden = true;
                    if (drawerError) drawerError.hidden = false;
                });
        }

        drawerMetricBtns.forEach(function (btn) {
            btn.addEventListener('click', function () {
                const metricKey = btn.getAttribute('data-drawer-metric');
                if (!metricKey || metricKey === activeDrawerMetric) return;
                activeDrawerMetric = metricKey;
                drawerMetricBtns.forEach(function (b) {
                    const active = b === btn;
                    b.classList.toggle('is-active', active);
                    b.setAttribute('aria-pressed', String(active));
                });
                if (activeDrawerData) {
                    renderDrawerChart(activeDrawerData, activeDrawerMetric);
                }
            });
        });

        if (drawerCloseBtn) {
            drawerCloseBtn.addEventListener('click', closeDrawer);
        }

        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && drawer && drawer.open) {
                closeDrawer();
            }
        });

        document.addEventListener('click', function (e) {
            if (!drawer || !drawer.open) return;
            if (drawer.contains(e.target)) return;
            if (e.target.closest && e.target.closest('.product-row')) return;
            closeDrawer();
        });

        // ------------------------------------------------------------------
        // 8. Shared .info-tip Methodology Popover (Viewport-Clamped)
        // ------------------------------------------------------------------
        let infoPopover = document.getElementById('biInfoPopover');
        if (!infoPopover) {
            infoPopover = document.createElement('div');
            infoPopover.id = 'biInfoPopover';
            infoPopover.className = 'bi-info-popover';
            infoPopover.setAttribute('role', 'tooltip');
            infoPopover.hidden = true;
            document.body.appendChild(infoPopover);
        }

        let activeInfoTrigger = null;

        function positionInfoPopover(trigger) {
            if (!trigger || !infoPopover) return;
            const rect = trigger.getBoundingClientRect();
            const margin = 8;
            const gap = 8;

            infoPopover.style.top = '0px';
            infoPopover.style.left = '0px';
            infoPopover.hidden = false;

            const popRect = infoPopover.getBoundingClientRect();
            let top = rect.top - popRect.height - gap;
            if (top < margin) {
                top = rect.bottom + gap;
            }
            if (top + popRect.height > window.innerHeight - margin) {
                top = Math.max(margin, window.innerHeight - popRect.height - margin);
            }

            let left = rect.left + (rect.width / 2) - (popRect.width / 2);
            if (left < margin) left = margin;
            if (left + popRect.width > window.innerWidth - margin) {
                left = Math.max(margin, window.innerWidth - popRect.width - margin);
            }

            infoPopover.style.top = Math.round(top) + 'px';
            infoPopover.style.left = Math.round(left) + 'px';
        }

        function showInfoPopover(trigger) {
            const text = trigger ? trigger.getAttribute('data-info') : '';
            if (!text) return;
            activeInfoTrigger = trigger;
            infoPopover.textContent = text;
            positionInfoPopover(trigger);
        }

        function hideInfoPopover() {
            activeInfoTrigger = null;
            if (infoPopover) infoPopover.hidden = true;
        }

        document.querySelectorAll('.info-tip').forEach(function (tip) {
            tip.addEventListener('mouseenter', function () {
                showInfoPopover(tip);
            });
            tip.addEventListener('mouseleave', function () {
                if (activeInfoTrigger === tip) hideInfoPopover();
            });
            tip.addEventListener('focus', function () {
                showInfoPopover(tip);
            });
            tip.addEventListener('blur', function () {
                if (activeInfoTrigger === tip) hideInfoPopover();
            });
            tip.addEventListener('click', function (e) {
                e.preventDefault();
                e.stopPropagation();
                if (activeInfoTrigger === tip && !infoPopover.hidden) {
                    hideInfoPopover();
                } else {
                    showInfoPopover(tip);
                }
            });
            tip.addEventListener('keydown', function (e) {
                if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    e.stopPropagation();
                    if (activeInfoTrigger === tip && !infoPopover.hidden) {
                        hideInfoPopover();
                    } else {
                        showInfoPopover(tip);
                    }
                }
            });
        });

        document.addEventListener('click', function (e) {
            if (!activeInfoTrigger) return;
            if (e.target.closest && e.target.closest('.info-tip')) return;
            hideInfoPopover();
        });

        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape' && activeInfoTrigger) {
                hideInfoPopover();
            }
        });

        window.addEventListener('scroll', function () {
            if (activeInfoTrigger && !infoPopover.hidden) {
                positionInfoPopover(activeInfoTrigger);
            }
        }, true);

        window.addEventListener('resize', function () {
            if (activeInfoTrigger && !infoPopover.hidden) {
                positionInfoPopover(activeInfoTrigger);
            }
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initDashboard);
    } else {
        initDashboard();
    }
})();
