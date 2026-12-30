/*
 * static/js/scenario_lab.js
 *
 * Pure Vanilla JS controller for Scenario Lab (Iteration 3).
 * Built strictly on window.ChartTheme for consistent chart styling and formatting.
 *
 * Features:
 *  1. Strict Option A Accounting Reconciliation (Contribution Profit = Net Revenue − COGS − Domestic & Intl Carrier Cost).
 *  2. Bipolar & unipolar sliders with zero-centered dynamic fill, semantic coloring,
 *     exact 0% tick marks, flush dynamic-width inline inputs, inline-editable bounds, and dynamic range expansion.
 *  3. Auto-Elasticity (-1.2) switch linking Volume to Price changes.
 *  4. Split Domestic vs. International Carrier Cost modeling.
 *  5. Unified Color Language across Contribution Profit Bridge (waterfall with collapsed $0 steps,
 *     bright dashed connectors, unconditional direct labels) and 2-part Margin Stack (bars + live breakdown table).
 *  6. Reconciled Decision Guardrails with 1-click Break-Even and Cost Pass-Through apply.
 *  7. Save & Compare up to 3 scenarios in localStorage with toast confirmation & highlight pulse.
 *  8. Direct backend .xlsx and .pdf downloads via POST endpoints with CSRF protection.
 */

(function () {
    'use strict';

    const STORAGE_KEY = 'scenario_lab_saved_v2_usd';
    const MAX_SAVED = 3;
    const ELASTICITY = -1.2;

    // Unified Chart Color Map (strict across Profit Bridge & Margin Stack)
    const CHART_COLORS = {
        baseline: '#64748B',
        neutralSim: '#26A69A',
        gainTop: '#34B37E',
        gainBottom: '#248A60',
        simPosTop: '#34B37E',
        simPosBottom: '#1E7A55',
        dragTop: '#E05260',
        dragBottom: '#A83440',
        simNegTop: '#E05260',
        simNegBottom: '#9C303C',
        cogs: '#3F4554',
        cogsHover: '#4E5567',
        shipping: '#E09F3E',
        shippingHover: '#E8B05B',
    };

    const PRESETS = {
        black_friday: {
            label: 'Black Friday (-15% / High Vol)',
            price: -15,
            volume: 110,
            cogs: 0,
            domShipping: 0,
            intlShipping: 0,
            recovery: 15,
            repeat: 6,
        },
        inflation_shock: {
            label: 'Inflation Shock (+12% COGS)',
            price: 0,
            volume: 0,
            cogs: 12,
            domShipping: 10,
            intlShipping: 10,
            recovery: 0,
            repeat: 0,
        },
        retention_push: {
            label: 'Retention & Checkout Push',
            price: 0,
            volume: 0,
            cogs: 0,
            domShipping: 0,
            intlShipping: 0,
            recovery: 15,
            repeat: 8,
        },
        star_price_lift: {
            label: 'Star Product Price Lift',
            scope: 'stars',
            price: 5,
            volume: -3,
            cogs: 0,
            domShipping: 0,
            intlShipping: 0,
            recovery: 0,
            repeat: 0,
        },
    };

    const LEVER_KEYS = [
        'price',
        'volume',
        'cogs',
        'domShipping',
        'intlShipping',
        'recovery',
        'repeat',
    ];

    const SLIDER_CONFIG = {
        price:        { min: -30, max: 20, step: 1,   hardMin: -95, hardMax: 500, bipolar: true,  positiveWhen: 'gt0' },
        volume:       { min: -30, max: 60, step: 1,   hardMin: -95, hardMax: 500, bipolar: true,  positiveWhen: 'gt0' },
        cogs:         { min: -15, max: 25, step: 1,   hardMin: -95, hardMax: 500, bipolar: true,  positiveWhen: 'lt0' },
        domShipping:  { min: -20, max: 30, step: 1,   hardMin: -95, hardMax: 500, bipolar: true,  positiveWhen: 'lt0' },
        intlShipping: { min: -20, max: 30, step: 1,   hardMin: -95, hardMax: 500, bipolar: true,  positiveWhen: 'lt0' },
        recovery:     { min: 0,   max: 35, step: 1,   hardMin: 0,   hardMax: 100, bipolar: false, positiveWhen: 'gt0' },
        repeat:       { min: 0,   max: 15, step: 0.5, hardMin: 0,   hardMax: 100, bipolar: false, positiveWhen: 'gt0' },
    };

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

    function makeCacheKey(scope, period) {
        return String(scope || 'all') + '|' + String(period || '12m');
    }

    function roundTo(val, decimals) {
        const factor = Math.pow(10, decimals);
        return Math.round(val * factor) / factor;
    }

    function clamp(val, min, max) {
        return Math.max(min, Math.min(max, val));
    }

    function getCookieFallback(name) {
        if (typeof window.getCookie === 'function') {
            return window.getCookie(name);
        }
        if (!document.cookie) return null;
        const parts = document.cookie.split(';');
        for (let i = 0; i < parts.length; i++) {
            const cookie = parts[i].trim();
            if (cookie.substring(0, name.length + 1) === name + '=') {
                return decodeURIComponent(cookie.substring(name.length + 1));
            }
        }
        return null;
    }

    function formatBoundLabel(val) {
        const num = Number(val) || 0;
        const text = Number.isInteger(num) ? String(num) : num.toFixed(1);
        if (num > 0) return '+' + text + '%';
        return text + '%';
    }

    function formatInputNumber(val) {
        const num = Number(val) || 0;
        if (Math.abs(num) < 0.001) return '0';
        return Number.isInteger(num) ? String(num) : String(roundTo(num, 1));
    }

    function syncInlineInputWidth(input) {
        if (!input) return;
        const text = String(input.value === '' ? '0' : input.value);
        const widthCh = Math.max(1.15, text.length + 0.15);
        input.style.width = widthCh.toFixed(2) + 'ch';
    }

    function formatSignedPercent(val, decimals) {
        const d = typeof decimals === 'number' ? decimals : 1;
        const num = Number(val) || 0;
        const rounded = Math.abs(num) < Math.pow(10, -d) / 2 ? 0 : num;
        const fixed = rounded.toFixed(d);
        return (rounded > 0 ? '+' : '') + fixed + '%';
    }

    function formatSignedSliderVal(val) {
        const num = Number(val) || 0;
        if (Math.abs(num) < 0.001) return '0%';
        const formatted = Number.isInteger(num) ? String(num) : roundTo(num, 1).toFixed(1);
        return (num > 0 ? '+' : '') + formatted + '%';
    }

    function formatSignedPp(val) {
        const num = Number(val) || 0;
        const rounded = Math.abs(num) < 0.05 ? 0 : num;
        const fixed = rounded.toFixed(1);
        return (rounded > 0 ? '+' : '') + fixed + ' pp';
    }

    function formatCompactCurrencyFixed(val, CT, decimals) {
        const d = typeof decimals === 'number' ? decimals : 1;
        if (CT && typeof CT.formatCompactCurrencyFixed === 'function') {
            return CT.formatCompactCurrencyFixed(val, d);
        }
        const num = Number(val) || 0;
        const abs = Math.abs(num);
        const sign = num < 0 ? '-' : '';
        if (abs >= 1000000) return sign + '$' + (abs / 1000000).toFixed(d) + 'M';
        if (abs >= 1000) return sign + '$' + (abs / 1000).toFixed(d) + 'k';
        return sign + '$' + Math.round(abs).toString();
    }

    function formatSignedCompactCurrency(val, CT) {
        const num = Number(val) || 0;
        if (Math.abs(num) < 0.005) return '$0';
        const formattedAbs = CT.formatCompactCurrency(Math.abs(num));
        if (formattedAbs === '$0') return '$0';
        return (num > 0 ? '+' : '-') + formattedAbs;
    }

    function formatSignedCompactCurrencyFixed(val, CT, decimals) {
        const num = Number(val) || 0;
        if (Math.abs(num) < 0.005) return '$0';
        const formattedAbs = formatCompactCurrencyFixed(Math.abs(num), CT, decimals);
        if (formattedAbs === '$0') return '$0';
        return (num > 0 ? '+' : '-') + formattedAbs;
    }

    function makeVerticalGradient(chart, topColor, bottomColor) {
        const area = chart && chart.chartArea;
        const ctx = chart && chart.ctx;
        if (!ctx || !area || area.bottom <= area.top) {
            return topColor;
        }
        const grad = ctx.createLinearGradient(0, area.top, 0, area.bottom);
        grad.addColorStop(0, topColor);
        grad.addColorStop(1, bottomColor);
        return grad;
    }

    function readSavedContributionProfit(item) {
        if (!item) return 0;
        if (item.contribution_profit !== undefined) return Number(item.contribution_profit) || 0;
        return Number(item.gross_profit) || 0;
    }

    function readSavedContributionMarginPct(item) {
        if (!item) return 0;
        if (item.contribution_margin_pct !== undefined) return Number(item.contribution_margin_pct) || 0;
        return Number(item.gross_margin_pct) || 0;
    }

    function readSavedMarginDelta(item) {
        if (!item) return null;
        if (typeof item.margin_delta === 'number' && Number.isFinite(item.margin_delta)) {
            return item.margin_delta;
        }
        return null;
    }

    function loadSavedScenarios() {
        try {
            const raw = window.localStorage.getItem(STORAGE_KEY);
            if (!raw) return [];
            const parsed = JSON.parse(raw);
            if (!Array.isArray(parsed)) return [];
            return parsed.slice(0, MAX_SAVED).filter(function (item) {
                return item && typeof item === 'object' && item.assumptions;
            });
        } catch (_err) {
            return [];
        }
    }

    function persistSavedScenarios(list) {
        try {
            window.localStorage.setItem(STORAGE_KEY, JSON.stringify(list.slice(0, MAX_SAVED)));
        } catch (_err) {
            // Ignore storage quota or private browsing errors gracefully
        }
    }

    function readShippingSplit(baseline) {
        const domRaw = baseline.domestic_shipping_total !== undefined
            ? baseline.domestic_shipping_total
            : baseline.domestic_shipping;
        const intlRaw = baseline.international_shipping_total !== undefined
            ? baseline.international_shipping_total
            : baseline.international_shipping;

        const domTotal = Number(domRaw) || 0;
        const intlTotal = Number(intlRaw) || 0;

        const hasDom = typeof baseline.has_domestic_shipping === 'boolean'
            ? (baseline.has_domestic_shipping && domTotal > 0)
            : domTotal > 0;
        const hasIntl = typeof baseline.has_international_shipping === 'boolean'
            ? (baseline.has_international_shipping && intlTotal > 0)
            : intlTotal > 0;

        return {
            domTotal: domTotal,
            intlTotal: intlTotal,
            hasDom: hasDom,
            hasIntl: hasIntl,
            hasAny: hasDom || hasIntl,
            shippingTotal: (hasDom || hasIntl) ? (domTotal + intlTotal) : (Number(baseline.shipping_total) || 0),
        };
    }

    function buildKeyLeversSummary(assumptions) {
        const a = assumptions || {};
        const items = [];
        if (Number(a.price)) items.push('Price ' + formatSignedSliderVal(a.price));
        if (Number(a.volume)) items.push('Vol ' + formatSignedSliderVal(a.volume));
        if (Number(a.cogs)) items.push('COGS ' + formatSignedSliderVal(a.cogs));
        if (Number(a.dom_shipping)) items.push('Dom Carrier ' + formatSignedSliderVal(a.dom_shipping));
        if (Number(a.intl_shipping)) items.push('Intl Carrier ' + formatSignedSliderVal(a.intl_shipping));
        if (Number(a.recovery)) items.push('Rec ' + formatSignedSliderVal(a.recovery));
        if (Number(a.repeat)) items.push('Repeat ' + formatSignedSliderVal(a.repeat));
        return items.length ? items.join(' \u00B7 ') : 'Baseline (0%)';
    }

    function parseFilenameFromHeader(disposition, fallbackName) {
        if (!disposition || disposition.indexOf('attachment') === -1) return fallbackName;
        const match = /filename[^;=\n]*=((['"]).*?\2|[^;\n]*)/.exec(disposition);
        if (match && match[1]) {
            return match[1].replace(/['"]/g, '').trim() || fallbackName;
        }
        return fallbackName;
    }

    function createGuardrailNode(variant, badgeLabel, parts, action) {
        const div = document.createElement('div');
        div.className = 'sl-guardrail ' + variant;

        const bodySpan = document.createElement('span');
        bodySpan.className = 'sl-guardrail__body';

        if (badgeLabel) {
            const badge = document.createElement('span');
            badge.className = 'sl-guardrail__badge';
            badge.textContent = badgeLabel;
            bodySpan.appendChild(badge);
        }

        const textSpan = document.createElement('span');
        textSpan.className = 'sl-guardrail__text';
        parts.forEach(function (part) {
            if (typeof part === 'string') {
                textSpan.appendChild(document.createTextNode(part));
            } else if (part && part.strong) {
                const strong = document.createElement('strong');
                strong.textContent = part.strong;
                textSpan.appendChild(strong);
            }
        });
        bodySpan.appendChild(textSpan);
        div.appendChild(bodySpan);

        if (action && action.label && typeof action.onClick === 'function') {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'sl-guardrail-apply';
            btn.textContent = action.label;
            btn.addEventListener('click', action.onClick);
            div.appendChild(btn);
        }

        return div;
    }

    function initScenarioLab() {
        const CT = window.ChartTheme;
        const root = document.getElementById('scenarioRoot');
        if (!CT || !root) return;

        const P = CT.palette;
        const baselineUrl = root.getAttribute('data-baseline-url') || '';
        const labUrl = root.getAttribute('data-lab-url') || window.location.pathname;
        const exportUrl = root.getAttribute('data-export-url') || '';

        const initialBaseline = parseJsonScript('sl-baseline-data', null);
        if (!initialBaseline) return;

        // ------------------------------------------------------------------
        // State & Client-Side Cache
        // ------------------------------------------------------------------
        const baselineCache = new Map();
        let activeBaseline = initialBaseline;
        let activeAbortController = null;
        let activeRequestId = 0;
        let activePresetKey = null;
        let activeChartView = 'bridge';
        let autoElasticityOn = false;
        let lastSimulation = null;
        let lastGuardrailTexts = [];
        let lastWaterfallSteps = [];
        let savedScenarios = loadSavedScenarios();
        let lastSavedId = null;
        let exportXlsxResetTimer = null;
        let exportPdfResetTimer = null;
        let saveConfirmTimer = null;
        const prevPairSimTexts = { revenue: null, profit: null, margin: null };

        baselineCache.set(
            makeCacheKey(initialBaseline.active_scope, initialBaseline.active_period),
            initialBaseline
        );

        // ------------------------------------------------------------------
        // DOM References
        // ------------------------------------------------------------------
        const scopeSelect = document.getElementById('scenarioScopeSelect');
        const periodSelect = document.getElementById('scenarioPeriodSelect');
        const presetButtons = Array.from(document.querySelectorAll('[data-preset]'));
        const presetCustomBadge = document.getElementById('presetCustomBadge');
        const autoElasticityToggle = document.getElementById('autoElasticityToggle');

        const sliders = {
            price: document.getElementById('sliderPrice'),
            volume: document.getElementById('sliderVolume'),
            cogs: document.getElementById('sliderCogs'),
            domShipping: document.getElementById('sliderDomShipping'),
            intlShipping: document.getElementById('sliderIntlShipping'),
            recovery: document.getElementById('sliderRecovery'),
            repeat: document.getElementById('sliderRepeat'),
        };

        const inputs = {
            price: document.getElementById('inputPrice'),
            volume: document.getElementById('inputVolume'),
            cogs: document.getElementById('inputCogs'),
            domShipping: document.getElementById('inputDomShipping'),
            intlShipping: document.getElementById('inputIntlShipping'),
            recovery: document.getElementById('inputRecovery'),
            repeat: document.getElementById('inputRepeat'),
        };

        const inputWraps = {
            price: document.getElementById('wrapPrice'),
            volume: document.getElementById('wrapVolume'),
            cogs: document.getElementById('wrapCogs'),
            domShipping: document.getElementById('wrapDomShipping'),
            intlShipping: document.getElementById('wrapIntlShipping'),
            recovery: document.getElementById('wrapRecovery'),
            repeat: document.getElementById('wrapRepeat'),
        };

        const boundEls = {
            price:        { min: document.getElementById('minPrice'),        zero: document.getElementById('zeroPrice'),        max: document.getElementById('maxPrice'),        row: document.getElementById('boundsPrice') },
            volume:       { min: document.getElementById('minVolume'),       zero: document.getElementById('zeroVolume'),       max: document.getElementById('maxVolume'),       row: document.getElementById('boundsVolume') },
            cogs:         { min: document.getElementById('minCogs'),         zero: document.getElementById('zeroCogs'),         max: document.getElementById('maxCogs'),         row: document.getElementById('boundsCogs') },
            domShipping:  { min: document.getElementById('minDomShipping'),  zero: document.getElementById('zeroDomShipping'),  max: document.getElementById('maxDomShipping'),  row: document.getElementById('boundsDomShipping') },
            intlShipping: { min: document.getElementById('minIntlShipping'), zero: document.getElementById('zeroIntlShipping'), max: document.getElementById('maxIntlShipping'), row: document.getElementById('boundsIntlShipping') },
            recovery:     { min: document.getElementById('minRecovery'),     zero: null,                                          max: document.getElementById('maxRecovery'),     row: document.getElementById('boundsRecovery') },
            repeat:       { min: document.getElementById('minRepeat'),       zero: null,                                          max: document.getElementById('maxRepeat'),       row: document.getElementById('boundsRepeat') },
        };

        const domShippingLeverGroup = document.getElementById('domShippingLeverGroup');
        const intlShippingLeverGroup = document.getElementById('intlShippingLeverGroup');
        const domShippingSubtext = document.getElementById('domShippingSubtext');
        const intlShippingSubtext = document.getElementById('intlShippingSubtext');
        const recoverySubtext = document.getElementById('recoverySubtext');
        const repeatSubtext = document.getElementById('repeatSubtext');

        const chartTitle = document.getElementById('chartTitle');
        const chartSubtitle = document.getElementById('chartSubtitle');
        const chartLegend = document.getElementById('chartLegend');
        const chartEmptyNote = document.getElementById('chartEmptyNote');
        const chartStage = document.getElementById('chartStage');
        const marginShiftPill = document.getElementById('marginShiftPill');
        const marginBreakdownPanel = document.getElementById('marginBreakdownPanel');
        const marginBreakdownBody = document.getElementById('marginBreakdownBody');
        const chartViewButtons = Array.from(document.querySelectorAll('[data-chart-view]'));
        const waterfallCanvas = document.getElementById('waterfallChart');

        const pnlSimProfit = document.getElementById('pnlSimProfit');
        const pnlDeltaPill = document.getElementById('pnlDeltaPill');
        const pnlScopeMeta = document.getElementById('pnlScopeMeta');
        const pnlRevenuePair = document.getElementById('pnlRevenuePair');
        const pnlRevenueDelta = document.getElementById('pnlRevenueDelta');
        const pnlProfitPair = document.getElementById('pnlProfitPair');
        const pnlProfitDelta = document.getElementById('pnlProfitDelta');
        const pnlMarginPair = document.getElementById('pnlMarginPair');
        const pnlMarginDelta = document.getElementById('pnlMarginDelta');

        const guardrailsList = document.getElementById('guardrailsList');
        const saveScenarioBtn = document.getElementById('saveScenarioBtn');
        const saveScenarioLabel = document.getElementById('saveScenarioLabel');
        const resetBtn = document.getElementById('resetScenarioBtn');
        const exportXlsxBtn = document.getElementById('exportScenarioXlsxBtn');
        const exportPdfBtn = document.getElementById('exportScenarioPdfBtn');
        const exportPdfUrl = exportPdfBtn ? (exportPdfBtn.getAttribute('data-export-pdf-url') || '') : '';

        const savedScenariosSection = document.getElementById('savedScenariosSection');
        const savedScenariosCount = document.getElementById('savedScenariosCount');
        const savedScenariosBody = document.getElementById('savedScenariosBody');
        const clearAllScenariosBtn = document.getElementById('clearAllScenariosBtn');
        const toastContainer = document.getElementById('slToastContainer');

        // ------------------------------------------------------------------
        // Toast Notifications
        // ------------------------------------------------------------------
        function showToast(message, options) {
            if (!toastContainer) return;
            const opts = options || {};
            const toast = document.createElement('div');
            toast.className = 'sl-toast' + (opts.variant ? ' ' + opts.variant : '');
            toast.setAttribute('role', 'status');

            const text = document.createElement('span');
            text.textContent = message;
            toast.appendChild(text);

            if (opts.actionLabel && typeof opts.onAction === 'function') {
                const actionBtn = document.createElement('button');
                actionBtn.type = 'button';
                actionBtn.className = 'sl-toast__action';
                actionBtn.textContent = opts.actionLabel;
                actionBtn.addEventListener('click', function () {
                    opts.onAction();
                    toast.classList.remove('is-visible');
                    window.setTimeout(function () {
                        if (toast.parentNode) toast.parentNode.removeChild(toast);
                    }, 200);
                });
                toast.appendChild(actionBtn);
            }

            toastContainer.appendChild(toast);
            window.requestAnimationFrame(function () {
                toast.classList.add('is-visible');
            });

            const duration = typeof opts.duration === 'number' ? opts.duration : 3500;
            window.setTimeout(function () {
                toast.classList.remove('is-visible');
                window.setTimeout(function () {
                    if (toast.parentNode) toast.parentNode.removeChild(toast);
                }, 220);
            }, duration);
        }

        // ------------------------------------------------------------------
        // Slider Helpers: Semantic Color, Bipolar Fill & Dynamic Range
        // ------------------------------------------------------------------
        function getLeverTone(key, val) {
            const cfg = SLIDER_CONFIG[key];
            if (!cfg || Math.abs(val) < 0.001) {
                return { cls: 'is-neutral', color: P.sliderTrackFill || P.textSecondary };
            }
            const isPositive = cfg.positiveWhen === 'lt0' ? val < 0 : val > 0;
            return isPositive
                ? { cls: 'is-positive', color: P.semanticPositive }
                : { cls: 'is-negative', color: P.semanticNegative };
        }

        function updateSliderVisual(key, val) {
            const slider = sliders[key];
            const cfg = SLIDER_CONFIG[key];
            const bounds = boundEls[key];
            if (!slider || !cfg) return;

            const min = parseFloat(slider.min);
            const max = parseFloat(slider.max);
            const span = max - min;

            const valPct = span > 0 ? clamp(((val - min) / span) * 100, 0, 100) : 0;
            const zeroPct = cfg.bipolar && span > 0 ? clamp(((0 - min) / span) * 100, 0, 100) : 0;
            const fillStart = cfg.bipolar ? Math.min(zeroPct, valPct) : 0;
            const fillEnd = cfg.bipolar ? Math.max(zeroPct, valPct) : valPct;

            const tone = getLeverTone(key, val);

            slider.style.setProperty('--fill-start', fillStart.toFixed(2) + '%');
            slider.style.setProperty('--fill-end', fillEnd.toFixed(2) + '%');
            slider.style.setProperty('--fill-color', tone.color);
            slider.style.setProperty('--zero-pct', zeroPct.toFixed(2) + '%');

            if (bounds) {
                if (bounds.min) bounds.min.textContent = formatBoundLabel(min);
                if (bounds.max) bounds.max.textContent = formatBoundLabel(max);
                if (bounds.row && cfg.bipolar) {
                    bounds.row.style.setProperty('--zero-pct', zeroPct.toFixed(2) + '%');
                }
                if (bounds.zero && cfg.bipolar) {
                    bounds.zero.style.visibility = (zeroPct < 9 || zeroPct > 91) ? 'hidden' : 'visible';
                }
            }

            const wrap = inputWraps[key];
            const input = inputs[key];
            if (wrap) {
                wrap.classList.remove('is-positive', 'is-negative', 'is-neutral');
                wrap.classList.add(tone.cls);
                const signSpan = wrap.querySelector('.sl-inline-sign');
                if (signSpan) {
                    signSpan.textContent = val > 0.001 ? '+' : '';
                }
            }
            if (input) {
                if (document.activeElement !== input) {
                    input.value = formatInputNumber(val);
                }
                syncInlineInputWidth(input);
            }
        }

        function ensureSliderBoundsForValue(key, val) {
            const slider = sliders[key];
            const cfg = SLIDER_CONFIG[key];
            if (!slider || !cfg) return val;

            const clamped = clamp(Number(val) || 0, cfg.hardMin, cfg.hardMax);
            let min = parseFloat(slider.min);
            let max = parseFloat(slider.max);

            if (clamped < min) {
                min = Math.max(cfg.hardMin, Math.floor(clamped / 10) * 10);
                slider.min = String(min);
            }
            if (clamped > max) {
                max = Math.min(cfg.hardMax, Math.ceil(clamped / 10) * 10);
                slider.max = String(max);
            }

            if (!Number.isInteger(clamped) && parseFloat(slider.step) > 0.1) {
                slider.step = '0.1';
            }

            return clamped;
        }

        function resetAllSliderBounds() {
            LEVER_KEYS.forEach(function (key) {
                const slider = sliders[key];
                const cfg = SLIDER_CONFIG[key];
                if (!slider || !cfg) return;
                slider.min = String(cfg.min);
                slider.max = String(cfg.max);
                slider.step = String(cfg.step);
            });
        }

        function setLeverValue(key, rawVal) {
            const slider = sliders[key];
            const input = inputs[key];
            if (!slider) return 0;
            const val = ensureSliderBoundsForValue(key, rawVal);
            slider.value = String(val);
            if (input && document.activeElement !== input) {
                input.value = formatInputNumber(val);
            }
            updateSliderVisual(key, val);
            return val;
        }

        function getSliderValues() {
            const out = {};
            LEVER_KEYS.forEach(function (key) {
                out[key] = parseFloat(sliders[key] ? sliders[key].value : '0') || 0;
            });
            return out;
        }

        function applySliderValues(values) {
            LEVER_KEYS.forEach(function (key) {
                if (values[key] === undefined) return;
                setLeverValue(key, values[key]);
            });
        }

        function setAutoElasticity(enabled) {
            autoElasticityOn = Boolean(enabled);
            if (autoElasticityToggle) {
                autoElasticityToggle.setAttribute('aria-checked', String(autoElasticityOn));
            }
        }

        function hasAnyNonZeroLever(vals) {
            const ship = readShippingSplit(activeBaseline);
            return (
                Math.abs(vals.price) > 0.001 ||
                Math.abs(vals.volume) > 0.001 ||
                Math.abs(vals.cogs) > 0.001 ||
                (ship.hasDom && Math.abs(vals.domShipping) > 0.001) ||
                (ship.hasIntl && Math.abs(vals.intlShipping) > 0.001) ||
                Math.abs(vals.recovery) > 0.001 ||
                Math.abs(vals.repeat) > 0.001
            );
        }

        function syncPresetAndCustomBadge(vals) {
            if (presetCustomBadge) {
                const showCustom = !activePresetKey && hasAnyNonZeroLever(vals);
                presetCustomBadge.hidden = !showCustom;
            }
        }

        function setPresetActive(presetKey) {
            activePresetKey = presetKey || null;
            presetButtons.forEach(function (btn) {
                const isActive = Boolean(presetKey && btn.getAttribute('data-preset') === presetKey);
                btn.classList.toggle('is-active', isActive);
                btn.setAttribute('aria-pressed', String(isActive));
            });
            syncPresetAndCustomBadge(getSliderValues());
        }

        function buildAssumptionsPayload(vals, ship) {
            return {
                price: roundTo(vals.price, 1),
                volume: roundTo(vals.volume, 1),
                cogs: roundTo(vals.cogs, 1),
                dom_shipping: ship.hasDom ? roundTo(vals.domShipping, 1) : 0,
                intl_shipping: ship.hasIntl ? roundTo(vals.intlShipping, 1) : 0,
                recovery: roundTo(vals.recovery, 1),
                repeat: roundTo(vals.repeat, 1),
            };
        }

        // ------------------------------------------------------------------
        // Select Option Population & Baseline Metadata Sync
        // ------------------------------------------------------------------
        function populateSelect(selectEl, options, activeValue) {
            if (!selectEl || !Array.isArray(options) || options.length === 0) return;
            selectEl.innerHTML = '';
            options.forEach(function (opt) {
                const option = document.createElement('option');
                option.value = opt.value;
                option.textContent = opt.label;
                if (opt.value === activeValue) option.selected = true;
                selectEl.appendChild(option);
            });
        }

        function syncBaselineUI(baseline) {
            populateSelect(scopeSelect, baseline.scope_options, baseline.active_scope);
            populateSelect(periodSelect, baseline.period_options, baseline.active_period);

            const ship = readShippingSplit(baseline);

            if (domShippingLeverGroup) {
                domShippingLeverGroup.hidden = !ship.hasDom;
            }
            if (domShippingSubtext && ship.hasDom) {
                domShippingSubtext.textContent = 'Baseline: ' + CT.formatExactCurrency(ship.domTotal);
            }

            if (intlShippingLeverGroup) {
                intlShippingLeverGroup.hidden = !ship.hasIntl;
            }
            if (intlShippingSubtext && ship.hasIntl) {
                intlShippingSubtext.textContent = 'Baseline: ' + CT.formatExactCurrency(ship.intlTotal);
            }

            if (recoverySubtext) {
                const carts = Number(baseline.abandoned_carts_count) || 0;
                const abRev = Number(baseline.abandoned_revenue) || 0;
                const cartWord = carts === 1 ? 'open cart' : 'open carts';
                recoverySubtext.textContent =
                    carts.toLocaleString('en-US') + ' ' + cartWord + ' \u00B7 ' +
                    CT.formatExactCurrency(abRev) + ' at risk';
            }

            if (repeatSubtext) {
                const buyers = Number(baseline.first_time_buyers_count) || 0;
                const aov = Number(baseline.aov) || 0;
                const buyerWord = buyers === 1 ? 'first-time buyer' : 'first-time buyers';
                repeatSubtext.textContent =
                    buyers.toLocaleString('en-US') + ' ' + buyerWord + ' \u00B7 ' +
                    CT.formatExactCurrency(aov) + ' AOV';
            }

            if (pnlScopeMeta) {
                const scopeLabel = baseline.active_scope_label || baseline.active_scope || 'All Store';
                const periodLabel = baseline.active_period_label || baseline.active_period || 'Last 12 Months';
                pnlScopeMeta.textContent = scopeLabel + ' \u00B7 ' + periodLabel;
            }
        }

        // ------------------------------------------------------------------
        // Strict Option A Accounting Reconciliation (Contribution Profit)
        // ------------------------------------------------------------------
        function computeSimulation(baseline, vals) {
            const R0 = Number(baseline.revenue) || 0;
            const C0 = Number(baseline.cogs) || 0;

            const ship = readShippingSplit(baseline);
            const Sd0 = ship.hasDom ? ship.domTotal : 0;
            const Si0 = ship.hasIntl ? ship.intlTotal : 0;
            const S0 = Sd0 + Si0;

            const P0 = R0 - C0 - S0;
            const M0 = R0 > 0 ? P0 / R0 : 0;

            const Rab = Number(baseline.abandoned_revenue) || 0;
            const Nnew = Number(baseline.first_time_buyers_count) || 0;
            const AOV0 = Number(baseline.aov) || 0;

            // Slider fractions
            const p = vals.price / 100;
            const v = vals.volume / 100;
            const c = vals.cogs / 100;
            const sd = ship.hasDom ? vals.domShipping / 100 : 0;
            const si = ship.hasIntl ? vals.intlShipping / 100 : 0;
            const r = vals.recovery / 100;
            const l = vals.repeat / 100;

            // Core volume-scaled totals
            const Rcore = R0 * (1 + p) * (1 + v);
            const Ccore = C0 * (1 + c) * (1 + v);
            const SdCore = Sd0 * (1 + sd) * (1 + v);
            const SiCore = Si0 * (1 + si) * (1 + v);
            const Score = SdCore + SiCore;
            const Pcore = Rcore - Ccore - Score;

            // Waterfall decomposition (sums EXACTLY to Pcore - P0)
            const dPV = (R0 * (1 + p) * (1 + v) - (C0 + S0) * (1 + v)) - P0;
            const dCost = -(C0 * c + Sd0 * sd + Si0 * si) * (1 + v);

            // Core shares (guard against R0 === 0 or Rcore <= 0 so recovery/repeat never fabricate 100% margin)
            const hasCostBasis = R0 > 0 && Rcore > 0;
            const cogsShare = hasCostBasis ? Ccore / Rcore : 0;
            const domShipShare = hasCostBasis ? SdCore / Rcore : 0;
            const intlShipShare = hasCostBasis ? SiCore / Rcore : 0;

            // Incremental orders (apply active price factor 1 + p and core shares)
            const Rrec = hasCostBasis ? Rab * r * (1 + p) : 0;
            const Crec = Rrec * cogsShare;
            const SdRec = Rrec * domShipShare;
            const SiRec = Rrec * intlShipShare;
            const Srec = SdRec + SiRec;
            const dRec = Rrec - Crec - Srec;

            const Rrep = hasCostBasis ? (Nnew * l) * AOV0 * (1 + p) : 0;
            const Crep = Rrep * cogsShare;
            const SdRep = Rrep * domShipShare;
            const SiRep = Rrep * intlShipShare;
            const Srep = SdRep + SiRep;
            const dRep = Rrep - Crep - Srep;

            // Final reconciled totals
            const Rsim = Rcore + Rrec + Rrep;
            const Csim = Ccore + Crec + Crep;
            const SdSim = SdCore + SdRec + SdRep;
            const SiSim = SiCore + SiRec + SiRep;
            const Ssim = SdSim + SiSim;
            const Psim = Pcore + dRec + dRep;
            const Msim = Rsim > 0 ? Psim / Rsim : 0;

            // Endpoint-consistent 1-decimal percentage rounding (fixes pp contradiction)
            const baseMarginPct1 = roundTo(M0 * 100, 1);
            const simMarginPct1 = roundTo(Msim * 100, 1);
            const deltaPp = roundTo(simMarginPct1 - baseMarginPct1, 1);

            const dProfit = Psim - P0;
            const dProfitPct = Math.abs(P0) > 0.005 ? (dProfit / Math.abs(P0)) * 100 : 0;
            const dRevPct = R0 > 0 ? ((Rsim - R0) / R0) * 100 : 0;

            return {
                R0: R0,
                C0: C0,
                Sd0: Sd0,
                Si0: Si0,
                S0: S0,
                P0: P0,
                M0: M0,
                baseMarginPct1: baseMarginPct1,
                Rcore: Rcore,
                Ccore: Ccore,
                SdCore: SdCore,
                SiCore: SiCore,
                Score: Score,
                Pcore: Pcore,
                Rrec: Rrec,
                Crec: Crec,
                SdRec: SdRec,
                SiRec: SiRec,
                Srec: Srec,
                Rrep: Rrep,
                Crep: Crep,
                SdRep: SdRep,
                SiRep: SiRep,
                Srep: Srep,
                dPV: dPV,
                dCost: dCost,
                dRec: dRec,
                dRep: dRep,
                Rsim: Rsim,
                Csim: Csim,
                SdSim: SdSim,
                SiSim: SiSim,
                Ssim: Ssim,
                Psim: Psim,
                Msim: Msim,
                simMarginPct1: simMarginPct1,
                deltaPp: deltaPp,
                dProfit: dProfit,
                dProfitPct: dProfitPct,
                dRevPct: dRevPct,
                hasCostBasis: hasCostBasis,
                ship: ship,
                p: p,
                v: v,
                c: c,
                sd: sd,
                si: si,
                r: r,
                l: l,
                vals: vals,
            };
        }

        // ------------------------------------------------------------------
        // Hero Chart: Profit Bridge (Waterfall) & Margin Stack (2-Bar + Table)
        // ------------------------------------------------------------------
        let heroChart = null;

        const waterfallConnectorPlugin = {
            id: 'scenarioWaterfallConnectors',
            afterDatasetsDraw: function (chart, _args, pluginOptions) {
                const opts = pluginOptions || {};
                if (!opts.enabled) return;
                const meta = chart.getDatasetMeta(0);
                if (!meta || !meta.data || meta.data.length < 2) return;
                const runningEnds = opts.runningEnds;
                if (!Array.isArray(runningEnds)) return;

                const yScale = chart.scales && chart.scales.y;
                if (!yScale) return;

                const ctx = chart.ctx;
                ctx.save();
                ctx.setLineDash([4, 3]);
                ctx.lineWidth = 1;
                ctx.strokeStyle = 'rgba(255, 255, 255, 0.25)';

                for (let i = 0; i < meta.data.length - 1; i++) {
                    const barA = meta.data[i];
                    const barB = meta.data[i + 1];
                    if (!barA || !barB) continue;

                    const propsA = barA.getProps(['x', 'width'], true);
                    const propsB = barB.getProps(['x', 'width'], true);
                    const xStart = propsA.x + propsA.width / 2;
                    const xEnd = propsB.x - propsB.width / 2;
                    const levelVal = runningEnds[i];
                    const y = yScale.getPixelForValue(levelVal);

                    if (xEnd > xStart) {
                        ctx.beginPath();
                        ctx.moveTo(xStart, y);
                        ctx.lineTo(xEnd, y);
                        ctx.stroke();
                    }
                }
                ctx.restore();
            },
        };

        const directDataLabelsPlugin = {
            id: 'scenarioDirectDataLabels',
            afterDatasetsDraw: function (chart, _args, pluginOptions) {
                const opts = pluginOptions || {};
                if (!opts.mode) return;
                const ctx = chart.ctx;

                ctx.save();
                ctx.textAlign = 'center';

                if (opts.mode === 'bridge') {
                    const meta = chart.getDatasetMeta(0);
                    if (!meta || !meta.data || !Array.isArray(opts.rawValues)) {
                        ctx.restore();
                        return;
                    }

                    ctx.font = '500 11px ' + CT.fonts.mono;

                    meta.data.forEach(function (bar, idx) {
                        if (!bar) return;
                        const props = bar.getProps(['x', 'y', 'base'], true);
                        const rawVal = Number(opts.rawValues[idx]) || 0;
                        const isTotal = Boolean(opts.isTotalFlags && opts.isTotalFlags[idx]);

                        const topY = Math.min(props.y, props.base);
                        const botY = Math.max(props.y, props.base);

                        const label = isTotal
                            ? CT.formatCompactCurrency(rawVal)
                            : formatSignedCompactCurrency(rawVal, CT);

                        let color = P.textPrimary;
                        let drawAbove = true;
                        if (!isTotal) {
                            if (rawVal >= 0) {
                                color = P.semanticPositive;
                                drawAbove = true;
                            } else {
                                color = P.semanticNegative;
                                drawAbove = false;
                            }
                        } else if (rawVal < 0) {
                            color = P.semanticNegative;
                            drawAbove = false;
                        }

                        ctx.fillStyle = color;
                        ctx.textBaseline = drawAbove ? 'bottom' : 'top';
                        const yPos = drawAbove ? topY - 6 : botY + 6;
                        ctx.fillText(label, props.x, yPos);
                    });
                } else if (opts.mode === 'stack') {
                    const cogsMeta = chart.getDatasetMeta(0);
                    const shipMeta = chart.getDatasetMeta(1);
                    const profitMeta = chart.getDatasetMeta(2);
                    const yScale = chart.scales && chart.scales.y;
                    if (!profitMeta || !profitMeta.data) {
                        ctx.restore();
                        return;
                    }

                    [0, 1].forEach(function (idx) {
                        const bars = [
                            cogsMeta && cogsMeta.data ? cogsMeta.data[idx] : null,
                            shipMeta && shipMeta.data ? shipMeta.data[idx] : null,
                            profitMeta.data[idx] || null,
                        ].filter(Boolean);

                        if (!bars.length) return;

                        let highestTop = Infinity;
                        let barX = bars[0].getProps(['x'], true).x;
                        let barWidth = bars[0].getProps(['width'], true).width || 48;
                        bars.forEach(function (b) {
                            const p = b.getProps(['x', 'y', 'base', 'width'], true);
                            barX = p.x;
                            barWidth = p.width || barWidth;
                            highestTop = Math.min(highestTop, p.y, p.base);
                        });

                        const revVal = idx === 0 ? Number(opts.revBase) || 0 : Number(opts.revSim) || 0;
                        const profitVal = idx === 0 ? Number(opts.profitBase) || 0 : Number(opts.profitSim) || 0;
                        const costTotal = idx === 0
                            ? (Number(opts.cogsBase) || 0) + (Number(opts.shipBase) || 0)
                            : (Number(opts.cogsSim) || 0) + (Number(opts.shipSim) || 0);

                        if (profitVal < -0.005 && yScale) {
                            // Top of positive stack is COGS + Shipping (not Net Revenue)
                            ctx.fillStyle = P.textSecondary;
                            ctx.textBaseline = 'bottom';
                            ctx.font = '500 11px ' + CT.fonts.mono;
                            ctx.fillText('Costs ' + CT.formatCompactCurrency(costTotal), barX, highestTop - 8);

                            // Draw true Net Revenue line inside/across the cost stack
                            const revY = yScale.getPixelForValue(Math.max(0, revVal));
                            const halfW = barWidth / 2;
                            ctx.save();
                            ctx.setLineDash([4, 3]);
                            ctx.lineWidth = 1.5;
                            ctx.strokeStyle = 'rgba(244, 244, 246, 0.85)';
                            ctx.beginPath();
                            ctx.moveTo(barX - halfW - 6, revY);
                            ctx.lineTo(barX + halfW + 6, revY);
                            ctx.stroke();
                            ctx.restore();

                            // Pill label positioned cleanly at true Net Revenue level (never colliding with Costs label)
                            const revText = 'Rev ' + CT.formatCompactCurrency(revVal);
                            ctx.font = '600 10.5px ' + CT.fonts.mono;
                            const textW = ctx.measureText(revText).width;
                            const pillW = textW + 10;
                            const pillH = 18;
                            const tooCloseToTop = Math.abs(revY - highestTop) < 22;
                            const pillCenterY = tooCloseToTop ? (revY + 13) : (revY - 12);
                            const clampedCenterY = chart.chartArea
                                ? clamp(pillCenterY, chart.chartArea.top + 10, chart.chartArea.bottom - 10)
                                : pillCenterY;
                            const pillX = barX - pillW / 2;
                            const pillY = clampedCenterY - pillH / 2;

                            ctx.fillStyle = 'rgba(23, 23, 29, 0.94)';
                            ctx.beginPath();
                            if (typeof ctx.roundRect === 'function') {
                                ctx.roundRect(pillX, pillY, pillW, pillH, 4);
                            } else {
                                ctx.rect(pillX, pillY, pillW, pillH);
                            }
                            ctx.fill();
                            ctx.strokeStyle = 'rgba(244, 244, 246, 0.35)';
                            ctx.lineWidth = 1;
                            ctx.stroke();

                            ctx.fillStyle = P.textPrimary;
                            ctx.textBaseline = 'middle';
                            ctx.fillText(revText, barX, clampedCenterY);
                        } else {
                            ctx.fillStyle = P.textPrimary;
                            ctx.textBaseline = 'bottom';
                            ctx.font = '500 12px ' + CT.fonts.mono;
                            ctx.fillText(CT.formatCompactCurrency(revVal), barX, highestTop - 8);
                        }

                        // Contribution Margin % label inside profit segment if tall enough
                        const cpBar = profitMeta.data[idx];
                        if (cpBar) {
                            const cpProps = cpBar.getProps(['x', 'y', 'base', 'width'], true);
                            const cpHeight = Math.abs(cpProps.base - cpProps.y);
                            const cpCenterY = (cpProps.y + cpProps.base) / 2;
                            const marginVal = idx === 0 ? Number(opts.marginBase) || 0 : Number(opts.marginSim) || 0;
                            const marginText = marginVal.toFixed(1) + '%';

                            if (cpHeight >= 22) {
                                ctx.font = '600 11px ' + CT.fonts.mono;
                                ctx.fillStyle = '#09090C';
                                ctx.textAlign = 'center';
                                ctx.textBaseline = 'middle';
                                ctx.fillText(marginText, cpProps.x, cpCenterY);
                            }
                        }
                    });
                }

                ctx.restore();
            },
        };

        function getSimProfitColorSpec(sim) {
            if (sim.Psim > sim.P0 + 0.005) {
                return {
                    kind: 'positive',
                    top: CHART_COLORS.simPosTop,
                    bottom: CHART_COLORS.simPosBottom,
                    solid: CHART_COLORS.gainTop,
                };
            }
            if (sim.Psim < sim.P0 - 0.005) {
                return {
                    kind: 'negative',
                    top: CHART_COLORS.simNegTop,
                    bottom: CHART_COLORS.simNegBottom,
                    solid: CHART_COLORS.dragTop,
                };
            }
            return {
                kind: 'neutral',
                top: CHART_COLORS.neutralSim,
                bottom: CHART_COLORS.neutralSim,
                solid: CHART_COLORS.neutralSim,
            };
        }

        function buildWaterfallSeries(sim) {
            const p0 = sim.P0;
            let running = p0;

            const labels = [['Baseline', 'Profit']];
            const ranges = [[0, p0]];
            const stepKinds = ['baseline'];
            const rawValues = [p0];
            const isTotalFlags = [true];
            const runningEnds = [p0];
            const exportSteps = [{ label: 'Baseline Profit', value: roundTo(p0, 2), kind: 'baseline' }];

            const candidates = [
                { label: ['Price &', 'Volume'], flatLabel: 'Price & Volume', delta: sim.dPV },
                { label: ['COGS &', 'Carrier Cost'], flatLabel: 'COGS & Carrier Cost', delta: sim.dCost },
                { label: ['Checkout', 'Recovery'], flatLabel: 'Checkout Recovery', delta: sim.dRec },
                { label: ['Repeat', 'Lift'], flatLabel: 'Repeat Lift', delta: sim.dRep },
            ];

            let activeSteps = 0;
            candidates.forEach(function (step) {
                if (Math.abs(step.delta) < 0.01) return;
                activeSteps += 1;
                const next = running + step.delta;
                const kind = step.delta >= 0 ? 'gain' : 'drag';
                labels.push(step.label);
                ranges.push([running, next]);
                stepKinds.push(kind);
                rawValues.push(step.delta);
                isTotalFlags.push(false);
                running = next;
                runningEnds.push(running);
                exportSteps.push({ label: step.flatLabel, value: roundTo(step.delta, 2), kind: kind });
            });

            labels.push(['Simulated', 'Profit']);
            ranges.push([0, sim.Psim]);
            stepKinds.push('simulated');
            rawValues.push(sim.Psim);
            isTotalFlags.push(true);
            runningEnds.push(sim.Psim);
            exportSteps.push({ label: 'Simulated Profit', value: roundTo(sim.Psim, 2), kind: 'total' });

            return {
                labels: labels,
                ranges: ranges,
                stepKinds: stepKinds,
                rawValues: rawValues,
                isTotalFlags: isTotalFlags,
                runningEnds: runningEnds,
                activeSteps: activeSteps,
                exportSteps: exportSteps,
            };
        }

        function renderChartLegend(mode, sim) {
            if (!chartLegend) return;
            const simSpec = getSimProfitColorSpec(sim);
            const simDotCls = simSpec.kind === 'positive'
                ? 'sl-legend-dot--pos'
                : (simSpec.kind === 'negative' ? 'sl-legend-dot--neg' : 'sl-legend-dot--neutral');

            if (mode === 'stack') {
                chartLegend.innerHTML =
                    '<span class="sl-legend-item"><span class="sl-legend-dot sl-legend-dot--cogs"></span>COGS</span>' +
                    '<span class="sl-legend-item"><span class="sl-legend-dot sl-legend-dot--ship"></span>Carrier Cost</span>' +
                    '<span class="sl-legend-item"><span class="sl-legend-dot sl-legend-dot--base"></span>Baseline Profit</span>' +
                    '<span class="sl-legend-item"><span class="sl-legend-dot ' + simDotCls + '"></span>Simulated Profit</span>';
            } else {
                chartLegend.innerHTML =
                    '<span class="sl-legend-item"><span class="sl-legend-dot sl-legend-dot--base"></span>Baseline Profit</span>' +
                    '<span class="sl-legend-item"><span class="sl-legend-dot sl-legend-dot--pos"></span>Gain</span>' +
                    '<span class="sl-legend-item"><span class="sl-legend-dot sl-legend-dot--neg"></span>Drag</span>' +
                    '<span class="sl-legend-item"><span class="sl-legend-dot ' + simDotCls + '"></span>Simulated Profit</span>';
            }
        }

        function renderMarginBreakdown(sim) {
            if (!marginBreakdownBody) return;
            const simSpec = getSimProfitColorSpec(sim);
            const baseRev = sim.R0 > 0 ? sim.R0 : 0;
            const simRev = sim.Rsim > 0 ? sim.Rsim : 0;

            const rows = [
                {
                    label: 'COGS',
                    dotCls: 'sl-legend-dot--cogs',
                    baseVal: sim.C0,
                    basePct: baseRev > 0 ? (sim.C0 / baseRev) * 100 : 0,
                    simVal: sim.Csim,
                    simPct: simRev > 0 ? (sim.Csim / simRev) * 100 : 0,
                    isTotal: false,
                    simTone: '',
                },
                {
                    label: 'Carrier Cost',
                    dotCls: 'sl-legend-dot--ship',
                    baseVal: sim.S0,
                    basePct: baseRev > 0 ? (sim.S0 / baseRev) * 100 : 0,
                    simVal: sim.Ssim,
                    simPct: simRev > 0 ? (sim.Ssim / simRev) * 100 : 0,
                    isTotal: false,
                    simTone: '',
                },
                {
                    label: 'Contribution Profit',
                    dotCls: simSpec.kind === 'positive'
                        ? 'sl-legend-dot--pos'
                        : (simSpec.kind === 'negative' ? 'sl-legend-dot--neg' : 'sl-legend-dot--neutral'),
                    baseVal: sim.P0,
                    basePct: sim.baseMarginPct1,
                    simVal: sim.Psim,
                    simPct: sim.simMarginPct1,
                    isTotal: true,
                    simTone: simSpec.kind === 'positive' ? 'is-positive' : (simSpec.kind === 'negative' ? 'is-negative' : ''),
                },
            ];

            marginBreakdownBody.innerHTML = '';
            rows.forEach(function (row) {
                const tr = document.createElement('tr');
                if (row.isTotal) tr.className = 'is-total';

                const tdLabel = document.createElement('td');
                const lblWrap = document.createElement('span');
                lblWrap.className = 'sl-breakdown-label';
                const dot = document.createElement('span');
                dot.className = 'sl-legend-dot ' + row.dotCls;
                lblWrap.appendChild(dot);
                lblWrap.appendChild(document.createTextNode(row.label));
                tdLabel.appendChild(lblWrap);
                tr.appendChild(tdLabel);

                const tdBase = document.createElement('td');
                tdBase.className = 'num';
                const baseValEl = document.createElement('span');
                baseValEl.className = 'sl-breakdown-val';
                baseValEl.textContent = CT.formatCompactCurrency(row.baseVal);
                const basePctEl = document.createElement('span');
                basePctEl.className = 'sl-breakdown-pct';
                basePctEl.textContent = row.basePct.toFixed(1) + '%';
                tdBase.appendChild(baseValEl);
                tdBase.appendChild(basePctEl);
                tr.appendChild(tdBase);

                const tdSim = document.createElement('td');
                tdSim.className = 'num';
                const simValEl = document.createElement('span');
                simValEl.className = 'sl-breakdown-val' + (row.simTone ? ' ' + row.simTone : '');
                simValEl.textContent = CT.formatCompactCurrency(row.simVal);
                const simPctEl = document.createElement('span');
                simPctEl.className = 'sl-breakdown-pct';
                simPctEl.textContent = row.simPct.toFixed(1) + '%';
                tdSim.appendChild(simValEl);
                tdSim.appendChild(simPctEl);
                tr.appendChild(tdSim);

                marginBreakdownBody.appendChild(tr);
            });
        }

        function updateMarginShiftPill(sim, isStack) {
            if (!marginShiftPill) return;
            marginShiftPill.hidden = !isStack;
            if (!isStack) return;

            marginShiftPill.textContent =
                'Margin: ' +
                sim.baseMarginPct1.toFixed(1) + '% \u2192 ' +
                sim.simMarginPct1.toFixed(1) + '% (' +
                formatSignedPp(sim.deltaPp) + ')';

            marginShiftPill.classList.remove('positive', 'negative', 'neutral');
            if (sim.deltaPp > 0.05) marginShiftPill.classList.add('positive');
            else if (sim.deltaPp < -0.05) marginShiftPill.classList.add('negative');
            else marginShiftPill.classList.add('neutral');
        }

        function renderHeroChart(sim) {
            const series = buildWaterfallSeries(sim);
            lastWaterfallSteps = series.exportSteps;

            const isStack = activeChartView === 'stack';

            if (chartTitle) {
                chartTitle.textContent = isStack ? 'Margin Stack' : 'Contribution Profit Bridge';
            }
            if (chartSubtitle) {
                chartSubtitle.textContent = isStack
                    ? 'Baseline vs. scenario composition across COGS, carrier costs, and Contribution Profit'
                    : 'Step-by-step waterfall from baseline to simulated Contribution Profit';
            }
            if (chartStage) {
                chartStage.classList.toggle('is-stack', isStack);
            }
            if (marginBreakdownPanel) {
                marginBreakdownPanel.hidden = !isStack;
            }
            updateMarginShiftPill(sim, isStack);
            renderChartLegend(activeChartView, sim);
            if (isStack) {
                renderMarginBreakdown(sim);
            }

            if (!waterfallCanvas || typeof window.Chart !== 'function') return;

            const simColorSpec = getSimProfitColorSpec(sim);

            // Rebuild chart instance only if switching modes
            if (heroChart && heroChart.$slMode !== activeChartView) {
                heroChart.destroy();
                heroChart = null;
            }

            if (isStack) {
                if (chartEmptyNote) chartEmptyNote.hidden = true;

                const stackLabelOpts = {
                    mode: 'stack',
                    revBase: sim.R0,
                    revSim: sim.Rsim,
                    cogsBase: sim.C0,
                    cogsSim: sim.Csim,
                    shipBase: sim.S0,
                    shipSim: sim.Ssim,
                    profitBase: sim.P0,
                    profitSim: sim.Psim,
                    marginBase: sim.baseMarginPct1,
                    marginSim: sim.simMarginPct1,
                };

                const profitBgFn = function (context) {
                    if (context.dataIndex === 0) return CHART_COLORS.baseline;
                    return makeVerticalGradient(context.chart, simColorSpec.top, simColorSpec.bottom);
                };

                const datasets = [
                    {
                        label: 'COGS',
                        data: [sim.C0, sim.Csim],
                        backgroundColor: CHART_COLORS.cogs,
                        hoverBackgroundColor: CHART_COLORS.cogsHover,
                        borderWidth: 0,
                        barPercentage: 0.62,
                        categoryPercentage: 0.72,
                    },
                    {
                        label: 'Carrier Cost',
                        data: [sim.S0, sim.Ssim],
                        backgroundColor: CHART_COLORS.shipping,
                        hoverBackgroundColor: CHART_COLORS.shippingHover,
                        borderWidth: 0,
                        barPercentage: 0.62,
                        categoryPercentage: 0.72,
                    },
                    {
                        label: 'Contribution Profit',
                        data: [sim.P0, sim.Psim],
                        backgroundColor: profitBgFn,
                        hoverBackgroundColor: profitBgFn,
                        borderRadius: { topLeft: 3, topRight: 3 },
                        borderSkipped: 'bottom',
                        borderWidth: 0,
                        barPercentage: 0.62,
                        categoryPercentage: 0.72,
                    },
                ];

                if (heroChart) {
                    heroChart.data.labels = ['Baseline', 'Scenario'];
                    heroChart.data.datasets[0].data = datasets[0].data;
                    heroChart.data.datasets[1].data = datasets[1].data;
                    heroChart.data.datasets[2].data = datasets[2].data;
                    heroChart.data.datasets[2].backgroundColor = profitBgFn;
                    heroChart.data.datasets[2].hoverBackgroundColor = profitBgFn;
                    heroChart.options.plugins.scenarioDirectDataLabels = stackLabelOpts;
                    heroChart.update('none');
                    return;
                }

                const scales = CT.buildCartesianScales({
                    yFormatter: CT.formatCompactCurrency,
                    maxTicksLimit: 5,
                    xMaxTicksLimit: 2,
                });
                scales.x.stacked = true;
                scales.x.ticks.color = P.textSecondary;
                scales.x.ticks.autoSkip = false;
                scales.x.ticks.font = { family: CT.fonts.sans, size: 12, weight: '500' };
                scales.y.stacked = true;
                scales.y.grace = '14%';
                scales.y.ticks.color = P.textSecondary;

                const tooltipOpts = CT.buildTooltipOptions(
                    function (ctxItem) {
                        const val = Number(ctxItem.raw) || 0;
                        const labelOpts = ctxItem.chart.options.plugins.scenarioDirectDataLabels || {};
                        const rev = ctxItem.dataIndex === 0 ? labelOpts.revBase : labelOpts.revSim;
                        const pct = rev > 0 ? ((val / rev) * 100).toFixed(1) + '%' : '0.0%';
                        return ' ' + ctxItem.dataset.label + ': ' + CT.formatExactCurrency(val) + ' (' + pct + ')';
                    },
                    function (items) {
                        if (!items || !items.length) return '';
                        const idx = items[0].dataIndex;
                        const labelOpts = items[0].chart.options.plugins.scenarioDirectDataLabels || {};
                        const rev = idx === 0 ? labelOpts.revBase : labelOpts.revSim;
                        return items[0].label + ' (Net Revenue: ' + CT.formatExactCurrency(rev) + ')';
                    }
                );

                heroChart = new window.Chart(waterfallCanvas.getContext('2d'), {
                    type: 'bar',
                    data: {
                        labels: ['Baseline', 'Scenario'],
                        datasets: datasets,
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        animation: false,
                        layout: {
                            padding: { top: 28, bottom: 6, left: 4, right: 8 },
                        },
                        interaction: {
                            mode: 'index',
                            intersect: false,
                        },
                        plugins: {
                            legend: { display: false },
                            tooltip: tooltipOpts,
                            scenarioDirectDataLabels: stackLabelOpts,
                            scenarioWaterfallConnectors: { enabled: false },
                        },
                        scales: scales,
                    },
                    plugins: [CT.verticalCrosshairPlugin, directDataLabelsPlugin],
                });
                heroChart.$slMode = 'stack';
                heroChart.update('none');
                return;
            }

            // Contribution Profit Bridge (Waterfall)
            if (chartEmptyNote) {
                chartEmptyNote.hidden = series.activeSteps > 0;
            }

            const bridgeLabelOpts = {
                mode: 'bridge',
                rawValues: series.rawValues,
                isTotalFlags: series.isTotalFlags,
                p0: sim.P0,
            };
            const bridgeConnectorOpts = {
                enabled: true,
                runningEnds: series.runningEnds,
            };

            const barBgFn = function (context) {
                const idx = context.dataIndex;
                const kinds = context.chart.options.plugins.scenarioDirectDataLabels.stepKinds || [];
                const kind = kinds[idx] || 'baseline';
                if (kind === 'baseline') return CHART_COLORS.baseline;
                if (kind === 'gain') return makeVerticalGradient(context.chart, CHART_COLORS.gainTop, CHART_COLORS.gainBottom);
                if (kind === 'drag') return makeVerticalGradient(context.chart, CHART_COLORS.dragTop, CHART_COLORS.dragBottom);
                return makeVerticalGradient(context.chart, simColorSpec.top, simColorSpec.bottom);
            };
            bridgeLabelOpts.stepKinds = series.stepKinds;

            if (heroChart) {
                heroChart.data.labels = series.labels;
                heroChart.data.datasets[0].data = series.ranges;
                heroChart.data.datasets[0].backgroundColor = barBgFn;
                heroChart.data.datasets[0].hoverBackgroundColor = barBgFn;
                heroChart.options.plugins.scenarioDirectDataLabels = bridgeLabelOpts;
                heroChart.options.plugins.scenarioWaterfallConnectors = bridgeConnectorOpts;
                heroChart.update('none');
                return;
            }

            const scales = CT.buildCartesianScales({
                yFormatter: CT.formatCompactCurrency,
                maxTicksLimit: 5,
                xMaxTicksLimit: 8,
            });
            scales.x.ticks.autoSkip = false;
            scales.x.ticks.color = P.textSecondary;
            scales.x.ticks.font = { family: CT.fonts.sans, size: 11 };
            scales.y.ticks.color = P.textSecondary;
            scales.y.grace = '14%';

            const tooltipOpts = CT.buildTooltipOptions(
                function (ctxItem) {
                    const meta = ctxItem.chart.options.plugins.scenarioDirectDataLabels || { rawValues: [], isTotalFlags: [], p0: 0 };
                    const idx = ctxItem.dataIndex;
                    const val = Number(meta.rawValues[idx]) || 0;
                    const p0 = Number(meta.p0) || 0;
                    const isTotal = Boolean(meta.isTotalFlags[idx]);
                    const sign = !isTotal && val > 0 ? '+' : '';
                    const exact = sign + CT.formatExactCurrency(val);
                    if (isTotal) {
                        if (idx === meta.rawValues.length - 1 && Math.abs(p0) > 0.005) {
                            const deltaPct = ((val - p0) / Math.abs(p0)) * 100;
                            return exact + ' (' + formatSignedPercent(deltaPct, 1) + ' vs base)';
                        }
                        return exact;
                    }
                    const share = Math.abs(p0) > 0.005 ? (val / Math.abs(p0)) * 100 : 0;
                    return exact + ' (' + formatSignedPercent(share, 1) + ' of base)';
                },
                function (items) {
                    if (!items || !items.length) return '';
                    const lbl = items[0].label;
                    if (Array.isArray(lbl)) return lbl.join(' ');
                    return String(lbl || '').replace(/,/g, ' ');
                }
            );

            heroChart = new window.Chart(waterfallCanvas.getContext('2d'), {
                type: 'bar',
                data: {
                    labels: series.labels,
                    datasets: [
                        {
                            label: 'Contribution Profit Bridge',
                            data: series.ranges,
                            backgroundColor: barBgFn,
                            hoverBackgroundColor: barBgFn,
                            borderRadius: 3,
                            borderSkipped: false,
                            borderWidth: 0,
                            maxBarThickness: 76,
                            barPercentage: 0.62,
                            categoryPercentage: 0.78,
                        },
                    ],
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    animation: false,
                    layout: {
                        padding: { top: 28, bottom: 18, left: 4, right: 8 },
                    },
                    interaction: {
                        mode: 'index',
                        intersect: false,
                    },
                    plugins: {
                        legend: { display: false },
                        tooltip: tooltipOpts,
                        scenarioDirectDataLabels: bridgeLabelOpts,
                        scenarioWaterfallConnectors: bridgeConnectorOpts,
                    },
                    scales: scales,
                },
                plugins: [CT.verticalCrosshairPlugin, waterfallConnectorPlugin, directDataLabelsPlugin],
            });
            heroChart.$slMode = 'bridge';
            heroChart.update('none');
        }

        // ------------------------------------------------------------------
        // Right Rail: P&L Summary & Reconciled Decision Guardrails
        // ------------------------------------------------------------------
        function setDeltaTone(el, value) {
            if (!el) return;
            el.classList.remove('positive', 'negative', 'warning', 'neutral');
            if (Math.abs(value) < 0.05) el.classList.add('neutral');
            else if (value > 0) el.classList.add('positive');
            else el.classList.add('negative');
        }

        function renderPairCell(el, key, baseText, simText, deltaDir) {
            if (!el) return;
            const changed = prevPairSimTexts[key] !== null && prevPairSimTexts[key] !== simText;
            prevPairSimTexts[key] = simText;

            el.innerHTML = '';

            const baseSpan = document.createElement('span');
            baseSpan.className = 'sl-pair-base';
            baseSpan.textContent = baseText;
            el.appendChild(baseSpan);

            const arrowSpan = document.createElement('span');
            arrowSpan.className = 'sl-pair-arrow';
            arrowSpan.textContent = '\u2192';
            el.appendChild(arrowSpan);

            const simSpan = document.createElement('span');
            simSpan.className = 'sl-pair-sim';
            if (deltaDir > 0) {
                simSpan.classList.add('is-up');
                simSpan.textContent = simText + ' \u2191';
            } else if (deltaDir < 0) {
                simSpan.classList.add('is-down');
                simSpan.textContent = simText + ' \u2193';
            } else {
                simSpan.textContent = simText;
            }
            if (changed) {
                simSpan.classList.add('is-pulsing');
            }
            el.appendChild(simSpan);
        }

        function renderSummaryPanel(sim) {
            if (pnlSimProfit) {
                pnlSimProfit.textContent = CT.formatExactCurrency(sim.Psim);
            }
            if (pnlDeltaPill) {
                const absZero = Math.abs(sim.dProfit) < 0.005;
                const dSign = sim.dProfit > 0 ? '+' : '';
                pnlDeltaPill.textContent = absZero
                    ? '$0.00 (0.0%)'
                    : dSign + CT.formatExactCurrency(sim.dProfit) + ' (' + formatSignedPercent(sim.dProfitPct, 1) + ')';
                setDeltaTone(pnlDeltaPill, sim.dProfit);
            }

            const revDir = Math.abs(sim.Rsim - sim.R0) < 0.005 ? 0 : (sim.Rsim > sim.R0 ? 1 : -1);
            renderPairCell(
                pnlRevenuePair,
                'revenue',
                CT.formatCompactCurrency(sim.R0),
                CT.formatCompactCurrency(sim.Rsim),
                revDir
            );
            if (pnlRevenueDelta) {
                pnlRevenueDelta.textContent = formatSignedPercent(sim.dRevPct, 1);
                setDeltaTone(pnlRevenueDelta, sim.dRevPct);
            }

            const profDir = Math.abs(sim.dProfit) < 0.005 ? 0 : (sim.dProfit > 0 ? 1 : -1);
            renderPairCell(
                pnlProfitPair,
                'profit',
                CT.formatCompactCurrency(sim.P0),
                CT.formatCompactCurrency(sim.Psim),
                profDir
            );
            if (pnlProfitDelta) {
                pnlProfitDelta.textContent = formatSignedPercent(sim.dProfitPct, 1);
                setDeltaTone(pnlProfitDelta, sim.dProfitPct);
            }

            const marginDir = Math.abs(sim.deltaPp) < 0.05 ? 0 : (sim.deltaPp > 0 ? 1 : -1);
            renderPairCell(
                pnlMarginPair,
                'margin',
                sim.baseMarginPct1.toFixed(1) + '%',
                sim.simMarginPct1.toFixed(1) + '%',
                marginDir
            );
            if (pnlMarginDelta) {
                pnlMarginDelta.textContent = formatSignedPp(sim.deltaPp);
                setDeltaTone(pnlMarginDelta, sim.deltaPp);
            }
        }

        function renderGuardrails(sim) {
            if (!guardrailsList) return;
            const vals = sim.vals;
            guardrailsList.innerHTML = '';
            const plainTexts = [];

            if (!hasAnyNonZeroLever(vals)) {
                const msg = 'Adjust any lever or choose a preset above to model P&L trade-offs.';
                guardrailsList.appendChild(createGuardrailNode('is-neutral', '', [msg]));
                lastGuardrailTexts = [msg];
                return;
            }

            const cogsChanged = Math.abs(vals.cogs) > 0.001;
            const domChanged = sim.ship.hasDom && Math.abs(vals.domShipping) > 0.001;
            const intlChanged = sim.ship.hasIntl && Math.abs(vals.intlShipping) > 0.001;
            const unitCostChanged = cogsChanged || domChanged || intlChanged;

            // 1. Reconciled Break-Even Volume (when price !== 0 or unit margin changes)
            if (Math.abs(vals.price) > 0.001 || unitCostChanged) {
                if (sim.R0 <= 0) {
                    const msg = 'No baseline revenue in this scope \u2014 break-even volume is undefined.';
                    guardrailsList.appendChild(createGuardrailNode('is-neutral', 'Break-Even', [msg]));
                    plainTexts.push('Break-Even: ' + msg);
                } else if (sim.M0 <= 0) {
                    const msg = 'Baseline Contribution Margin is non-positive \u2014 volume changes cannot restore a profitable baseline.';
                    guardrailsList.appendChild(createGuardrailNode('is-negative', 'Break-Even', [msg]));
                    plainTexts.push('Break-Even: ' + msg);
                } else {
                    const costRatioNew = (sim.C0 * (1 + sim.c) + sim.Sd0 * (1 + sim.sd) + sim.Si0 * (1 + sim.si)) / sim.R0;
                    const mNew = (1 + sim.p) - costRatioNew;

                    if (!Number.isFinite(mNew) || mNew <= 0) {
                        const msg = 'Discount/cost exceeds unit margin \u2014 impossible to break even on volume.';
                        guardrailsList.appendChild(createGuardrailNode('is-negative', 'Break-Even', [msg]));
                        plainTexts.push('Break-Even: ' + msg);
                    } else {
                        const vBE = ((sim.M0 / mNew) - 1) * 100;
                        const roundedVbe = roundTo(vBE, 1);

                        if (!Number.isFinite(vBE) || !Number.isFinite(roundedVbe) || roundedVbe <= -100) {
                            const msg = 'Break-even volume is outside the valid range for this baseline.';
                            guardrailsList.appendChild(createGuardrailNode('is-negative', 'Break-Even', [msg]));
                            plainTexts.push('Break-Even: ' + msg);
                        } else if (sim.p < 0) {
                            const xStr = Math.abs(roundTo(vals.price, 1)) + '%';
                            if (roundedVbe >= 0) {
                                const yAbs = Math.abs(roundedVbe).toFixed(1) + '%';
                                const btnLabel = 'Apply Break-Even (+' + yAbs + ')';
                                guardrailsList.appendChild(
                                    createGuardrailNode('is-warning', 'Break-Even', [
                                        'At -' + xStr + ' discount, you need ',
                                        { strong: '+' + yAbs },
                                        ' more volume to break even.',
                                    ], {
                                        label: btnLabel,
                                        onClick: function () {
                                            setAutoElasticity(false);
                                            setPresetActive(null);
                                            setLeverValue('volume', roundedVbe);
                                            recalculate();
                                        },
                                    })
                                );
                                plainTexts.push('Break-Even: At -' + xStr + ' discount, you need +' + yAbs + ' more volume to break even.');
                            } else {
                                const yAbs = Math.abs(roundedVbe).toFixed(1) + '%';
                                const btnLabel = 'Apply Break-Even (-' + yAbs + ')';
                                guardrailsList.appendChild(
                                    createGuardrailNode('is-positive', 'Break-Even', [
                                        'At -' + xStr + ' discount with lower costs, volume can drop up to ',
                                        { strong: yAbs },
                                        '.',
                                    ], {
                                        label: btnLabel,
                                        onClick: function () {
                                            setAutoElasticity(false);
                                            setPresetActive(null);
                                            setLeverValue('volume', roundedVbe);
                                            recalculate();
                                        },
                                    })
                                );
                                plainTexts.push('Break-Even: At -' + xStr + ' discount with lower costs, volume can drop up to ' + yAbs + '.');
                            }
                        } else if (sim.p > 0) {
                            const xStr = roundTo(vals.price, 1) + '%';
                            const yAbs = Math.abs(roundedVbe).toFixed(1) + '%';
                            if (roundedVbe <= 0) {
                                const btnLabel = 'Apply Break-Even (-' + yAbs + ')';
                                guardrailsList.appendChild(
                                    createGuardrailNode('is-positive', 'Break-Even', [
                                        'At +' + xStr + ' price, volume can drop up to ',
                                        { strong: yAbs },
                                        ' before losing profit.',
                                    ], {
                                        label: btnLabel,
                                        onClick: function () {
                                            setAutoElasticity(false);
                                            setPresetActive(null);
                                            setLeverValue('volume', roundedVbe);
                                            recalculate();
                                        },
                                    })
                                );
                                plainTexts.push('Break-Even: At +' + xStr + ' price, volume can drop up to ' + yAbs + ' before losing profit.');
                            } else {
                                const btnLabel = 'Apply Break-Even (+' + yAbs + ')';
                                guardrailsList.appendChild(
                                    createGuardrailNode('is-warning', 'Break-Even', [
                                        'At +' + xStr + ' price with higher costs, you need ',
                                        { strong: '+' + yAbs },
                                        ' more volume to break even.',
                                    ], {
                                        label: btnLabel,
                                        onClick: function () {
                                            setAutoElasticity(false);
                                            setPresetActive(null);
                                            setLeverValue('volume', roundedVbe);
                                            recalculate();
                                        },
                                    })
                                );
                                plainTexts.push('Break-Even: At +' + xStr + ' price with higher costs, you need +' + yAbs + ' more volume to break even.');
                            }
                        } else if (Math.abs(roundedVbe) >= 0.1) {
                            const yAbs = Math.abs(roundedVbe).toFixed(1) + '%';
                            if (roundedVbe > 0) {
                                guardrailsList.appendChild(
                                    createGuardrailNode('is-warning', 'Break-Even', [
                                        'Higher unit costs require ',
                                        { strong: '+' + yAbs },
                                        ' more volume to break even.',
                                    ], {
                                        label: 'Apply Break-Even (+' + yAbs + ')',
                                        onClick: function () {
                                            setAutoElasticity(false);
                                            setPresetActive(null);
                                            setLeverValue('volume', roundedVbe);
                                            recalculate();
                                        },
                                    })
                                );
                                plainTexts.push('Break-Even: Higher unit costs require +' + yAbs + ' more volume to break even.');
                            } else {
                                guardrailsList.appendChild(
                                    createGuardrailNode('is-positive', 'Break-Even', [
                                        'Lower unit costs let volume drop up to ',
                                        { strong: yAbs },
                                        ' before losing profit.',
                                    ], {
                                        label: 'Apply Break-Even (-' + yAbs + ')',
                                        onClick: function () {
                                            setAutoElasticity(false);
                                            setPresetActive(null);
                                            setLeverValue('volume', roundedVbe);
                                            recalculate();
                                        },
                                    })
                                );
                                plainTexts.push('Break-Even: Lower unit costs let volume drop up to ' + yAbs + ' before losing profit.');
                            }
                        }
                    }
                }
            }

            // 2. Reconciled Cost Pass-Through (only when net dCost0 > 0.005)
            const dCost0 = sim.C0 * sim.c + sim.Sd0 * sim.sd + sim.Si0 * sim.si;
            if (dCost0 > 0.005 && sim.R0 > 0) {
                const pPass = roundTo((dCost0 / sim.R0) * 100, 1);
                const shipChanged = domChanged || intlChanged;
                let costChangeLabel = 'cost increase';
                if (cogsChanged && shipChanged) {
                    costChangeLabel = 'COGS & carrier cost increase';
                } else if (cogsChanged) {
                    costChangeLabel = 'COGS increase';
                } else if (domChanged && intlChanged) {
                    costChangeLabel = 'net carrier cost increase';
                } else if (domChanged) {
                    costChangeLabel = 'domestic carrier cost increase';
                } else if (intlChanged) {
                    costChangeLabel = 'international carrier cost increase';
                }

                const passStr = '+' + pPass.toFixed(1) + '%';
                guardrailsList.appendChild(
                    createGuardrailNode('is-warning', 'Pass-Through', [
                        'To offset ' + costChangeLabel + ', raise prices by ',
                        { strong: passStr },
                        '.',
                    ], {
                        label: 'Apply Pass-Through (' + passStr + ')',
                        onClick: function () {
                            setPresetActive(null);
                            const appliedPrice = setLeverValue('price', pPass);
                            if (autoElasticityOn) {
                                setLeverValue('volume', roundTo(ELASTICITY * appliedPrice, 1));
                            }
                            recalculate();
                        },
                    })
                );
                plainTexts.push('Pass-Through: To offset ' + costChangeLabel + ', raise prices by ' + passStr + '.');
            }

            // 3. Repeat Lift / Recovery Guardrail
            if (!sim.hasCostBasis && (vals.recovery > 0 || vals.repeat > 0)) {
                const msg = 'Recovery and repeat lifts require a non-zero baseline revenue to estimate unit costs.';
                guardrailsList.appendChild(createGuardrailNode('is-neutral', 'Cost Basis', [msg]));
                plainTexts.push('Cost Basis: ' + msg);
            } else if (vals.repeat > 0 && sim.hasCostBasis) {
                const xStr = formatSignedSliderVal(vals.repeat);
                const yStr = CT.formatExactCurrency(sim.Rrep);
                guardrailsList.appendChild(
                    createGuardrailNode('is-positive', 'Repeat Lift', [
                        'Converting ' + xStr + ' of first-time buyers adds ',
                        { strong: yStr },
                        ' in revenue with $0 extra ad spend.',
                    ])
                );
                plainTexts.push('Repeat Lift: Converting ' + xStr + ' of first-time buyers adds ' + yStr + ' in revenue with $0 extra ad spend.');
            }

            // Fallback when only volume or checkout recovery is adjusted
            if (plainTexts.length === 0) {
                const sign = sim.dProfit > 0 ? '+' : '';
                const tone = sim.dProfit >= 0 ? 'is-positive' : 'is-negative';
                const dStr = sign + CT.formatExactCurrency(sim.dProfit);
                guardrailsList.appendChild(
                    createGuardrailNode(tone, 'Impact', [
                        'Net Contribution Profit impact: ',
                        { strong: dStr },
                        ' (' + formatSignedPercent(sim.dProfitPct, 1) + ').',
                    ])
                );
                plainTexts.push('Impact: Net Contribution Profit impact: ' + dStr + ' (' + formatSignedPercent(sim.dProfitPct, 1) + ').');
            }

            lastGuardrailTexts = plainTexts;
        }

        // ------------------------------------------------------------------
        // Save & Compare Scenarios (localStorage, up to 3 slots)
        // ------------------------------------------------------------------
        function updateSaveButtonState() {
            const count = savedScenarios.length;
            if (saveScenarioLabel) {
                saveScenarioLabel.textContent = 'Save Scenario (' + count + '/' + MAX_SAVED + ')';
            }
            if (saveScenarioBtn) {
                saveScenarioBtn.disabled = count >= MAX_SAVED;
            }
        }

        function loadSavedScenarioIntoSimulator(item) {
            if (!item || !item.assumptions) return;
            const a = item.assumptions;

            setAutoElasticity(false);
            resetAllSliderBounds();
            applySliderValues({
                price: Number(a.price) || 0,
                volume: Number(a.volume) || 0,
                cogs: Number(a.cogs) || 0,
                domShipping: Number(a.dom_shipping) || 0,
                intlShipping: Number(a.intl_shipping) || 0,
                recovery: Number(a.recovery) || 0,
                repeat: Number(a.repeat) || 0,
            });
            setPresetActive(null);

            const targetScope = item.scope || activeBaseline.active_scope;
            const targetPeriod = item.period || activeBaseline.active_period;

            if (targetScope !== activeBaseline.active_scope || targetPeriod !== activeBaseline.active_period) {
                if (scopeSelect) scopeSelect.value = targetScope;
                if (periodSelect) periodSelect.value = targetPeriod;
                loadBaseline(targetScope, targetPeriod);
            } else {
                recalculate();
            }
        }

        function renderSavedScenarios() {
            updateSaveButtonState();
            if (!savedScenariosSection || !savedScenariosBody) return;

            if (savedScenarios.length === 0) {
                savedScenariosSection.hidden = true;
                savedScenariosBody.innerHTML = '';
                return;
            }

            savedScenariosSection.hidden = false;
            if (savedScenariosCount) {
                savedScenariosCount.textContent = savedScenarios.length + ' / ' + MAX_SAVED + ' saved';
            }

            let bestPositiveProfitDelta = -Infinity;
            let bestMargin = -Infinity;
            const distinctProfitDeltas = new Set();
            const distinctMargins = new Set();

            const activeBaseR0 = Number(activeBaseline.revenue) || 0;
            const activeBaseC0 = Number(activeBaseline.cogs) || 0;
            const activeShip = readShippingSplit(activeBaseline);
            const activeBaseS0 = (activeShip.hasDom ? activeShip.domTotal : 0) + (activeShip.hasIntl ? activeShip.intlTotal : 0);
            const activeBaseMarginPct1 = activeBaseR0 > 0 ? roundTo(((activeBaseR0 - activeBaseC0 - activeBaseS0) / activeBaseR0) * 100, 1) : 0;

            function isMarginEligibleForHighlight(s) {
                const dp = Number(s.profit_delta) || 0;
                const dpp = Number(s.profit_delta_pct) || 0;
                // Never highlight a losing/flat profit scenario as winning
                if (dp <= 0.005 || dpp < 0) return false;
                const md = readSavedMarginDelta(s);
                if (md !== null) return md > 0.05;
                const cm = readSavedContributionMarginPct(s);
                if (
                    activeBaseR0 > 0 &&
                    (s.scope || '') === (activeBaseline.active_scope || '') &&
                    (s.period || '') === (activeBaseline.active_period || '')
                ) {
                    return cm > activeBaseMarginPct1 + 0.05;
                }
                return cm > 0;
            }

            savedScenarios.forEach(function (s) {
                const dp = Number(s.profit_delta) || 0;
                const dpp = Number(s.profit_delta_pct) || 0;
                const cm = readSavedContributionMarginPct(s);
                distinctProfitDeltas.add(roundTo(dp, 2));
                distinctMargins.add(roundTo(cm, 1));
                if (dp > 0.005 && dpp >= 0 && dp > bestPositiveProfitDelta) {
                    bestPositiveProfitDelta = dp;
                }
                if (isMarginEligibleForHighlight(s) && cm > bestMargin) {
                    bestMargin = cm;
                }
            });

            const highlightBestProfit =
                savedScenarios.length > 1 &&
                distinctProfitDeltas.size > 1 &&
                bestPositiveProfitDelta > 0.005;
            const highlightBestMargin =
                savedScenarios.length > 1 &&
                distinctMargins.size > 1 &&
                bestMargin > -Infinity;

            savedScenariosBody.innerHTML = '';

            savedScenarios.forEach(function (item, index) {
                const tr = document.createElement('tr');
                tr.className = 'sl-saved-row';
                if (lastSavedId && item.id === lastSavedId) {
                    tr.classList.add('is-newly-saved');
                }
                tr.title = 'Click to load this scenario into the simulator';

                // Name (inline editable)
                const tdName = document.createElement('td');
                const nameInput = document.createElement('input');
                nameInput.type = 'text';
                nameInput.className = 'sl-saved-name-input';
                nameInput.value = item.name || ('Scenario ' + (index + 1));
                nameInput.maxLength = 60;
                nameInput.setAttribute('aria-label', 'Rename saved scenario ' + (index + 1));
                nameInput.addEventListener('click', function (e) { e.stopPropagation(); });
                nameInput.addEventListener('change', function () {
                    const cleaned = nameInput.value.trim() || ('Scenario ' + (index + 1));
                    nameInput.value = cleaned;
                    savedScenarios[index].name = cleaned;
                    persistSavedScenarios(savedScenarios);
                });
                tdName.appendChild(nameInput);
                tr.appendChild(tdName);

                // Scope & Period
                const tdScope = document.createElement('td');
                tdScope.textContent = (item.scope_label || item.scope || 'All Store') + ' \u00B7 ' + (item.period_label || item.period || 'Last 12 Months');
                tr.appendChild(tdScope);

                // Key Levers
                const tdLevers = document.createElement('td');
                tdLevers.className = 'sl-saved-levers';
                tdLevers.textContent = buildKeyLeversSummary(item.assumptions);
                tr.appendChild(tdLevers);

                // Net Revenue
                const tdRev = document.createElement('td');
                tdRev.className = 'num';
                tdRev.textContent = formatCompactCurrencyFixed(item.revenue, CT, 1);
                tr.appendChild(tdRev);

                // Contribution Profit (highlight green ONLY when strictly positive delta wins)
                const tdProfit = document.createElement('td');
                tdProfit.className = 'num';
                const cp = readSavedContributionProfit(item);
                const dp = Number(item.profit_delta) || 0;
                const dpp = Number(item.profit_delta_pct) || 0;
                if (highlightBestProfit && dp > 0.005 && dpp >= 0 && Math.abs(dp - bestPositiveProfitDelta) < 0.01) {
                    tdProfit.classList.add('is-best');
                }
                tdProfit.textContent = CT.formatExactCurrency(cp);
                tr.appendChild(tdProfit);

                // Contribution Margin (highlight green ONLY when positive-delta row improves margin over baseline)
                const tdMargin = document.createElement('td');
                tdMargin.className = 'num';
                const cm = readSavedContributionMarginPct(item);
                if (highlightBestMargin && isMarginEligibleForHighlight(item) && Math.abs(cm - bestMargin) < 0.05) {
                    tdMargin.classList.add('is-best');
                }
                tdMargin.textContent = cm.toFixed(1) + '%';
                tr.appendChild(tdMargin);

                // Profit Delta (always signed properly with fixed 1-decimal compact currency)
                const tdDelta = document.createElement('td');
                tdDelta.className = 'num';
                if (dp > 0.005) tdDelta.classList.add('is-positive');
                else if (dp < -0.005) tdDelta.classList.add('is-negative');
                tdDelta.textContent = Math.abs(dp) < 0.005
                    ? '$0.00 (0.0%)'
                    : formatSignedCompactCurrencyFixed(dp, CT, 1) + ' (' + formatSignedPercent(dpp, 1) + ')';
                tr.appendChild(tdDelta);

                // Delete Button
                const tdDel = document.createElement('td');
                tdDel.className = 'sl-saved-action-col';
                const delBtn = document.createElement('button');
                delBtn.type = 'button';
                delBtn.className = 'sl-saved-delete';
                delBtn.setAttribute('aria-label', 'Delete ' + (item.name || 'scenario'));
                delBtn.textContent = '\u00D7';
                delBtn.addEventListener('click', function (e) {
                    e.stopPropagation();
                    savedScenarios.splice(index, 1);
                    persistSavedScenarios(savedScenarios);
                    renderSavedScenarios();
                });
                tdDel.appendChild(delBtn);
                tr.appendChild(tdDel);

                tr.addEventListener('click', function (e) {
                    if (e.target.closest && (e.target.closest('.sl-saved-name-input') || e.target.closest('.sl-saved-delete'))) {
                        return;
                    }
                    loadSavedScenarioIntoSimulator(item);
                });

                savedScenariosBody.appendChild(tr);
            });

            if (lastSavedId) {
                const insertedId = lastSavedId;
                window.setTimeout(function () {
                    if (lastSavedId === insertedId) lastSavedId = null;
                }, 1900);
            }
        }

        // ------------------------------------------------------------------
        // Reconciled Option A Export Payload (.xlsx & .pdf)
        // ------------------------------------------------------------------
        function getActiveScenarioName() {
            if (activePresetKey && PRESETS[activePresetKey]) {
                return PRESETS[activePresetKey].label;
            }
            return hasAnyNonZeroLever(getSliderValues()) ? 'Custom Scenario' : 'Baseline Scenario';
        }

        function buildExportPayload() {
            const sim = lastSimulation;
            if (!sim) return null;

            const scopeLabel = activeBaseline.active_scope_label || activeBaseline.active_scope || 'All Store';
            const periodLabel = activeBaseline.active_period_label || activeBaseline.active_period || 'Last 12 Months';
            const assumptions = buildAssumptionsPayload(sim.vals, sim.ship);

            return {
                scenario_name: getActiveScenarioName(),
                scope_label: scopeLabel,
                period_label: periodLabel,
                assumptions: assumptions,
                baseline: {
                    revenue: roundTo(sim.R0, 2),
                    cogs: roundTo(sim.C0, 2),
                    domestic_shipping: roundTo(sim.Sd0, 2),
                    international_shipping: roundTo(sim.Si0, 2),
                    shipping: roundTo(sim.S0, 2),
                    contribution_profit: roundTo(sim.P0, 2),
                    contribution_margin_pct: sim.baseMarginPct1,
                },
                simulated: {
                    revenue: roundTo(sim.Rsim, 2),
                    cogs: roundTo(sim.Csim, 2),
                    domestic_shipping: roundTo(sim.SdSim, 2),
                    international_shipping: roundTo(sim.SiSim, 2),
                    shipping: roundTo(sim.Ssim, 2),
                    contribution_profit: roundTo(sim.Psim, 2),
                    contribution_margin_pct: sim.simMarginPct1,
                },
                guardrails: lastGuardrailTexts.slice(),
                waterfall_steps: lastWaterfallSteps.slice(),
                saved_scenarios: savedScenarios.map(function (item) {
                    return {
                        name: item.name,
                        scope_label: item.scope_label,
                        period_label: item.period_label,
                        revenue: roundTo(Number(item.revenue) || 0, 2),
                        contribution_profit: roundTo(readSavedContributionProfit(item), 2),
                        contribution_margin_pct: roundTo(readSavedContributionMarginPct(item), 1),
                        profit_delta: roundTo(Number(item.profit_delta) || 0, 2),
                        profit_delta_pct: roundTo(Number(item.profit_delta_pct) || 0, 1),
                        assumptions: item.assumptions,
                    };
                }),
            };
        }

        // ------------------------------------------------------------------
        // Main Recalculation Pipeline
        // ------------------------------------------------------------------
        function recalculate() {
            const vals = getSliderValues();
            LEVER_KEYS.forEach(function (key) {
                updateSliderVisual(key, vals[key]);
            });
            syncPresetAndCustomBadge(vals);
            const sim = computeSimulation(activeBaseline, vals);
            lastSimulation = sim;
            renderHeroChart(sim);
            renderSummaryPanel(sim);
            renderGuardrails(sim);
        }

        // ------------------------------------------------------------------
        // Baseline Fetching with Map Cache & AbortController Race Guard
        // ------------------------------------------------------------------
        function setLoading(isLoading) {
            root.classList.toggle('is-loading', Boolean(isLoading));
        }

        function updateLocationQuery(scope, period) {
            if (!window.history || typeof window.history.replaceState !== 'function') return;
            const search = new URLSearchParams();
            search.set('scope', scope);
            search.set('period', period);
            window.history.replaceState(null, '', labUrl + '?' + search.toString());
        }

        function loadBaseline(scope, period) {
            const key = makeCacheKey(scope, period);
            updateLocationQuery(scope, period);

            if (baselineCache.has(key)) {
                if (activeAbortController) {
                    activeAbortController.abort();
                    activeAbortController = null;
                }
                setLoading(false);
                activeBaseline = baselineCache.get(key);
                syncBaselineUI(activeBaseline);
                recalculate();
                return;
            }

            if (activeAbortController) {
                activeAbortController.abort();
            }
            const controller = new AbortController();
            activeAbortController = controller;
            const reqId = ++activeRequestId;
            setLoading(true);

            const url = new URL(baselineUrl, window.location.origin);
            url.searchParams.set('scope', scope);
            url.searchParams.set('period', period);

            fetch(url.toString(), {
                headers: { 'X-Requested-With': 'XMLHttpRequest' },
                signal: controller.signal,
            })
                .then(function (resp) {
                    if (!resp.ok) throw new Error('Failed to load baseline');
                    return resp.json();
                })
                .then(function (data) {
                    if (reqId !== activeRequestId) return;
                    const resolvedKey = makeCacheKey(data.active_scope || scope, data.active_period || period);
                    baselineCache.set(resolvedKey, data);
                    baselineCache.set(key, data);
                    activeBaseline = data;
                    syncBaselineUI(activeBaseline);
                    recalculate();
                })
                .catch(function (err) {
                    if (err && err.name === 'AbortError') return;
                    syncBaselineUI(activeBaseline);
                })
                .finally(function () {
                    if (reqId === activeRequestId) {
                        activeAbortController = null;
                        setLoading(false);
                    }
                });
        }

        // ------------------------------------------------------------------
        // Event Wiring: Inline-Editable Slider Bounds
        // ------------------------------------------------------------------
        function applyEditedBound(key, side, rawValue) {
            const slider = sliders[key];
            const cfg = SLIDER_CONFIG[key];
            if (!slider || !cfg) return;

            const parsed = Number(rawValue);
            if (!Number.isFinite(parsed)) return;

            const currentMin = parseFloat(slider.min);
            const currentMax = parseFloat(slider.max);
            const safeVal = clamp(parsed, cfg.hardMin, cfg.hardMax);

            let nextMin = currentMin;
            let nextMax = currentMax;

            if (side === 'min') {
                nextMin = Math.min(safeVal, currentMax - 1);
                if (nextMin < cfg.hardMin) nextMin = cfg.hardMin;
            } else {
                nextMax = Math.max(safeVal, currentMin + 1);
                if (nextMax > cfg.hardMax) nextMax = cfg.hardMax;
            }

            if (nextMin >= nextMax) return;

            slider.min = String(nextMin);
            slider.max = String(nextMax);
            if ((!Number.isInteger(nextMin) || !Number.isInteger(nextMax)) && parseFloat(slider.step) > 0.1) {
                slider.step = '0.1';
            }

            const currentVal = parseFloat(slider.value) || 0;
            const clampedVal = clamp(currentVal, nextMin, nextMax);
            if (Math.abs(clampedVal - currentVal) > 0.0001) {
                slider.value = String(clampedVal);
                if (key === 'price' && autoElasticityOn) {
                    setLeverValue('volume', roundTo(ELASTICITY * clampedVal, 1));
                }
                if (activePresetKey) setPresetActive(null);
            }

            recalculate();
        }

        function openBoundEditor(labelEl) {
            if (!labelEl || labelEl.hidden) return;
            const key = labelEl.getAttribute('data-bound-key');
            const side = labelEl.getAttribute('data-bound-side');
            const slider = sliders[key];
            const cfg = SLIDER_CONFIG[key];
            if (!slider || !cfg || (side !== 'min' && side !== 'max')) return;

            const currentBound = side === 'min' ? parseFloat(slider.min) : parseFloat(slider.max);
            const editor = document.createElement('input');
            editor.type = 'number';
            editor.className = 'sl-bound-input';
            editor.setAttribute('data-bound-side', side);
            editor.min = String(cfg.hardMin);
            editor.max = String(cfg.hardMax);
            editor.step = 'any';
            editor.value = formatInputNumber(currentBound);
            editor.setAttribute(
                'aria-label',
                (side === 'min' ? 'Minimum' : 'Maximum') + ' bound value'
            );

            let finished = false;
            function close(commit, restoreFocus) {
                if (finished) return;
                finished = true;
                const rawVal = editor.value.trim();
                labelEl.hidden = false;
                if (editor.parentNode) {
                    editor.parentNode.removeChild(editor);
                }
                if (commit && rawVal !== '') {
                    applyEditedBound(key, side, rawVal);
                } else {
                    const val = parseFloat(slider.value) || 0;
                    updateSliderVisual(key, val);
                }
                if (restoreFocus) {
                    labelEl.focus();
                }
            }

            editor.addEventListener('keydown', function (e) {
                if (e.key === 'Enter') {
                    e.preventDefault();
                    e.stopPropagation();
                    close(true, true);
                } else if (e.key === 'Escape') {
                    e.preventDefault();
                    e.stopPropagation();
                    close(false, true);
                }
            });

            editor.addEventListener('blur', function () {
                close(true, false);
            });

            labelEl.hidden = true;
            if (labelEl.parentNode) {
                labelEl.parentNode.insertBefore(editor, labelEl.nextSibling);
            }
            editor.focus();
            editor.select();
        }

        document.querySelectorAll('.sl-bound-min[data-bound-key], .sl-bound-max[data-bound-key]').forEach(function (labelEl) {
            labelEl.addEventListener('click', function (e) {
                e.preventDefault();
                e.stopPropagation();
                openBoundEditor(labelEl);
            });
            labelEl.addEventListener('keydown', function (e) {
                if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    e.stopPropagation();
                    openBoundEditor(labelEl);
                }
            });
        });

        // ------------------------------------------------------------------
        // Event Wiring: Sliders & Inline Numeric Inputs
        // ------------------------------------------------------------------
        LEVER_KEYS.forEach(function (key) {
            const slider = sliders[key];
            const input = inputs[key];

            if (slider) {
                slider.addEventListener('input', function () {
                    if (key === 'volume' && autoElasticityOn) {
                        setAutoElasticity(false);
                    }
                    if (key === 'price' && autoElasticityOn) {
                        const priceVal = parseFloat(slider.value) || 0;
                        setLeverValue('volume', roundTo(ELASTICITY * priceVal, 1));
                    }
                    if (activePresetKey) setPresetActive(null);
                    recalculate();
                });
            }

            if (input) {
                input.addEventListener('input', function () {
                    syncInlineInputWidth(input);
                    const raw = input.value.trim();
                    if (raw === '' || raw === '-' || raw === '+') return;
                    const num = Number(raw);
                    if (!Number.isFinite(num)) return;

                    if (key === 'volume' && autoElasticityOn) {
                        setAutoElasticity(false);
                    }

                    const clamped = ensureSliderBoundsForValue(key, num);
                    if (slider) slider.value = String(clamped);

                    if (key === 'price' && autoElasticityOn) {
                        setLeverValue('volume', roundTo(ELASTICITY * clamped, 1));
                    }
                    if (activePresetKey) setPresetActive(null);
                    recalculate();
                });

                input.addEventListener('change', function () {
                    const raw = input.value.trim();
                    const parsed = raw === '' ? 0 : Number(raw);
                    const safeVal = Number.isFinite(parsed) ? parsed : 0;
                    const clamped = setLeverValue(key, safeVal);
                    if (key === 'volume' && autoElasticityOn) {
                        setAutoElasticity(false);
                    }
                    if (key === 'price' && autoElasticityOn) {
                        setLeverValue('volume', roundTo(ELASTICITY * clamped, 1));
                    }
                    input.value = formatInputNumber(clamped);
                    syncInlineInputWidth(input);
                    recalculate();
                });

                input.addEventListener('blur', function () {
                    const currentVal = parseFloat(slider ? slider.value : '0') || 0;
                    input.value = formatInputNumber(currentVal);
                    updateSliderVisual(key, currentVal);
                });

                input.addEventListener('focus', function () {
                    input.select();
                });
            }
        });

        if (autoElasticityToggle) {
            autoElasticityToggle.addEventListener('click', function () {
                const next = !autoElasticityOn;
                setAutoElasticity(next);
                if (next) {
                    const priceVal = parseFloat(sliders.price ? sliders.price.value : '0') || 0;
                    setLeverValue('volume', roundTo(ELASTICITY * priceVal, 1));
                    if (activePresetKey) setPresetActive(null);
                    recalculate();
                }
            });
        }

        // Scope & Period Selectors
        if (scopeSelect) {
            scopeSelect.addEventListener('change', function () {
                const nextScope = scopeSelect.value || 'all';
                const nextPeriod = periodSelect ? periodSelect.value : activeBaseline.active_period;
                loadBaseline(nextScope, nextPeriod);
            });
        }

        if (periodSelect) {
            periodSelect.addEventListener('change', function () {
                const nextScope = scopeSelect ? scopeSelect.value : activeBaseline.active_scope;
                const nextPeriod = periodSelect.value || '12m';
                loadBaseline(nextScope, nextPeriod);
            });
        }

        // Presets
        presetButtons.forEach(function (btn) {
            btn.addEventListener('click', function () {
                const key = btn.getAttribute('data-preset');
                const preset = PRESETS[key];
                if (!preset) return;

                setAutoElasticity(false);
                resetAllSliderBounds();
                applySliderValues({
                    price: preset.price,
                    volume: preset.volume,
                    cogs: preset.cogs,
                    domShipping: preset.domShipping,
                    intlShipping: preset.intlShipping,
                    recovery: preset.recovery,
                    repeat: preset.repeat,
                });
                setPresetActive(key);

                if (preset.scope && preset.scope !== activeBaseline.active_scope) {
                    if (scopeSelect) scopeSelect.value = preset.scope;
                    loadBaseline(preset.scope, activeBaseline.active_period);
                } else {
                    recalculate();
                }
            });
        });

        // Chart View Switcher (Profit Bridge | Margin Stack)
        chartViewButtons.forEach(function (btn) {
            btn.addEventListener('click', function () {
                const mode = btn.getAttribute('data-chart-view');
                if (mode !== 'bridge' && mode !== 'stack') return;
                if (mode === activeChartView) return;
                activeChartView = mode;
                chartViewButtons.forEach(function (b) {
                    const isActive = b.getAttribute('data-chart-view') === mode;
                    b.classList.toggle('is-active', isActive);
                    b.setAttribute('aria-selected', String(isActive));
                });
                if (lastSimulation) renderHeroChart(lastSimulation);
            });
        });

        // Save Scenario with Toast, Button Confirmation & Row Highlight
        if (saveScenarioBtn) {
            const defaultIcon = saveScenarioBtn.querySelector('i');
            saveScenarioBtn.addEventListener('click', function () {
                if (!lastSimulation || savedScenarios.length >= MAX_SAVED) return;
                const sim = lastSimulation;
                const scopeLabel = activeBaseline.active_scope_label || activeBaseline.active_scope || 'All Store';
                const periodLabel = activeBaseline.active_period_label || activeBaseline.active_period || 'Last 12 Months';
                const defaultName = activePresetKey && PRESETS[activePresetKey]
                    ? PRESETS[activePresetKey].label
                    : ('Scenario ' + (savedScenarios.length + 1));

                const newId = String(Date.now()) + '-' + Math.random().toString(36).slice(2, 7);
                savedScenarios.push({
                    id: newId,
                    name: defaultName,
                    scope: activeBaseline.active_scope || 'all',
                    scope_label: scopeLabel,
                    period: activeBaseline.active_period || '12m',
                    period_label: periodLabel,
                    assumptions: buildAssumptionsPayload(sim.vals, sim.ship),
                    revenue: roundTo(sim.Rsim, 2),
                    contribution_profit: roundTo(sim.Psim, 2),
                    contribution_margin_pct: sim.simMarginPct1,
                    margin_delta: sim.deltaPp,
                    profit_delta: roundTo(sim.dProfit, 2),
                    profit_delta_pct: roundTo(sim.dProfitPct, 1),
                    saved_at: new Date().toISOString(),
                });
                lastSavedId = newId;
                persistSavedScenarios(savedScenarios);
                renderSavedScenarios();

                // Brief button confirmation state (1.2s)
                if (saveConfirmTimer) window.clearTimeout(saveConfirmTimer);
                saveScenarioBtn.classList.add('is-saved');
                if (defaultIcon) defaultIcon.className = 'fa-solid fa-check';
                if (saveScenarioLabel) saveScenarioLabel.textContent = '\u2713 Saved';
                saveConfirmTimer = window.setTimeout(function () {
                    saveScenarioBtn.classList.remove('is-saved');
                    if (defaultIcon) defaultIcon.className = 'fa-solid fa-plus';
                    updateSaveButtonState();
                }, 1200);

                // Sleek bottom-right toast with clickable Compare scroll action
                showToast("Saved '" + defaultName + "'", {
                    variant: 'is-positive',
                    actionLabel: 'Compare \u2193',
                    duration: 3500,
                    onAction: function () {
                        if (savedScenariosSection) {
                            savedScenariosSection.scrollIntoView({ behavior: 'smooth', block: 'start' });
                        }
                    },
                });
            });
        }

        // Clear All Saved Scenarios
        if (clearAllScenariosBtn) {
            clearAllScenariosBtn.addEventListener('click', function () {
                if (savedScenarios.length === 0) return;
                savedScenarios = [];
                lastSavedId = null;
                try {
                    window.localStorage.removeItem(STORAGE_KEY);
                } catch (_err) {
                    // Ignore storage errors gracefully
                }
                renderSavedScenarios();
                showToast('Cleared all saved scenarios', { duration: 2800 });
            });
        }

        // Reset Scenario
        if (resetBtn) {
            resetBtn.addEventListener('click', function () {
                setAutoElasticity(false);
                resetAllSliderBounds();
                applySliderValues({
                    price: 0,
                    volume: 0,
                    cogs: 0,
                    domShipping: 0,
                    intlShipping: 0,
                    recovery: 0,
                    repeat: 0,
                });
                setPresetActive(null);
                recalculate();
            });
        }

        // Shared Blob Download Helper
        function triggerBlobDownload(blob, filename) {
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.style.display = 'none';
            a.href = url;
            a.download = filename;
            document.body.appendChild(a);
            a.click();
            window.URL.revokeObjectURL(url);
            document.body.removeChild(a);
        }

        function dateStampCompact() {
            return new Date().toISOString().slice(0, 10).replace(/-/g, '');
        }

        // Export (.xlsx)
        if (exportXlsxBtn) {
            const originalHtml = exportXlsxBtn.innerHTML;
            exportXlsxBtn.addEventListener('click', function () {
                const payload = buildExportPayload();
                if (!payload || !exportUrl) return;

                if (exportXlsxResetTimer) window.clearTimeout(exportXlsxResetTimer);
                exportXlsxBtn.disabled = true;
                exportXlsxBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i><span>Exporting\u2026</span>';

                fetch(exportUrl, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': getCookieFallback('csrftoken') || '',
                        'X-Requested-With': 'XMLHttpRequest',
                    },
                    body: JSON.stringify(payload),
                })
                    .then(function (resp) {
                        if (!resp.ok) throw new Error('Excel export failed');
                        const disposition = resp.headers.get('content-disposition');
                        const fallbackName = 'scenario_lab_' + dateStampCompact() + '.xlsx';
                        const filename = parseFilenameFromHeader(disposition, fallbackName);
                        return resp.blob().then(function (blob) {
                            return { blob: blob, filename: filename };
                        });
                    })
                    .then(function (result) {
                        triggerBlobDownload(result.blob, result.filename);
                        exportXlsxBtn.disabled = false;
                        exportXlsxBtn.innerHTML = '<i class="fa-solid fa-check" aria-hidden="true"></i><span>Exported</span>';
                        exportXlsxResetTimer = window.setTimeout(function () {
                            exportXlsxBtn.innerHTML = originalHtml;
                        }, 2000);
                    })
                    .catch(function () {
                        exportXlsxBtn.disabled = false;
                        exportXlsxBtn.innerHTML = '<i class="fa-solid fa-xmark" aria-hidden="true"></i><span>Error</span>';
                        showToast('Could not export Excel workbook.', { variant: 'is-negative', duration: 3500 });
                        exportXlsxResetTimer = window.setTimeout(function () {
                            exportXlsxBtn.innerHTML = originalHtml;
                        }, 2000);
                    });
            });
        }

        // Direct Backend PDF Brief Download
        if (exportPdfBtn) {
            const originalHtml = exportPdfBtn.innerHTML;
            exportPdfBtn.addEventListener('click', function () {
                const payload = buildExportPayload();
                if (!payload || !exportPdfUrl) return;

                if (exportPdfResetTimer) window.clearTimeout(exportPdfResetTimer);
                exportPdfBtn.disabled = true;
                exportPdfBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin" aria-hidden="true"></i><span>Generating\u2026</span>';

                fetch(exportPdfUrl, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': getCookieFallback('csrftoken') || '',
                        'X-Requested-With': 'XMLHttpRequest',
                    },
                    body: JSON.stringify(payload),
                })
                    .then(function (resp) {
                        if (!resp.ok) throw new Error('PDF export failed');
                        const disposition = resp.headers.get('content-disposition');
                        const fallbackName = 'scenario_lab_brief_' + dateStampCompact() + '.pdf';
                        const filename = parseFilenameFromHeader(disposition, fallbackName);
                        return resp.blob().then(function (blob) {
                            return { blob: blob, filename: filename };
                        });
                    })
                    .then(function (result) {
                        triggerBlobDownload(result.blob, result.filename);
                        exportPdfBtn.disabled = false;
                        exportPdfBtn.innerHTML = '<i class="fa-solid fa-check" aria-hidden="true"></i><span>Downloaded</span>';
                        exportPdfResetTimer = window.setTimeout(function () {
                            exportPdfBtn.innerHTML = originalHtml;
                        }, 2000);
                    })
                    .catch(function () {
                        exportPdfBtn.disabled = false;
                        exportPdfBtn.innerHTML = '<i class="fa-solid fa-xmark" aria-hidden="true"></i><span>Error</span>';
                        showToast('Could not generate PDF brief.', { variant: 'is-negative', duration: 3500 });
                        exportPdfResetTimer = window.setTimeout(function () {
                            exportPdfBtn.innerHTML = originalHtml;
                        }, 2000);
                    });
            });
        }

        // ------------------------------------------------------------------
        // Shared .info-tip Methodology Popover (Viewport-Clamped)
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
            tip.addEventListener('mouseenter', function () { showInfoPopover(tip); });
            tip.addEventListener('mouseleave', function () {
                if (activeInfoTrigger === tip) hideInfoPopover();
            });
            tip.addEventListener('focus', function () { showInfoPopover(tip); });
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

        // ------------------------------------------------------------------
        // Initial Render + Redraw Once Webfonts Resolve
        // ------------------------------------------------------------------
        syncBaselineUI(activeBaseline);
        renderSavedScenarios();
        recalculate();

        if (document.fonts && document.fonts.ready && typeof document.fonts.ready.then === 'function') {
            document.fonts.ready.then(function () {
                if (heroChart) {
                    heroChart.update('none');
                }
            });
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initScenarioLab);
    } else {
        initScenarioLab();
    }
})();
