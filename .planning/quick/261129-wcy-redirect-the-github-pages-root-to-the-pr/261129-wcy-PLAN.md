---
quick_id: 261129-wcy
date: 2026-11-29
type: execute
autonomous: true
files_modified:
  - index.html
---

# Open the research workbench from the GitHub Pages root

The user wants https://mertgkduman.github.io/survey_bp/ to open the prepared
HTML workbench. The published root currently renders README.md; the working
application is at web/research/. Its existing relative asset paths must remain valid.

## Task 1: Add a root entry page

- Add index.html with an immediate relative redirect to web/research/.
- Preserve incoming query strings and fragment navigation when JavaScript is enabled.
- Provide a no-JavaScript refresh and a visible fallback link.
- Verify HTML targets and JavaScript syntax; commit the source file atomically.

## Task 2: Publish and verify

- Push the minimal change from the current published branch using a normal fast-forward push.
- Confirm GitHub Pages serves the redirect and that a browser reaches the workbench with its catalog and chart loaded.
- Record the task in STATE.md and SUMMARY.md without changing phase progress or research artifacts.

## Execution context

Run inline under the quick skill's Codex fallback. The original local main branch
has diverged; use the isolated temporary checkout based on published commit
0221ba3a. Stage only this task's named files and preserve the original checkout.
