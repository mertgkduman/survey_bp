---
quick_id: 261203-urm
date: 2026-12-03
status: complete
implementation_commit: 1b8136807a2511ed4e21f7d0a235cf5e00489557
---

# Resolved paired Tinelli BP curves

The two 100-sweep arms use 36,284,672 shared shots across the 14 circuit and rate pairs. Twelve of the 28 original decoder points had fewer than ten wrong logical predictions. All 28 now have at least 38 after merging the original cohorts with the completed independent extensions. Both block-failure and logical-error intervals narrowed at all 28 points. The median width reduction for the logical-error intervals was 78.6%. The audit reconciliation matched the published table byte for byte and verified all 84 final tuned-stage rows against their original and extension receipts. [Resolved counts](../../../data/reproductions/tinelli-2611-26395/followup/tuned-resolved.csv) · [Resolution protocol](../../../data/reproductions/tinelli-2611-26395/RESOLUTION.md)

The workbench compares the source and tuned arms on three panels with a metric selector for block failure and logical observation errors. The 14-row table and CSV show both counts, shared shots and the frozen settings. The original fixed-shot results and paired tests remain available under run details.

The catalog build used the existing local presentation comparison file required by the full generator. The public snapshot was scoped to the Tinelli records. Seventeen paper-figure tests, two static release tests and the desktop and mobile browser checks passed. GitHub accepted a fast-forward update to main. The GitHub workbench workflow succeeded, and Chromium verified the live Pages table, both rate modes and all 28 error bars. [GitHub commit](https://github.com/mertgkduman/survey_bp/commit/1b8136807a2511ed4e21f7d0a235cf5e00489557) · [Workbench workflow](https://github.com/mertgkduman/survey_bp/actions/runs/47259072194) · [Live curves](https://mertgkduman.github.io/survey_bp/web/research/?paper=tinelli-2611-26395-v1#results)
