---
quick_id: 261129-wcy
date: 2026-11-29
status: complete
implementation_commit: 08e8005629fa40c11f5c2f352bc8c82d32be2563
---

# GitHub Pages root redirect

Added root index.html so /survey_bp/ opens the prepared workbench at
web/research/. JavaScript preserves incoming query strings and fragments and
uses history replacement. A no-JavaScript refresh and visible link provide fallbacks.

HTML parsing, destination presence, JavaScript syntax, and whitespace checks pass.
The source change was pushed with a normal fast-forward update. GitHub Pages
run 46365464345 completed successfully. The plain root address opens the HTML
workbench. A separate root request with a query string and #results preserved
both through the redirect; the results view rendered a chart, loaded 462 measured
result curves, and reported no application error.

The original local research branch is divergent and was preserved. Work was
performed inline in a temporary sparse checkout based on the published main
commit 0221ba3a. Research results, workbench assets, numerical code, phase progress,
and existing relative data paths were not changed.
