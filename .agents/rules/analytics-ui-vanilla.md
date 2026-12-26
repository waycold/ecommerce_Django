---
trigger: glob
globs:
  - "templates/analytics/**/*.html"
  - "static/css/**/*.css"
  - "static/js/chartTheme.js"
  - "static/js/analytics_dashboard.js"
  - "static/js/scenario_lab.js"
---

# Analytics UI — Vanilla Design System Rules

Authoritative token specs live in `DESIGN.md`.

- **Zero frameworks on migrated views:** `dashboard.html`, `scenario_lab.html`, and `ai_chat.html` use Django Templates + Vanilla HTML5, CSS3 (`tokens.css`, `layout.css`, `components.css`, `views/<view>.css`), and Vanilla JS (`chartTheme.js`, view scripts). Do NOT introduce React, Tailwind CSS, or Bootstrap on migrated views.
- **Legacy compatibility:** Keep Bootstrap 5 assets in `templates/analytics/base_analytics.html` intact until `simulator.html` migrates.
- **Dual-surface separation:** Keep the public Storefront light and sober; render the staff Analytics Portal in neutral Charcoal borderless tonal elevation:
  - Surfaces: `--bg-canvas: #09090C`, `--bg-rail: #070709`, `--bg-surface: #17171D`, `--bg-elevated: #21212A`, `--bg-active: #2B2B36`.
  - Accent: `--accent-primary: #5B8DEF`; desaturated semantics: `#34B37E` (positive), `#D99B26` (warning), `#E05260` (negative).
  - Hairlines: `1px` structural borders only on Icon Rail edge, Slide-Over Drawer edge, and major dividers — never outline KPI cards, chart cards, or data tables.
  - Typography: `DM Sans` / `Inter` for UI; `DM Mono` / `JetBrains Mono` with `font-variant-numeric: tabular-nums` right-aligned for financial figures and numeric cells.
- **Responsive layout:** Fixed `60px` Icon Rail on desktop (`>= 768px`), `56px` bottom bar on mobile; KPIs `4 -> 2 -> 1`, bento `1.85fr / 1fr -> 1 col`, tables wrapped in `overflow-x: auto`.
- **5-step Figma MCP workflow** (for `/design/` URLs):
  1. `get_metadata` — inspect outline, layer IDs, and dimensions.
  2. `get_variable_defs` — map tokens into `static/css/tokens.css`.
  3. `get_screenshot` — capture visual reference for proportions and hierarchy.
  4. `get_design_context` — translate output into semantic HTML5, Vanilla CSS3, and Vanilla JS (never copy React/Tailwind).
  5. `download_assets` *(if needed)* — fetch only required custom SVGs/images.
