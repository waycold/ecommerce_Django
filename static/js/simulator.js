/*
 * static/js/simulator.js
 *
 * Interactive logic for the Synthetic Data Simulator (Phase 3).
 * Vanilla JavaScript + Chart.js (ChartTheme) with zero inline handlers.
 */

(function () {
    'use strict';

    const PRESETS = {
        balanced: {
            tiers: { t1Pct: 1.0, t1W: 50, t2Pct: 9, t2W: 30, t3Pct: 30, t3W: 15, t4W: 5 },
            engine: { numUsers: 5000, inflation: 0.5, foreign: 20, seed: 42 },
            categoryWeights: [1.0, 0.9, 1.0, 1.0, 0.8, 0.7],
        },
        heavy_pareto: {
            tiers: { t1Pct: 1.5, t1W: 65, t2Pct: 8, t2W: 23, t3Pct: 25, t3W: 9, t4W: 3 },
            engine: { numUsers: 5000, inflation: 4.0, foreign: 20, seed: 8020 },
            categoryWeights: [1.8, 1.2, 0.9, 0.6, 0.5, 0.4],
        },
        high_inflation: {
            tiers: { t1Pct: 2.0, t1W: 55, t2Pct: 12, t2W: 28, t3Pct: 30, t3W: 12, t4W: 5 },
            engine: { numUsers: 5000, inflation: 8.5, foreign: 25, seed: 2026 },
            categoryWeights: [0.8, 0.7, 1.6, 1.3, 1.2, 1.0],
        },
        global_expansion: {
            tiers: { t1Pct: 1.0, t1W: 45, t2Pct: 10, t2W: 32, t3Pct: 30, t3W: 16, t4W: 7 },
            engine: { numUsers: 8000, inflation: 3.5, foreign: 45, seed: 777 },
            categoryWeights: [1.5, 1.4, 1.1, 0.9, 1.1, 1.0],
        },
    };

    const TIER_META = [
        { key: 't1', label: 'Best Sellers', color: '#26A69A' },
        { key: 't2', label: 'Steady Sellers', color: '#7C8CE0' },
        { key: 't3', label: 'Slow Sellers', color: '#E09F3E' },
        { key: 't4', label: 'Long Tail', color: '#6E7385' },
    ];

    function normalizeIntegerShares(values) {
        const safe = values.map(function (v) { return Math.max(0, Number(v) || 0); });
        const total = safe.reduce(function (acc, v) { return acc + v; }, 0);
        if (total <= 0) {
            const count = safe.length || 1;
            const base = Math.floor(100 / count);
            const out = safe.map(function () { return base; });
            let rem = 100 - base * count;
            for (let i = 0; i < rem; i++) out[i] += 1;
            return out;
        }
        const scaled = safe.map(function (v, idx) {
            const exact = (v / total) * 100;
            const floor = Math.floor(exact);
            return { idx: idx, floor: floor, frac: exact - floor };
        });
        let remainder = 100 - scaled.reduce(function (acc, item) { return acc + item.floor; }, 0);
        const byFrac = scaled.slice().sort(function (a, b) {
            if (b.frac !== a.frac) return b.frac - a.frac;
            return a.idx - b.idx;
        });
        for (let i = 0; i < remainder; i++) {
            byFrac[i % byFrac.length].floor += 1;
        }
        const result = new Array(safe.length);
        scaled.forEach(function (item) {
            result[item.idx] = item.floor;
        });
        return result;
    }

    function readCsrfToken() {
        if (typeof window.getCookie === 'function') {
            return window.getCookie('csrftoken');
        }
        const cookies = document.cookie ? document.cookie.split(';') : [];
        for (let i = 0; i < cookies.length; i++) {
            const cookie = cookies[i].trim();
            if (cookie.indexOf('csrftoken=') === 0) {
                return decodeURIComponent(cookie.slice('csrftoken='.length));
            }
        }
        return '';
    }

    function updateSliderFill(slider) {
        if (!slider) return;
        const min = parseFloat(slider.min);
        const max = parseFloat(slider.max);
        const val = parseFloat(slider.value);
        const pct = max > min ? ((val - min) / (max - min)) * 100 : 0;
        const clamped = Math.max(0, Math.min(100, pct));
        slider.style.setProperty('--fill-pct', clamped.toFixed(2) + '%');
    }

    function parseJsonScript(id, fallback) {
        const el = document.getElementById(id);
        if (!el) return fallback;
        try {
            return JSON.parse(el.textContent || 'null') || fallback;
        } catch (err) {
            console.error('Failed to parse ' + id + ' JSON:', err);
            return fallback;
        }
    }

    function parseInitialConfig() {
        return parseJsonScript('simulatorConfigData', null);
    }

    function parseSpotlightCategories() {
        const parsed = parseJsonScript('sim-spotlight-categories', []);
        return Array.isArray(parsed) ? parsed : [];
    }

    document.addEventListener('DOMContentLoaded', function () {
        const root = document.getElementById('simulatorRoot');
        if (!root) return;

        const dashboardUrl = root.getAttribute('data-dashboard-url') || '/analytics/dashboard/';
        const generateUrl = root.getAttribute('data-generate-url') || '/analytics/api/generate-dataset/';
        const progressUrl = root.getAttribute('data-progress-url') || '/analytics/api/generation-progress/';

        const initialConfig = parseInitialConfig();
        const spotlightCategories = parseSpotlightCategories();

        const palette = (window.ChartTheme && window.ChartTheme.palette) ? window.ChartTheme.palette : {
            bgSurface: '#17171D',
            categorical: ['#26A69A', '#E09F3E', '#34B37E', '#D96B78', '#7C8CE0', '#A584C8', '#58B4D1', '#C78C5E'],
        };
        const otherColor = (getComputedStyle(document.documentElement).getPropertyValue('--cat-other') || '').trim() || '#6E7385';

        const toRgba = (window.ChartTheme && window.ChartTheme.toRgba)
            ? window.ChartTheme.toRgba
            : function (hex, alpha) {
                const clean = String(hex || '#26A69A').replace('#', '');
                const r = parseInt(clean.slice(0, 2), 16) || 38;
                const g = parseInt(clean.slice(2, 4), 16) || 166;
                const b = parseInt(clean.slice(4, 6), 16) || 154;
                return 'rgba(' + r + ', ' + g + ', ' + b + ', ' + alpha + ')';
            };

        // ---- Element references ----
        const s_t1_pct = document.getElementById('slider_t1_pct');
        const i_t1_pct = document.getElementById('input_t1_pct');
        const s_t2_pct = document.getElementById('slider_t2_pct');
        const i_t2_pct = document.getElementById('input_t2_pct');
        const s_t3_pct = document.getElementById('slider_t3_pct');
        const i_t3_pct = document.getElementById('input_t3_pct');
        const t4PctValueEl = document.getElementById('t4_pct_value');

        const s_t1_w = document.getElementById('slider_t1_w');
        const i_t1_w = document.getElementById('input_t1_w');
        const s_t2_w = document.getElementById('slider_t2_w');
        const i_t2_w = document.getElementById('input_t2_w');
        const s_t3_w = document.getElementById('slider_t3_w');
        const i_t3_w = document.getElementById('input_t3_w');
        const s_t4_w = document.getElementById('slider_t4_w');
        const i_t4_w = document.getElementById('input_t4_w');

        const weightSliders = [s_t1_w, s_t2_w, s_t3_w, s_t4_w];
        const weightInputs = [i_t1_w, i_t2_w, i_t3_w, i_t4_w];
        const pctSliders = [s_t1_pct, s_t2_pct, s_t3_pct];
        const pctInputs = [i_t1_pct, i_t2_pct, i_t3_pct];

        const distStatusEl = document.getElementById('weight-dist-status');
        const distActionsEl = document.getElementById('weight-dist-actions');
        const fillLongTailBtn = document.getElementById('fill-long-tail-btn');
        const normalizeWeightsBtn = document.getElementById('normalize-weights-btn');
        const distSegs = TIER_META.map(function (t) {
            return document.getElementById('seg-' + t.key);
        });
        const distLegendVals = TIER_META.map(function (t) {
            return document.getElementById('legend-val-' + t.key);
        });

        const input_num_users = document.getElementById('input_num_users');
        const webCapNote = document.getElementById('webCapNote');
        const input_inflation = document.getElementById('input_inflation');
        const slider_foreign = document.getElementById('slider_foreign');
        const input_foreign = document.getElementById('input_foreign');
        const input_seed = document.getElementById('input_seed');
        const randomSeedBtn = document.getElementById('random-seed-btn');

        const balanceEquallyBtn = document.getElementById('balance-equally-btn');
        const catSearchInput = document.getElementById('catSearchInput');
        const catFilterBtns = Array.prototype.slice.call(document.querySelectorAll('[data-cat-filter]'));
        const catModifiedCountEl = document.getElementById('catModifiedCount');
        const catEmptyState = document.getElementById('catEmptyState');
        const resetBtn = document.getElementById('reset-config-btn');
        const genBtn = document.getElementById('generate-dataset-btn');

        const stickyWeightValue = document.getElementById('sticky-weight-value');
        const stickyUsersValue = document.getElementById('sticky-users-value');
        const stickySeedValue = document.getElementById('sticky-seed-value');

        const cliCommandText = document.getElementById('cliCommandText');
        const copyCliBtn = document.getElementById('copyCliBtn');

        const customBadge = document.getElementById('simCustomBadge');
        const presetButtons = Array.prototype.slice.call(document.querySelectorAll('.sim-preset-pill'));

        const progressPanel = document.getElementById('generation-progress-panel');
        const genStepTitle = document.getElementById('gen-step-title');
        const genPctBadge = document.getElementById('gen-pct-badge');
        const genBarFill = document.getElementById('gen-bar-fill');
        const genLogFeed = document.getElementById('gen-log-feed');

        const donutCenterLabel = document.getElementById('donut-center-label');
        const donutCenterValue = document.getElementById('donut-center-value');
        const donutCenterCaption = document.getElementById('donut-center-caption');
        const donutLegendEl = document.getElementById('donut-legend');

        const catDefs = spotlightCategories.map(function (item, idx) {
            const parsedWeight = Number(item.weight);
            const initialWeight = Number.isFinite(parsedWeight)
                ? Number(Math.min(2.0, Math.max(0.1, parsedWeight)).toFixed(1))
                : 1.0;
            const slider = document.getElementById('slider_cat_' + idx);
            const input = document.getElementById('input_cat_' + idx);
            const row = slider ? slider.closest('.sim-cat-row') : null;
            return {
                idx: idx,
                suffix: String(idx),
                dataCat: item.key,
                label: item.label || item.key,
                defaultWeight: initialWeight,
                initialWeight: initialWeight,
                color: item.color || palette.categorical[idx % palette.categorical.length],
                slider: slider,
                input: input,
                row: row,
                sharePill: document.getElementById('share_cat_' + idx),
            };
        }).filter(function (c) {
            return Boolean(c.slider && c.input);
        });

        let isGenerating = false;
        let pollInterval = null;
        let copyTimer = null;
        let activeCatFilter = 'all';
        let catSearchQuery = '';
        let hoveredSliceIdx = null;
        let currentCatShares = catDefs.map(function () { return 0; });
        let donutSlices = [];
        let lastDonutKeySig = '';
        let donutChart = null;

        // ---- State reading helpers ----
        function readTierWeights() {
            return weightSliders.map(function (s) {
                return Math.round(parseFloat(s.value) || 0);
            });
        }

        function getWeightsSum() {
            return readTierWeights().reduce(function (a, b) { return a + b; }, 0);
        }

        function computeTier4Pct() {
            const t1 = parseFloat(s_t1_pct.value) || 0;
            const t2 = parseFloat(s_t2_pct.value) || 0;
            const t3 = parseFloat(s_t3_pct.value) || 0;
            const t4 = Math.max(0, 100 - (t1 + t2 + t3));
            t4PctValueEl.textContent = t4.toFixed(1) + '%';
            return t4;
        }

        function getCurrentState() {
            const categories = {};
            const categoryWeights = [];
            catDefs.forEach(function (c) {
                const w = Number(parseFloat(c.slider.value).toFixed(1));
                categories[c.dataCat] = w;
                categoryWeights.push(w);
            });
            return {
                tiers: {
                    t1Pct: Number(parseFloat(s_t1_pct.value).toFixed(1)),
                    t1W: Math.round(parseFloat(s_t1_w.value) || 0),
                    t2Pct: Math.round(parseFloat(s_t2_pct.value) || 0),
                    t2W: Math.round(parseFloat(s_t2_w.value) || 0),
                    t3Pct: Math.round(parseFloat(s_t3_pct.value) || 0),
                    t3W: Math.round(parseFloat(s_t3_w.value) || 0),
                    t4W: Math.round(parseFloat(s_t4_w.value) || 0),
                },
                engine: {
                    numUsers: Math.round(parseFloat(input_num_users.value) || 0),
                    inflation: Number(parseFloat(input_inflation.value).toFixed(1)),
                    foreign: Math.round(parseFloat(slider_foreign.value) || 0),
                    seed: parseInt(input_seed.value, 10) || 42,
                },
                categories: categories,
                categoryWeights: categoryWeights,
            };
        }

        function statesMatch(a, b) {
            const tierKeys = Object.keys(b.tiers);
            for (let i = 0; i < tierKeys.length; i++) {
                const k = tierKeys[i];
                if (Math.abs((a.tiers[k] || 0) - b.tiers[k]) > 0.01) return false;
            }
            if (a.engine.numUsers !== b.engine.numUsers) return false;
            if (Math.abs(a.engine.inflation - b.engine.inflation) > 0.01) return false;
            if (a.engine.foreign !== b.engine.foreign) return false;
            if (a.engine.seed !== b.engine.seed) return false;
            if (Array.isArray(b.categoryWeights)) {
                for (let j = 0; j < catDefs.length; j++) {
                    const targetW = b.categoryWeights[j] !== undefined ? b.categoryWeights[j] : 1.0;
                    if (Math.abs((a.categoryWeights[j] || 0) - targetW) > 0.01) return false;
                }
            } else if (b.categories) {
                const catKeys = Object.keys(b.categories);
                for (let j = 0; j < catKeys.length; j++) {
                    const ck = catKeys[j];
                    if (Math.abs((a.categories[ck] || 0) - b.categories[ck]) > 0.01) return false;
                }
            }
            return true;
        }

        function syncPresetState() {
            const current = getCurrentState();
            let matchedKey = null;
            Object.keys(PRESETS).forEach(function (key) {
                if (statesMatch(current, PRESETS[key])) {
                    matchedKey = key;
                }
            });
            presetButtons.forEach(function (btn) {
                const isActive = btn.getAttribute('data-preset') === matchedKey;
                btn.classList.toggle('is-active', isActive);
                btn.setAttribute('aria-pressed', isActive ? 'true' : 'false');
            });
            if (customBadge) {
                customBadge.hidden = matchedKey !== null;
            }
        }

        // ---- Sales Weight Distribution & Validation ----
        function updateDistributionAndValidation() {
            const weights = readTierWeights();
            const sum = weights.reduce(function (a, b) { return a + b; }, 0);
            const remaining = Math.max(0, 100 - sum);

            weights.forEach(function (w, idx) {
                if (distSegs[idx]) distSegs[idx].style.width = w + '%';
                if (distLegendVals[idx]) distLegendVals[idx].textContent = w + '%';
            });

            if (distStatusEl) {
                if (sum === 100) {
                    distStatusEl.textContent = '100%';
                    distStatusEl.classList.remove('is-warning');
                } else {
                    distStatusEl.textContent = sum + '% · ' + remaining + '% unallocated';
                    distStatusEl.classList.add('is-warning');
                }
            }

            if (distActionsEl) {
                distActionsEl.hidden = sum === 100;
            }
            if (fillLongTailBtn) {
                fillLongTailBtn.textContent = 'Fill Long Tail (+' + remaining + '%)';
            }

            if (stickyWeightValue) {
                stickyWeightValue.textContent = sum + '%';
                stickyWeightValue.className = 'sim-summary-val ' + (sum === 100 ? 'sim-summary-val--positive' : 'sim-summary-val--warning');
            }

            const t1 = parseFloat(s_t1_pct.value) || 0;
            const t2 = parseFloat(s_t2_pct.value) || 0;
            const t3 = parseFloat(s_t3_pct.value) || 0;
            const t4 = computeTier4Pct();
            const catalogValid = Math.abs((t1 + t2 + t3 + t4) - 100) <= 0.01;
            const canGenerate = sum === 100 && catalogValid;

            if (genBtn && !isGenerating) {
                genBtn.disabled = !canGenerate;
                genBtn.classList.toggle('is-disabled', !canGenerate);
                if (!canGenerate) {
                    const reason = sum !== 100
                        ? 'Sales Weight Total must equal exactly 100% (currently ' + sum + '%).'
                        : 'Catalog tier percentages must sum to 100%.';
                    genBtn.setAttribute('title', reason);
                } else {
                    genBtn.removeAttribute('title');
                }
            }
        }

        // ---- Hard caps ----
        function clampSalesWeightValue(activeIdx, rawVal) {
            let otherSum = 0;
            weightSliders.forEach(function (s, idx) {
                if (idx !== activeIdx) otherSum += Math.round(parseFloat(s.value) || 0);
            });
            const maxAllowed = Math.max(0, 100 - otherSum);
            let val = Math.round(rawVal);
            if (val < 0) val = 0;
            const wasCapped = val > maxAllowed;
            if (wasCapped) val = maxAllowed;
            return { value: val, wasCapped: wasCapped, maxAllowed: maxAllowed };
        }

        function clampCatalogPctValue(activeIdx, rawVal) {
            const slider = pctSliders[activeIdx];
            const min = parseFloat(slider.min);
            const sliderMax = parseFloat(slider.max);
            let otherSum = 0;
            pctSliders.forEach(function (s, idx) {
                if (idx !== activeIdx) otherSum += (parseFloat(s.value) || 0);
            });
            const maxAllowed = Math.min(sliderMax, Math.max(min, 100 - otherSum));
            let val = rawVal;
            if (val < min) val = min;
            const wasCapped = val > maxAllowed;
            if (wasCapped) val = maxAllowed;
            return { value: val, wasCapped: wasCapped };
        }

        // ---- Category search, Modified filter & Donut grouping (Top 7 + Other) ----
        function isCategoryModified(c) {
            const current = parseFloat(c.slider.value) || 0;
            return Math.abs(current - c.initialWeight) > 0.01;
        }

        function applyCategoryFilters() {
            let modifiedCount = 0;
            let visibleCount = 0;
            const query = catSearchQuery.trim().toLowerCase();

            catDefs.forEach(function (c) {
                const modified = isCategoryModified(c);
                if (modified) modifiedCount += 1;

                const matchesFilter = activeCatFilter === 'all' || modified;
                const matchesSearch = !query
                    || c.label.toLowerCase().indexOf(query) !== -1
                    || String(c.dataCat || '').toLowerCase().indexOf(query) !== -1;
                const visible = matchesFilter && matchesSearch;

                if (visible) visibleCount += 1;
                if (c.row) {
                    c.row.hidden = !visible;
                    c.row.classList.toggle('is-modified', modified);
                }
            });

            if (catModifiedCountEl) {
                catModifiedCountEl.textContent = String(modifiedCount);
                catModifiedCountEl.hidden = modifiedCount === 0;
            }

            if (catEmptyState) {
                const showEmpty = catDefs.length > 0 && visibleCount === 0;
                catEmptyState.hidden = !showEmpty;
                if (showEmpty) {
                    if (activeCatFilter === 'modified' && modifiedCount === 0) {
                        catEmptyState.textContent = 'No categories modified from baseline.';
                    } else if (query) {
                        catEmptyState.textContent = 'No categories match "' + catSearchQuery.trim() + '".';
                    } else {
                        catEmptyState.textContent = 'No categories match the current filter.';
                    }
                }
            }
        }

        function computeDonutSlices(values) {
            const entries = catDefs.map(function (c, idx) {
                return {
                    key: c.dataCat,
                    label: c.label,
                    value: Math.max(0, Number(values[idx]) || 0),
                    share: currentCatShares[idx] || 0,
                    color: c.color,
                    idx: idx,
                };
            });

            entries.sort(function (a, b) {
                if (b.value !== a.value) return b.value - a.value;
                return a.idx - b.idx;
            });

            if (entries.length <= 8) {
                return entries.map(function (entry) {
                    return {
                        key: entry.key,
                        label: entry.label,
                        value: entry.value,
                        share: entry.share,
                        color: entry.color,
                        caption: entry.label,
                    };
                });
            }

            const top = entries.slice(0, 7).map(function (entry) {
                return {
                    key: entry.key,
                    label: entry.label,
                    value: entry.value,
                    share: entry.share,
                    color: entry.color,
                    caption: entry.label,
                };
            });
            const rest = entries.slice(7);
            const otherValue = rest.reduce(function (acc, item) { return acc + item.value; }, 0);
            const otherShare = rest.reduce(function (acc, item) { return acc + item.share; }, 0);
            top.push({
                key: '__other__',
                label: 'Other',
                value: otherValue,
                share: otherShare,
                color: otherColor,
                caption: 'Other (' + rest.length + ' ' + (rest.length === 1 ? 'category' : 'categories') + ')',
            });
            return top;
        }

        // ---- Donut chart & Legend hover synchronization ----
        function getIdleCenterCaption() {
            const count = catDefs.length;
            if (count === 0) return 'No categories';
            return count + ' ' + (count === 1 ? 'category' : 'categories');
        }

        function applyDonutHighlight(activeIdx) {
            hoveredSliceIdx = (typeof activeIdx === 'number' && activeIdx >= 0 && activeIdx < donutSlices.length)
                ? activeIdx
                : null;

            if (hoveredSliceIdx !== null) {
                const slice = donutSlices[hoveredSliceIdx];
                if (donutCenterLabel) donutCenterLabel.textContent = '';
                if (donutCenterValue) donutCenterValue.textContent = slice.share + '%';
                if (donutCenterCaption) donutCenterCaption.textContent = slice.caption || slice.label;
            } else {
                if (donutCenterLabel) donutCenterLabel.textContent = 'Mix';
                if (donutCenterValue) donutCenterValue.textContent = catDefs.length > 0 ? '100%' : '0%';
                if (donutCenterCaption) donutCenterCaption.textContent = getIdleCenterCaption();
            }

            if (donutChart) {
                const colors = donutSlices.map(function (slice, idx) {
                    if (hoveredSliceIdx === null || idx === hoveredSliceIdx) return slice.color;
                    return toRgba(slice.color, 0.25);
                });
                donutChart.data.datasets[0].backgroundColor = colors;
                donutChart.update('none');
            }

            if (donutLegendEl) {
                const rows = donutLegendEl.querySelectorAll('.sim-legend-row');
                rows.forEach(function (row, idx) {
                    row.classList.toggle('is-dimmed', hoveredSliceIdx !== null && idx !== hoveredSliceIdx);
                });
            }
        }

        function buildDonutLegend() {
            if (!donutLegendEl) return;
            donutLegendEl.innerHTML = '';
            donutSlices.forEach(function (slice, idx) {
                const row = document.createElement('div');
                row.className = 'sim-legend-row';
                row.setAttribute('tabindex', '0');
                row.setAttribute('data-slice-idx', String(idx));

                const dot = document.createElement('span');
                dot.className = 'sim-legend-dot';
                dot.style.backgroundColor = slice.color;

                const name = document.createElement('span');
                name.className = 'sim-legend-name';
                name.textContent = slice.label;

                const pct = document.createElement('span');
                pct.className = 'sim-legend-pct';
                pct.id = 'donut-legend-pct-' + idx;
                pct.textContent = slice.share + '%';

                row.appendChild(dot);
                row.appendChild(name);
                row.appendChild(pct);

                row.addEventListener('mouseenter', function () { applyDonutHighlight(idx); });
                row.addEventListener('mouseleave', function () { applyDonutHighlight(null); });
                row.addEventListener('focus', function () { applyDonutHighlight(idx); });
                row.addEventListener('blur', function () { applyDonutHighlight(null); });

                donutLegendEl.appendChild(row);
            });
        }

        function initDonut() {
            const canvas = document.getElementById('donutChart');
            if (!canvas || typeof Chart === 'undefined' || catDefs.length === 0) return;
            const values = catDefs.map(function (c) { return parseFloat(c.slider.value) || 0; });
            currentCatShares = normalizeIntegerShares(values);
            donutSlices = computeDonutSlices(values);
            lastDonutKeySig = donutSlices.map(function (s) { return s.key; }).join('|');

            const ctx = canvas.getContext('2d');
            donutChart = new Chart(ctx, {
                type: 'doughnut',
                data: {
                    labels: donutSlices.map(function (s) { return s.label; }),
                    datasets: [{
                        data: donutSlices.map(function (s) { return s.value; }),
                        backgroundColor: donutSlices.map(function (s) { return s.color; }),
                        borderColor: palette.bgSurface,
                        borderWidth: 2,
                        hoverOffset: 3,
                    }],
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    cutout: '72%',
                    animation: false,
                    plugins: {
                        legend: { display: false },
                        tooltip: { enabled: false },
                    },
                    onHover: function (event, elements) {
                        if (elements && elements.length > 0) {
                            applyDonutHighlight(elements[0].index);
                        } else if (hoveredSliceIdx !== null) {
                            applyDonutHighlight(null);
                        }
                    },
                },
            });

            canvas.addEventListener('mouseleave', function () {
                applyDonutHighlight(null);
            });

            buildDonutLegend();
        }

        function updateCategoriesUI() {
            const values = catDefs.map(function (c) { return parseFloat(c.slider.value) || 0; });
            currentCatShares = normalizeIntegerShares(values);

            catDefs.forEach(function (c, idx) {
                updateSliderFill(c.slider);
                if (c.sharePill) c.sharePill.textContent = currentCatShares[idx] + '%';
            });

            donutSlices = computeDonutSlices(values);
            const nextKeySig = donutSlices.map(function (s) { return s.key; }).join('|');

            if (nextKeySig !== lastDonutKeySig) {
                lastDonutKeySig = nextKeySig;
                hoveredSliceIdx = null;
                buildDonutLegend();
            } else {
                donutSlices.forEach(function (slice, idx) {
                    const legendPct = document.getElementById('donut-legend-pct-' + idx);
                    if (legendPct) legendPct.textContent = slice.share + '%';
                });
            }

            if (donutChart) {
                donutChart.data.labels = donutSlices.map(function (s) { return s.label; });
                donutChart.data.datasets[0].data = donutSlices.map(function (s) { return s.value; });
                donutChart.update('none');
            }
            applyDonutHighlight(hoveredSliceIdx);
            applyCategoryFilters();
        }

        // ---- Engine readouts ----
        function updateCliCommand() {
            if (!cliCommandText) return;
            const rawSeed = String(input_seed.value || '').trim();
            const seed = rawSeed !== '' ? rawSeed : '42';
            const rawUsers = parseInt(input_num_users.value, 10);
            const users = (Number.isFinite(rawUsers) && rawUsers > 0) ? rawUsers : 5000;
            cliCommandText.textContent = 'python manage.py generate_data --seed ' + seed + ' --users ' + users;
        }

        function updateUsersUI() {
            const raw = parseInt(input_num_users.value, 10);
            const val = Number.isFinite(raw) ? raw : 0;
            const isCapped = val > 1000;
            if (webCapNote) webCapNote.hidden = !isCapped;
            if (stickyUsersValue) {
                if (isCapped) {
                    stickyUsersValue.textContent = '1,000 (capped)';
                    stickyUsersValue.classList.add('sim-summary-text-warning');
                } else {
                    stickyUsersValue.textContent = val.toLocaleString('en-US');
                    stickyUsersValue.classList.remove('sim-summary-text-warning');
                }
            }
            updateCliCommand();
        }

        function updateSeedUI() {
            const raw = String(input_seed.value || '').trim();
            if (stickySeedValue) stickySeedValue.textContent = raw !== '' ? raw : '—';
            updateCliCommand();
        }

        function clampEngineField(el, isInt) {
            const min = parseFloat(el.min);
            const max = parseFloat(el.max);
            let val = isInt ? parseInt(el.value, 10) : parseFloat(el.value);
            if (!Number.isFinite(val)) val = min;
            val = Math.min(max, Math.max(min, val));
            el.value = isInt ? String(Math.round(val)) : val.toFixed(1);
            return val;
        }

        // ---- Event wiring: Catalog % (T1-T3) ----
        pctSliders.forEach(function (slider, idx) {
            const input = pctInputs[idx];
            const decimals = idx === 0 ? 1 : 0;

            slider.addEventListener('input', function () {
                const res = clampCatalogPctValue(idx, parseFloat(slider.value) || 0);
                slider.value = decimals > 0 ? res.value.toFixed(decimals) : String(Math.round(res.value));
                input.value = slider.value;
                updateSliderFill(slider);
                updateDistributionAndValidation();
                syncPresetState();
            });

            input.addEventListener('input', function () {
                const raw = parseFloat(input.value);
                if (!Number.isFinite(raw)) return;
                const res = clampCatalogPctValue(idx, raw);
                slider.value = decimals > 0 ? res.value.toFixed(decimals) : String(Math.round(res.value));
                if (res.wasCapped) {
                    input.value = slider.value;
                }
                updateSliderFill(slider);
                updateDistributionAndValidation();
                syncPresetState();
            });

            input.addEventListener('blur', function () {
                const val = parseFloat(slider.value) || parseFloat(slider.min);
                input.value = decimals > 0 ? val.toFixed(decimals) : String(Math.round(val));
            });
        });

        // ---- Event wiring: Sales Weights (T1-T4) ----
        weightSliders.forEach(function (slider, idx) {
            const input = weightInputs[idx];

            slider.addEventListener('input', function () {
                const res = clampSalesWeightValue(idx, parseFloat(slider.value) || 0);
                slider.value = String(res.value);
                input.value = String(res.value);
                updateSliderFill(slider);
                updateDistributionAndValidation();
                syncPresetState();
            });

            input.addEventListener('input', function () {
                const raw = parseFloat(input.value);
                if (!Number.isFinite(raw)) return;
                const res = clampSalesWeightValue(idx, raw);
                slider.value = String(res.value);
                if (res.wasCapped) {
                    input.value = String(res.value);
                }
                updateSliderFill(slider);
                updateDistributionAndValidation();
                syncPresetState();
            });

            input.addEventListener('blur', function () {
                input.value = String(Math.round(parseFloat(slider.value) || 0));
            });
        });

        // ---- Helper buttons for < 100% Sales Weight ----
        if (fillLongTailBtn) {
            fillLongTailBtn.addEventListener('click', function () {
                const sum = getWeightsSum();
                if (sum >= 100) return;
                const nextT4 = Math.min(100, Math.round(parseFloat(s_t4_w.value) || 0) + (100 - sum));
                s_t4_w.value = String(nextT4);
                i_t4_w.value = String(nextT4);
                updateSliderFill(s_t4_w);
                updateDistributionAndValidation();
                syncPresetState();
            });
        }

        if (normalizeWeightsBtn) {
            normalizeWeightsBtn.addEventListener('click', function () {
                const normalized = normalizeIntegerShares(readTierWeights());
                weightSliders.forEach(function (slider, idx) {
                    slider.value = String(normalized[idx]);
                    weightInputs[idx].value = String(normalized[idx]);
                    updateSliderFill(slider);
                });
                updateDistributionAndValidation();
                syncPresetState();
            });
        }

        // ---- Event wiring: Engine attributes ----
        input_num_users.addEventListener('input', function () {
            updateUsersUI();
            syncPresetState();
        });
        input_num_users.addEventListener('blur', function () {
            clampEngineField(input_num_users, true);
            updateUsersUI();
            syncPresetState();
        });

        input_inflation.addEventListener('input', function () {
            syncPresetState();
        });
        input_inflation.addEventListener('blur', function () {
            clampEngineField(input_inflation, false);
            syncPresetState();
        });

        slider_foreign.addEventListener('input', function () {
            input_foreign.value = String(Math.round(parseFloat(slider_foreign.value) || 0));
            updateSliderFill(slider_foreign);
            syncPresetState();
        });
        input_foreign.addEventListener('input', function () {
            const raw = parseFloat(input_foreign.value);
            if (!Number.isFinite(raw)) return;
            const clamped = Math.min(100, Math.max(0, Math.round(raw)));
            slider_foreign.value = String(clamped);
            if (raw > 100) input_foreign.value = String(clamped);
            updateSliderFill(slider_foreign);
            syncPresetState();
        });
        input_foreign.addEventListener('blur', function () {
            input_foreign.value = String(Math.round(parseFloat(slider_foreign.value) || 0));
        });

        input_seed.addEventListener('input', function () {
            updateSeedUI();
            syncPresetState();
        });

        if (randomSeedBtn) {
            randomSeedBtn.addEventListener('click', function () {
                input_seed.value = String(Math.floor(Math.random() * 900000) + 100000);
                updateSeedUI();
                syncPresetState();
            });
        }

        // ---- Event wiring: Category weights ----
        catDefs.forEach(function (c) {
            c.slider.addEventListener('input', function () {
                c.input.value = parseFloat(c.slider.value).toFixed(1);
                updateCategoriesUI();
                syncPresetState();
            });
            c.input.addEventListener('input', function () {
                const raw = parseFloat(c.input.value);
                if (!Number.isFinite(raw)) return;
                const clamped = Math.min(2.0, Math.max(0.1, raw));
                c.slider.value = clamped.toFixed(1);
                if (raw > 2.0) c.input.value = clamped.toFixed(1);
                updateCategoriesUI();
                syncPresetState();
            });
            c.input.addEventListener('blur', function () {
                c.input.value = parseFloat(c.slider.value).toFixed(1);
            });
        });

        if (catSearchInput) {
            catSearchInput.addEventListener('input', function () {
                catSearchQuery = catSearchInput.value || '';
                applyCategoryFilters();
            });
        }

        catFilterBtns.forEach(function (btn) {
            btn.addEventListener('click', function () {
                const nextFilter = btn.getAttribute('data-cat-filter') === 'modified' ? 'modified' : 'all';
                activeCatFilter = nextFilter;
                catFilterBtns.forEach(function (b) {
                    const isActive = b.getAttribute('data-cat-filter') === nextFilter;
                    b.classList.toggle('is-active', isActive);
                    b.setAttribute('aria-pressed', isActive ? 'true' : 'false');
                });
                applyCategoryFilters();
            });
        });

        if (balanceEquallyBtn) {
            balanceEquallyBtn.addEventListener('click', function () {
                catDefs.forEach(function (c) {
                    c.slider.value = '1.0';
                    c.input.value = '1.0';
                });
                updateCategoriesUI();
                syncPresetState();
            });
        }

        // ---- Apply normalized state ----
        function applyState(state) {
            let t1Pct = Math.max(0.5, Math.min(10, Number(state.tiers.t1Pct) || 1.0));
            let t2Pct = Math.max(1, Math.min(35, Math.round(Number(state.tiers.t2Pct) || 9)));
            let t3Pct = Math.max(5, Math.min(60, Math.round(Number(state.tiers.t3Pct) || 30)));

            // Defensive clamp so T1 + T2 + T3 <= 100 and Tier 4 >= 0
            if (t1Pct + t2Pct + t3Pct > 100) {
                t3Pct = Math.max(5, Math.floor(100 - t1Pct - t2Pct));
                if (t1Pct + t2Pct + t3Pct > 100) {
                    t2Pct = Math.max(1, Math.floor(100 - t1Pct - t3Pct));
                }
                if (t1Pct + t2Pct + t3Pct > 100) {
                    t1Pct = Math.max(0.5, Number((100 - t2Pct - t3Pct).toFixed(1)));
                }
            }

            let rawWeights = [
                Math.max(0, Number(state.tiers.t1W) || 0),
                Math.max(0, Number(state.tiers.t2W) || 0),
                Math.max(0, Number(state.tiers.t3W) || 0),
                Math.max(0, Number(state.tiers.t4W) || 0),
            ];
            const weightSum = rawWeights.reduce(function (a, b) { return a + b; }, 0);
            if (weightSum > 100) {
                rawWeights = normalizeIntegerShares(rawWeights);
            } else {
                rawWeights = rawWeights.map(function (v) { return Math.round(v); });
            }

            s_t1_pct.value = t1Pct.toFixed(1);
            i_t1_pct.value = t1Pct.toFixed(1);
            s_t2_pct.value = String(t2Pct);
            i_t2_pct.value = String(t2Pct);
            s_t3_pct.value = String(t3Pct);
            i_t3_pct.value = String(t3Pct);

            pctSliders.forEach(updateSliderFill);

            weightSliders.forEach(function (slider, idx) {
                slider.value = String(rawWeights[idx]);
                weightInputs[idx].value = String(rawWeights[idx]);
                updateSliderFill(slider);
            });

            const numUsers = Math.min(10000, Math.max(100, Math.round(Number(state.engine.numUsers) || 5000)));
            const inflation = Math.min(15, Math.max(0, Number(state.engine.inflation)));
            const foreign = Math.min(100, Math.max(0, Math.round(Number(state.engine.foreign) || 0)));
            const seed = parseInt(state.engine.seed, 10) || 42;

            input_num_users.value = String(numUsers);
            input_inflation.value = (Number.isFinite(inflation) ? inflation : 0.5).toFixed(1);
            slider_foreign.value = String(foreign);
            input_foreign.value = String(foreign);
            updateSliderFill(slider_foreign);
            input_seed.value = String(seed);

            catDefs.forEach(function (c, idx) {
                let rawCat;
                if (Array.isArray(state.categoryWeights)) {
                    rawCat = state.categoryWeights[idx] !== undefined ? Number(state.categoryWeights[idx]) : 1.0;
                } else if (state.categories && state.categories[c.dataCat] !== undefined) {
                    rawCat = Number(state.categories[c.dataCat]);
                } else {
                    rawCat = c.initialWeight;
                }
                const val = Number.isFinite(rawCat) ? Math.min(2.0, Math.max(0.1, rawCat)) : 1.0;
                c.slider.value = val.toFixed(1);
                c.input.value = val.toFixed(1);
            });

            updateDistributionAndValidation();
            updateCategoriesUI();
            updateUsersUI();
            updateSeedUI();
            syncPresetState();
        }

        function configToState(cfg) {
            const fallback = PRESETS.balanced;
            if (!cfg) return fallback;
            const pt = cfg.product_tiers || {};
            const sp = cfg.simulation_params || {};
            const cw = cfg.category_weights || {};
            const categories = {};

            catDefs.forEach(function (c) {
                categories[c.dataCat] = cw[c.dataCat] !== undefined ? cw[c.dataCat] : c.defaultWeight;
            });

            return {
                tiers: {
                    t1Pct: pt.tier_1_best_sellers ? pt.tier_1_best_sellers.percentage_of_catalog * 100 : fallback.tiers.t1Pct,
                    t1W: pt.tier_1_best_sellers ? pt.tier_1_best_sellers.sales_weight * 100 : fallback.tiers.t1W,
                    t2Pct: pt.tier_2_steady_sellers ? pt.tier_2_steady_sellers.percentage_of_catalog * 100 : fallback.tiers.t2Pct,
                    t2W: pt.tier_2_steady_sellers ? pt.tier_2_steady_sellers.sales_weight * 100 : fallback.tiers.t2W,
                    t3Pct: pt.tier_3_slow_sellers ? pt.tier_3_slow_sellers.percentage_of_catalog * 100 : fallback.tiers.t3Pct,
                    t3W: pt.tier_3_slow_sellers ? pt.tier_3_slow_sellers.sales_weight * 100 : fallback.tiers.t3W,
                    t4W: pt.tier_4_long_tail ? pt.tier_4_long_tail.sales_weight * 100 : fallback.tiers.t4W,
                },
                engine: {
                    numUsers: sp.num_users !== undefined ? sp.num_users : fallback.engine.numUsers,
                    inflation: sp.monthly_inflation !== undefined ? sp.monthly_inflation * 100 : fallback.engine.inflation,
                    foreign: sp.foreign_ratio !== undefined ? sp.foreign_ratio * 100 : fallback.engine.foreign,
                    seed: sp.seed !== undefined ? sp.seed : fallback.engine.seed,
                },
                categories: categories,
            };
        }

        // ---- Preset clicks & Reset ----
        presetButtons.forEach(function (btn) {
            btn.addEventListener('click', function () {
                const key = btn.getAttribute('data-preset');
                if (PRESETS[key]) {
                    applyState(PRESETS[key]);
                }
            });
        });

        if (resetBtn) {
            resetBtn.addEventListener('click', function () {
                applyState(configToState(initialConfig));
            });
        }

        // ---- Copy CLI command ----
        function fallbackCopyText(text) {
            const ta = document.createElement('textarea');
            ta.value = text;
            ta.setAttribute('readonly', '');
            ta.style.position = 'fixed';
            ta.style.opacity = '0';
            document.body.appendChild(ta);
            ta.select();
            let ok = false;
            try {
                ok = document.execCommand('copy');
            } catch (e) {
                ok = false;
            }
            document.body.removeChild(ta);
            return ok;
        }

        if (copyCliBtn) {
            copyCliBtn.addEventListener('click', function () {
                const text = cliCommandText ? cliCommandText.textContent : '';
                if (!text) return;

                function flashCopied() {
                    copyCliBtn.textContent = 'Copied';
                    copyCliBtn.classList.add('is-copied');
                    if (copyTimer) clearTimeout(copyTimer);
                    copyTimer = setTimeout(function () {
                        copyCliBtn.textContent = 'Copy';
                        copyCliBtn.classList.remove('is-copied');
                    }, 1500);
                }

                if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
                    navigator.clipboard.writeText(text).then(flashCopied).catch(function () {
                        if (fallbackCopyText(text)) flashCopied();
                    });
                } else if (fallbackCopyText(text)) {
                    flashCopied();
                }
            });
        }

        // ---- Log feed helper (XSS-safe DOM nodes) ----
        function appendLogLine(text, variant) {
            if (!genLogFeed) return;
            const line = document.createElement('div');
            if (variant === 'error') line.className = 'sim-log-line--error';
            if (variant === 'warning') line.className = 'sim-log-line--warning';
            line.textContent = text;
            genLogFeed.appendChild(line);
            genLogFeed.scrollTop = genLogFeed.scrollHeight;
        }

        // ---- Completion Toast Notification ----
        function showReadyToast() {
            let container = document.getElementById('simToastContainer');
            if (!container) {
                container = document.createElement('div');
                container.id = 'simToastContainer';
                container.className = 'sim-toast-container';
                container.setAttribute('aria-live', 'polite');
                document.body.appendChild(container);
            }

            const toast = document.createElement('div');
            toast.className = 'sim-toast';
            toast.setAttribute('role', 'status');

            const msg = document.createElement('span');
            msg.textContent = 'Dataset ready';

            const link = document.createElement('a');
            link.className = 'sim-toast__link';
            link.href = dashboardUrl;
            link.textContent = 'View Dashboard →';

            const closeBtn = document.createElement('button');
            closeBtn.type = 'button';
            closeBtn.className = 'sim-toast__close';
            closeBtn.setAttribute('aria-label', 'Dismiss notification');
            closeBtn.textContent = '×';

            toast.appendChild(msg);
            toast.appendChild(link);
            toast.appendChild(closeBtn);
            container.appendChild(toast);

            requestAnimationFrame(function () {
                toast.classList.add('is-visible');
            });

            function dismiss() {
                toast.classList.remove('is-visible');
                setTimeout(function () {
                    if (toast.parentNode) toast.parentNode.removeChild(toast);
                }, 200);
            }

            closeBtn.addEventListener('click', dismiss);
            setTimeout(dismiss, 8000);
        }

        // ---- Generate Dataset & Progress Polling ----
        function restoreGenerateButton() {
            isGenerating = false;
            if (!genBtn) return;
            genBtn.innerHTML = 'Generate Dataset';
            updateDistributionAndValidation();
        }

        function pollGenerationProgress() {
            fetch(progressUrl)
                .then(function (res) { return res.json(); })
                .then(function (data) {
                    const pct = Number(data.progress_pct) || 0;
                    if (genPctBadge) genPctBadge.textContent = pct + '%';
                    if (genBarFill) genBarFill.style.width = Math.max(0, Math.min(100, pct)) + '%';

                    if (data.current_step && genStepTitle) {
                        genStepTitle.textContent = data.current_step;
                    }

                    if (Array.isArray(data.logs) && data.logs.length > 0 && genLogFeed) {
                        genLogFeed.innerHTML = '';
                        data.logs.forEach(function (entry) {
                            appendLogLine('> ' + String(entry));
                        });
                    }

                    if (!data.is_running && pct >= 100) {
                        if (pollInterval) {
                            clearInterval(pollInterval);
                            pollInterval = null;
                        }
                        if (genStepTitle) genStepTitle.textContent = 'Dataset Generation Complete';
                        if (genBtn) genBtn.textContent = 'Dataset Ready';
                        showReadyToast();
                        setTimeout(restoreGenerateButton, 3500);
                    } else if (data.error) {
                        if (pollInterval) {
                            clearInterval(pollInterval);
                            pollInterval = null;
                        }
                        if (genStepTitle) genStepTitle.textContent = 'Generation Error';
                        appendLogLine('[Error] ' + String(data.error), 'error');
                        restoreGenerateButton();
                    }
                })
                .catch(function (err) {
                    console.error('Polling error:', err);
                });
        }

        if (genBtn) {
            genBtn.addEventListener('click', function () {
                if (isGenerating) return;
                clampEngineField(input_num_users, true);
                clampEngineField(input_inflation, false);
                input_foreign.value = String(Math.round(parseFloat(slider_foreign.value) || 0));
                updateUsersUI();
                updateSeedUI();

                const weightSum = getWeightsSum();
                const t4Pct = computeTier4Pct();
                if (weightSum !== 100) {
                    updateDistributionAndValidation();
                    return;
                }

                const seedInt = parseInt(input_seed.value, 10) || 42;
                const configPayload = {
                    simulation_params: {
                        num_users: parseInt(input_num_users.value, 10),
                        monthly_inflation: parseFloat(input_inflation.value) / 100.0,
                        foreign_ratio: parseFloat(slider_foreign.value) / 100.0,
                        seed: seedInt,
                    },
                    product_tiers: {
                        tier_1_best_sellers: {
                            percentage_of_catalog: parseFloat(s_t1_pct.value) / 100.0,
                            sales_weight: parseFloat(s_t1_w.value) / 100.0,
                        },
                        tier_2_steady_sellers: {
                            percentage_of_catalog: parseFloat(s_t2_pct.value) / 100.0,
                            sales_weight: parseFloat(s_t2_w.value) / 100.0,
                        },
                        tier_3_slow_sellers: {
                            percentage_of_catalog: parseFloat(s_t3_pct.value) / 100.0,
                            sales_weight: parseFloat(s_t3_w.value) / 100.0,
                        },
                        tier_4_long_tail: {
                            percentage_of_catalog: t4Pct / 100.0,
                            sales_weight: parseFloat(s_t4_w.value) / 100.0,
                        },
                    },
                    category_weights: Object.assign({}, (initialConfig && initialConfig.category_weights) ? initialConfig.category_weights : {}),
                };

                catDefs.forEach(function (c) {
                    configPayload.category_weights[c.dataCat] = parseFloat(c.slider.value);
                });

                isGenerating = true;
                genBtn.disabled = true;
                genBtn.classList.add('is-disabled');
                genBtn.textContent = 'Generating Dataset...';

                if (progressPanel) progressPanel.hidden = false;
                if (genStepTitle) genStepTitle.textContent = 'Initiating dataset generation engine...';
                if (genPctBadge) genPctBadge.textContent = '0%';
                if (genBarFill) genBarFill.style.width = '0%';
                if (genLogFeed) {
                    genLogFeed.innerHTML = '';
                    appendLogLine('[System] Sending configuration payload...');
                }

                if (pollInterval) {
                    clearInterval(pollInterval);
                    pollInterval = null;
                }

                fetch(generateUrl, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': readCsrfToken(),
                    },
                    body: JSON.stringify({
                        config: configPayload,
                        seed: seedInt,
                    }),
                })
                    .then(function (res) { return res.json(); })
                    .then(function (data) {
                        if (data.status === 'started' || data.status === 'running') {
                            pollInterval = setInterval(pollGenerationProgress, 800);
                        } else {
                            throw new Error(data.message || 'Generation start failed');
                        }
                    })
                    .catch(function (err) {
                        console.error('Generation trigger error:', err);
                        if (genStepTitle) genStepTitle.textContent = 'Generation Failed';
                        appendLogLine('[Error] ' + String(err.message || err), 'error');
                        restoreGenerateButton();
                    });
            });
        }

        // ---- Shared .info-tip Methodology Popover (Viewport-Clamped) ----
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
            if (top < margin) top = rect.bottom + gap;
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

        root.querySelectorAll('.info-tip').forEach(function (tip) {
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
                } else if (e.key === 'Escape') {
                    hideInfoPopover();
                }
            });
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
        }, { passive: true });
        window.addEventListener('resize', function () {
            if (activeInfoTrigger && !infoPopover.hidden) {
                positionInfoPopover(activeInfoTrigger);
            }
        }, { passive: true });

        // ---- Initial Paint ----
        initDonut();
        applyState(configToState(initialConfig));
    });
})();
