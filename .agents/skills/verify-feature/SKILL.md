---
name: verify-feature
description: Verifies backend, API contract, and UI changes in ecommerce_Django using ruff, Django system checks, pytest TDD workflow, and desktop/mobile browser inspection.
---

# Verify Feature (`ecommerce_Django`)

## Mandatory TDD Rule for Bug Fixes

Before modifying production code to fix any bug, write a failing regression test in `pytest` first (**Red -> Green -> Refactor**).

## Verification Procedure

1. **Lint modified Python files (read-only):**
   ```powershell
   .\venv\Scripts\python.exe -m ruff check <modified_py_files>
   ```
   Do not run repo-wide `ruff format` or fix unrelated files.

2. **Django system check:**
   ```powershell
   .\venv\Scripts\python.exe manage.py check
   ```

3. **Run tests (targeted first, then full suite):**
   ```powershell
   .\venv\Scripts\python.exe -m pytest <targeted_test_paths> -q
   .\venv\Scripts\python.exe -m pytest -q
   ```
   Expected baseline: `364 passed, 9 subtests passed` (plus any newly added tests).

4. **UI & template verification (when templates, CSS, or JS changed):**
   - Consult `docs/FEATURE_MAP.md` to identify every affected route.
   - Open affected routes in Antigravity's built-in browser at both:
     - Desktop: `1440x900`
     - Mobile: `390x844`
   - Inspect console errors and failed network requests (`4xx`/`5xx`).
   - Confirm responsive layout (icon rail/bottom bar, KPI grid collapse, table `overflow-x: auto`).
   - Produce a Walkthrough Artifact with desktop and mobile screenshots documenting what passed and any remaining issues.

5. **Report evidence honestly:**
   - Include exact command outputs and counts.
   - Do not claim checks passed if they were skipped or failed.
