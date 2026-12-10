---
status: complete
---

# Consolidate local and GitHub main

The merge joins local research and manuscript history at `26ed76da` with the published BB72 release at `091ae07b`. The merged Tinelli view preserves both the original 4,096-shot holdout and the extended tuning cohort under separate figure IDs. The BB72 CSS comparison keeps its original matched shots. Independently repeated measurements remain available in the curves.

The rebuilt catalog contains all 1,737 series from both tips. Fourteen published evidence files matched their GitHub copies byte for byte. The existing presentation comparison CSV was supplied from the primary checkout for the build and kept outside the commit. Frozen Tinelli inputs and production jobs were left outside the consolidation.

- Circuit and evidence recovery tests passed (166 passed, 4 skipped).
- The research suite passed 190 checks and 46 subtests. Its one catalog schema failure passed on rerun after emitting explicit nulls for unavailable optional measurements.
- Desktop and mobile Chromium checks covered the BB72 release tables, both tuning cohorts, existing paper views, and Pages project-path routing. JavaScript syntax and Git whitespace checks passed.

The primary checkout advanced to `56fc7787` while verification ran. The consolidation also includes the paired sum-product damping study. Its CSV and runner/controller hashes matched the tracked receipt, and it adds no changes to the verified workbench.
