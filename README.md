# aSCED circuit-level results

This `survey_bp` branch collects circuit-level experiments with affine subcode ensemble decoding (aSCED). The lead campaign compares tuned mixed-alphabet BP with nested aSCED widths through **256 paths** on BB72, surface d=5, and color d=5.

[Campaign parameters and plots](docs/asced/mixed-dem-width-campaign.md) · [Audited measurements](data/reproductions/tinelli-2611-26395/standalone/width50-audited.csv) · [Audit receipt](data/reproductions/tinelli-2611-26395/standalone/width50-audited.json)

## Results

All **112 measurements** across 14 circuit/noise settings passed audit after reaching at least 50 wrong logical predictions at each width. Each path could run up to **32 BP sweeps**. The one-path and affine controls share the same tuned BP parameters and physical samples.

| Z-memory circuit | Lower logical error at 256 paths versus one tuned path | What stands out |
| --- | ---: | --- |
| BB72 | **32–325×** | At physical noise 0.001, the estimate fell from 4.63e-3 to 1.43e-5 per memory shot. Mean executed sweeps rose from 6.8 to 1,024. |
| Surface d=5 | **4.3–63×** | At the three lowest rates, the estimate fell 17–63× for 1.8–3.6× the mean sweeps. |
| Color d=5 | **4.3–11×** | The widest ensemble had the lowest estimated logical error probability at all five tested rates. |

![Logical error probability versus physical circuit noise for all eight widths on BB72, surface d=5, and color d=5](docs/asced/figures/logical-error.png)

[Logical error PDF](docs/asced/figures/logical-error.pdf) · [Block-failure plot](docs/asced/figures/block-failure.png) · [Sweep-cost plot](docs/asced/figures/mean-bp-sweeps.png) · [Exact per-rate kernel and affine settings](docs/asced/mixed-dem-width-campaign.md#campaign-parameters)

Logical error is the probability of any wrong logical prediction per full Z-memory shot. Block failure also counts detector mismatches. Sweep counts measure BP work across visited paths. End-to-end latency requires a separate timing comparison.

## Paired detector error model comparisons

The [BB72 replay](data/reproductions/tinelli-2611-26395/standalone/BB72-PAIRED-DEM.md) evaluates the binary DEM at 256 paths on the same fault draws as the audited mixed-alphabet arm.

The [BB70 width campaign](data/reproductions/circuit-asced/bb70-width/README.md) applies the same 32-sweep path cap and widths through 256 to the released PriorTilt X/Z circuits, with both binary and mixed-alphabet DEMs on shared physical shots.

## Circuit campaign ranking

The ranking weighs held-out logical accuracy, the comparison baseline, and measured work or timing.

| Rank | Campaign | Main finding and evidence |
| ---: | --- | --- |
| 1 | Wide tuned mixed-alphabet aSCED on BB72, surface d=5, and color d=5 | Strongest standalone result against tuned BP. [Full campaign](docs/asced/mixed-dem-width-campaign.md) |
| 2 | Detector-gated BP4 and PriorTilt | At BB144 noise 0.005, the hybrid made 37 and 31 X/Z errors versus 35 and 31 for PriorTilt on 1,024 shared shots per basis. Directed updates fell 17% and 7%, with wall-clock savings still unmeasured. [Hybrid holdout](data/reproductions/circuit-asced/BP4-RESULTS.md#detector-gated-hybrid) |
| 3 | Wide mixed-alphabet aSCED on BB144 Z-memory | Accuracy improved over the one-path control at all tested rates. PriorTilt still had the lower observed error probability on the same circuits. [32-sweep run](data/reproductions/tinelli-2611-26395/standalone/BB144-MIXED.md) · [60/80-sweep follow-up](data/reproductions/tinelli-2611-26395/standalone/BB144-SWEEP-BUDGETS.md) |
| 4 | Deep single-assignment mixed-alphabet aSCED on BB144 | On the final holdout at 0.003, soft bias gave 29 versus 30 exhaustive errors with 28% fewer directed messages. Hard-zero gave 22. The accuracy ranking remains uncertain. [Experimental settings](.planning/quick/261204-pbo-tune-soft-asced-auxiliary-bias-and-affin/261204-pbo-SUMMARY.md) |
| 5 | Small mixed-alphabet ensembles and redundant checks at fixed total sweeps | Improvements on some d=5 cases came with higher CPU time. On BB72, both small ensembles with OSD-CS7 trailed tuned BP+OSD-CS7 at all four rates in the 400-sweep study. [100 sweeps](data/reproductions/tinelli-2611-26395/followup/RESULTS.md) · [400 sweeps](data/reproductions/tinelli-2611-26395/followup/deep-400-results.md) |
| 6 | Standalone binary aSCED on GB102 | At physical noise 0.001, aSCED and PriorTilt gave 4.13e-7 and 3.85e-7 logical errors per cycle, with overlapping intervals. [Binary circuit campaign protocol](data/reproductions/circuit-asced/README.md) |
| 7 | Binary all-zero and inferred single assignments | Four hard-zero graphs ran about 3.8× faster than exhaustive assignment on the same four graphs on BP40 stalls. Fresh-shot comparisons had few logical errors. [Paired accuracy and timing](data/reproductions/circuit-asced/SOFT-ASCED.md) |
| 8 | Standalone binary aSCED recovery on BB144 and BB70 | Longer recovery cut error estimates by about 3× at the two tested anchors, with substantial added work. PriorTilt, Relay-BP, and Beam Search had lower point estimates and shorter matched runtimes. [Timing and results](.planning/quick/261125-iuy-measure-matched-circuit-asced-and-refere/RESULTS.md) · [BB70 splitter weights](data/reproductions/circuit-asced/affine-weight-study/README.md) |
| 9 | Standalone regrouped BP4 with redundant and sparse checks | The refined BB144 arm made 70 logical errors against 14 for PriorTilt over 512 paired X/Z shots. Detector-invalid outputs accounted for 66 of the 70. [BP4 and sparse-check holdouts](data/reproductions/circuit-asced/BP4-RESULTS.md) |

[Matched affine path allocation](data/reproductions/tinelli-2611-26395/standalone/FACTORIAL-RESULTS.md) · [General BP research platform on main](https://github.com/mertgkduman/survey_bp/tree/main) · [Public research workbench](https://mertgkduman.github.io/survey_bp/web/research/)

## Browse the branch page locally

From this checkout run `python3 -m http.server 8765` and open [the branch results page](http://127.0.0.1:8765/). Its figures and data load from the checkout.
