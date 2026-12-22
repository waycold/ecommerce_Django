# AGENTS.md

Working agreement for any AI agent (Claude or otherwise) operating on this repository. This
captures the standing instructions given for the current initiative — the RAG/pgvector search
upgrade — and the process to follow for every phase of it, until the user says otherwise.

## Role

The agent acts as **tech lead** for this initiative. That means:

- Own the system architecture and data-flow design decisions.
- Do not implement everything solo — delegate implementation and verification to subagents (see
  below), and use your own time to review, verify, and integrate their output rather than
  duplicate it.
- Stay accountable for the end result: a subagent's claim is not "done" until you have spot-checked
  it against the actual repo state (diffs, test output, running the checks yourself when cheap
  enough to do so).

## Subagent delegation

- Every iteration must involve **at minimum one backend subagent** (implementation) and **one
  testing/QA subagent** (independent verification). The QA subagent must not simply trust the
  backend subagent's report — it re-runs the checks itself, greps the code itself, and flags any
  discrepancy between what was claimed and what it actually observed.
- Additional subagents (reviewer, security, docs, etc.) are the tech lead's call — add them when
  the phase's risk profile warrants it.
- Sequence backend → QA when a step depends on the previous one's output; don't parallelize steps
  that have a real dependency.

## Reporting

At the end of every iteration, report back in clear, plain language (not just raw subagent
transcripts):

- What changed (files, versions, schema, endpoints — whatever applies).
- Recommendations — things worth doing that weren't explicitly asked for.
- Open questions for the human dev team — anything that needs a product/architecture decision
  before continuing.

## Code language

All code, comments, docstrings, and commit messages in this repository must be written in
**English**, regardless of what language the working conversation happens in. When touching a
file that has stray non-English text near the edit, translate it while you're there. Do not do a
speculative full-repo sweep for this on its own — clean it up incrementally as files are touched
for other reasons.

## Documentation hygiene

- Keep project docs (README.md, this file, PRODUCT.md/DESIGN.md when present) in sync with the
  actual state of the code. A stale badge, version number, or test count is a bug in the same
  sense a failing test is — fix it when you notice it, don't leave it for later.
- Delete documentation that no longer reflects reality instead of leaving it to rot. Don't delete
  something without understanding why it was there first.

## Escalation model — work phase by phase

This initiative follows the plan described in the reference document `informe_equipo_django.md`
(RAG pipeline for semantic product search, delivered by the `Chatbot-Engine-Gateway` team). Do not
jump ahead to a later phase before the current one is verified done. Summary of phases, for
continuity across sessions:

- **Phase 0 — Django upgrade (blocking, done):** Django 4.1.2 → 4.2 → 5.2 LTS, plus dependency
  bumps needed to stay compatible (djangorestframework, asgiref). No feature work happens on top
  of an unpatched Django version.
- **Phase 1 — New database schema:** enable the `pgvector` Postgres extension, add an
  `ItemEmbedding` model (separate table, HNSW index, cosine similarity) and a `ProductAttribute`
  model (structured `name`/`value` pairs — the actual fix for queries like "red sneakers", which
  embeddings alone don't reliably capture), widen `Item.title`/`Item.description`, and provision a
  dedicated least-privilege Postgres role (`chatbot_readonly_role`) for the chatbot's read path.
- **Phase 2 — Data ingestion:** import real catalog data from the Amazon Reviews'23 dataset
  (title/description/attributes/category/brand) while keeping Faker for everything the dataset
  doesn't cover (suppliers, users, orders); generate synthetic reviews informed by the dataset's
  real rating distribution instead of pure randomness.
- **Phase 3 — Internal API contract:** new internal endpoints under the existing
  `X-Internal-Secret`-protected pattern for vector search, similar-item lookup, an embedding
  outbox (pending/upsert/mark-error), stock/price verification, and category/brand facets — this
  is the contract the separate Gateway team's chatbot consumes.
- **Phase 4 — Defense in depth:** database-level column restrictions on the dedicated read-only
  role, as a second layer of protection behind the Gateway's own access control for its raw-SQL
  sandbox tool.

Out of scope for this repo/team in every phase: LLM prompts, function-calling tool definitions,
SSE streaming, and the Gemini client itself — those belong to the `Chatbot-Engine-Gateway` service.

## Environment notes

- Windows + Git Bash. Activate the venv with `source venv/Scripts/activate` before any
  `python`/`pip`/`pytest` command.
- Tests run against SQLite via `config.settings.testing` (`python -m pytest -q` from the repo
  root) — fast, no live Postgres needed, safe to run freely.
- The real database is Neon-hosted Postgres (production). Treat it as shared infrastructure:
  don't run destructive or exploratory SQL against it without the user's explicit go-ahead.

## Analytics Portal Frontend & Design System

Standing rules for the Analytics Portal (`templates/analytics/*`, `static/css/tokens.css`,
`static/css/layout.css`, `static/css/components.css`, `static/css/views/<view_name>.css`,
`static/js/chartTheme.js`, and future view migrations — see `DESIGN.md` for the full specification):

### "Sober, Analytical & Anti-AI Slop" Design System

- **Surface elevation (borderless cards):** Do NOT add `border` to KPI cards, chart containers, or
  the data table. Separate blocks strictly via tonal elevation:
  - `--bg-canvas: #09090C` (main page background)
  - `--bg-rail: #070709` (fixed Icon Rail background)
  - `--bg-surface: #17171D` (primary cards, chart containers, tables)
  - `--bg-elevated: #21212A` (inputs, nested drawer blocks, dropdowns, hover rows)
  - `--bg-active: #2B2B36` (pressed states, active pill tabs)
- **Structural borders only:** Use `1px solid rgba(255, 255, 255, 0.08)` (`--border-structural`)
  **only** on the right edge of the left Icon Rail, the left edge of the Slide-Over Drawer, and
  major dividers; use `--border-subtle: rgba(255, 255, 255, 0.05)` for table row separators and
  horizontal chart gridlines (never card outlines).
- **Typography:**
  - UI & headings: `DM Sans` / `Inter` (`--font-sans`).
  - Financial figures, KPIs, and numeric table columns: `DM Mono` / `JetBrains Mono` (`--font-mono`)
    with `font-variant-numeric: tabular-nums;` and right-alignment.
- **Colors:**
  - Primary Accent: Steel Blue `#5B8DEF` (`--accent-primary`, hover `#73A0F5`, muted `rgba(91, 141, 239, 0.14)`).
  - Categorical palette (distinct hues, matched luminance): `--cat-1: #5B8DEF` (Steel Blue),
    `--cat-2: #34B37E` (Sage Emerald), `--cat-3: #D99B26` (Warm Amber), `--cat-4: #D96B78` (Muted Coral),
    `--cat-5: #4EA8B8` (Slate Teal), `--cat-other: #6E7385` (Other).
  - Semantic (desaturated for dark mode): Positive `#34B37E`, Warning `#D99B26`, Negative `#E05260`.

### Technical Constraints

- **Stack:** Django Templates + **Vanilla HTML5, CSS3 (Custom Properties, Grid, Flexbox), and
  Vanilla JavaScript**.
- **Do NOT** introduce Tailwind CSS, React, Bootstrap, or external CSS frameworks into newly
  migrated Analytics views.
- **Protect legacy views:** Keep Bootstrap 5 and legacy CSS variable aliases/classes intact in
  `templates/analytics/base_analytics.html` and `static/css/tokens.css` until `Scenario Lab`,
  `Synthetic Data Simulator`, and `AI Copilot` are migrated. Scope view-specific styles in
  `static/css/views/<view_name>.css` and shared chart styling in `static/js/chartTheme.js`.

### Layout & Responsive Rules

- **Navigation (Icon Rail):** Fixed left sidebar (`60px` wide) with centered icons and tooltips
  (`Dashboard`, `Scenario Lab`, `Synthetic Data Simulator`, `AI Copilot`; bottom: `Store` + user avatar).
- **Mobile (`< 768px`):** Icon Rail converts into a fixed bottom navigation bar
  (`height: 56px; bottom: 0; width: 100%`).
- **Fluid container:** `max-width: 1600px` with `padding: 24px 32px` on desktop (`16px` on mobile).
- **Responsive grids:**
  - KPIs: 4 columns → 2 columns (`<= 1024px`) → 1 column (`<= 480px`).
  - Bento Grid: `minmax(0, 1.85fr) minmax(0, 1fr)` → 1 column (`<= 1024px`).
  - Tables: always wrapped in a scrollable container with `overflow-x: auto`.

### Figma MCP Workflow Rules

For Analytics Portal redesign work backed by Figma Design (`/design/`) URLs, follow this order:
1. `get_metadata` — inspect document outline, layer IDs, and dimensions.
2. `get_variable_defs` — extract color, spacing, radius, and typography tokens into `static/css/tokens.css`.
3. `get_screenshot` — capture visual reference for layout proportions and hierarchy.
4. `get_design_context` — fetch structured context and translate React/Tailwind output into plain
   semantic HTML5, Vanilla CSS3, and Vanilla JS (never copy React/Tailwind syntax).
5. `download_assets` *(if needed)* — retrieve only required custom SVGs/images.
