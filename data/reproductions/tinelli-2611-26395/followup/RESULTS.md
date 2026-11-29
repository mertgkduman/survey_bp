# Tuned BP and aSCED on mixed-alphabet detector models

Each stage uses 57,344 independent Stim shots across the 14 source circuit/rate pairs.
Each point uses 4,096 shots shared by its arms. Parameter selection, tuned-BP
confirmation, and aSCED use disjoint draws. The cap is 100 total BP sweeps per
shot, with the 99-sweep source convention retained as a separate control.
OSD work is recorded separately. All runs use the canonical CPU kernel.

## Findings

- Tuned BP reduced failures at all 14 points. Across the fixed confirmation
  cohort, failures fell from 4,694 to 1,326 and measured decode time fell from
  549.25 to 170.40 CPU seconds. The reduction came from fewer
  detector-inconsistent outputs (4,682 to 1,288). Detector-consistent logical
  failures increased from 12 to 38.
- Tuned BP+OSD-CS7 used 188.78 CPU seconds, compared with 642.71 and 623.54
  seconds for the matched source conventions. It produced 134 logical
  failures, compared with 186 and 124. The direct paired comparisons against
  both source OSD arms are available separately.
- Both aSCED ensembles reduced failures at several color d5 and surface d5
  rates and increased failures at all four BB72 rates. At surface d5 and
  physical noise 0.004, the sparse redundant-check control reduced failures
  from 312 to 253 at 1.58 ms/shot versus 1.24 ms. Two-path and four-path
  aSCED reduced those counts to 205 and 175 at 6.59 and 8.31 ms/shot.
- Across the 14 paired points, median CPU latency was 1.47× tuned BP for
  redundant checks, 13.46× for two paths and 16.58× for four paths. The
  shared cap limits worst-case sweeps. Early stopping and the larger
  augmented graphs give different realized costs within that cap.

## Tuned BP

Each cell gives block failures and mean CPU milliseconds per shot.

| Circuit | Physical rate | source_100 | source_99 | tuned | source_100_osd | source_99_osd | tuned_osd |
|---|---:|---:|---:|---:|---:|---:|---:|
| bb72 | 0.0003 | 50 / 8.779 | 50 / 8.756 | 3 / 2.474 | 0 / 10.375 | 0 / 9.411 | 0 / 2.509 |
| bb72 | 0.0005 | 90 / 15.349 | 91 / 15.311 | 14 / 3.916 | 0 / 16.618 | 0 / 16.527 | 0 / 4.114 |
| bb72 | 0.001 | 280 / 29.176 | 281 / 29.062 | 43 / 10.544 | 0 / 33.006 | 0 / 32.830 | 0 / 11.127 |
| bb72 | 0.002 | 804 / 60.420 | 805 / 60.167 | 136 / 18.974 | 12 / 72.104 | 5 / 71.718 | 2 / 20.978 |
| color | 0.00025 | 68 / 0.511 | 68 / 0.506 | 6 / 0.085 | 0 / 0.599 | 0 / 0.541 | 0 / 0.087 |
| color | 0.0005 | 154 / 1.041 | 154 / 1.032 | 10 / 0.199 | 4 / 1.194 | 3 / 1.106 | 3 / 0.201 |
| color | 0.001 | 304 / 2.042 | 305 / 2.022 | 50 / 0.373 | 6 / 2.250 | 6 / 2.178 | 3 / 0.398 |
| color | 0.002 | 670 / 4.164 | 670 / 4.119 | 141 / 0.829 | 33 / 4.491 | 18 / 4.446 | 20 / 0.896 |
| color | 0.004 | 1460 / 8.460 | 1460 / 8.379 | 511 / 2.346 | 101 / 9.305 | 65 / 9.062 | 83 / 2.588 |
| surface | 0.00025 | 10 / 0.109 | 10 / 0.108 | 2 / 0.055 | 0 / 0.163 | 0 / 0.111 | 0 / 0.055 |
| surface | 0.0005 | 15 / 0.178 | 15 / 0.179 | 5 / 0.100 | 0 / 0.236 | 0 / 0.183 | 0 / 0.100 |
| surface | 0.001 | 63 / 0.418 | 63 / 0.414 | 23 / 0.186 | 1 / 0.483 | 1 / 0.439 | 1 / 0.192 |
| surface | 0.002 | 169 / 0.955 | 169 / 0.947 | 80 / 0.415 | 6 / 1.085 | 1 / 1.008 | 0 / 0.445 |
| surface | 0.004 | 557 / 2.493 | 557 / 2.470 | 302 / 1.106 | 23 / 5.004 | 25 / 2.674 | 22 / 2.400 |

## aSCED relative to tuned BP

Each cell gives block failures and mean CPU milliseconds per shot.

| Circuit | Physical rate | tuned | overcomplete | asced_2x50 | asced_4x25 |
|---|---:|---:|---:|---:|---:|
| bb72 | 0.0003 | 4 / 3.181 | 7 / 4.164 | 6 / 75.227 | 6 / 111.851 |
| bb72 | 0.0005 | 4 / 4.313 | 30 / 6.698 | 30 / 91.145 | 31 / 136.488 |
| bb72 | 0.001 | 37 / 11.490 | 101 / 17.461 | 168 / 116.476 | 228 / 128.690 |
| bb72 | 0.002 | 142 / 20.124 | 262 / 28.974 | 327 / 116.103 | 406 / 127.910 |
| color | 0.00025 | 3 / 0.101 | 3 / 0.186 | 2 / 1.496 | 3 / 1.888 |
| color | 0.0005 | 11 / 0.228 | 10 / 0.298 | 10 / 3.340 | 8 / 4.304 |
| color | 0.001 | 38 / 0.390 | 39 / 0.542 | 29 / 4.432 | 30 / 5.358 |
| color | 0.002 | 173 / 1.145 | 159 / 1.393 | 136 / 7.046 | 138 / 8.638 |
| color | 0.004 | 530 / 2.709 | 515 / 3.330 | 429 / 8.502 | 429 / 10.944 |
| surface | 0.00025 | 0 / 0.070 | 0 / 0.134 | 0 / 1.531 | 0 / 1.705 |
| surface | 0.0005 | 7 / 0.138 | 5 / 0.238 | 4 / 3.037 | 2 / 3.509 |
| surface | 0.001 | 13 / 0.231 | 10 / 0.383 | 11 / 4.836 | 8 / 5.641 |
| surface | 0.002 | 77 / 0.509 | 64 / 0.760 | 52 / 6.242 | 46 / 7.404 |
| surface | 0.004 | 312 / 1.236 | 253 / 1.579 | 205 / 6.588 | 175 / 8.311 |

The audited tables give pointwise intervals, total iterations and directed
scalar message updates, mean CPU time per iteration, and separate BP and OSD
time. The tuning audit pairs every arm against `source_100`. The dedicated OSD
table pairs tuned BP+OSD directly against both matched source BP+OSD controls.

[Tuned BP](tuned-audit.csv) · [Matched OSD pairs](tuned-osd-pairs.csv) ·
[aSCED](asced-audit.csv) · [Frozen settings](selection.csv) ·
[Raw evidence archive](archive.json)
