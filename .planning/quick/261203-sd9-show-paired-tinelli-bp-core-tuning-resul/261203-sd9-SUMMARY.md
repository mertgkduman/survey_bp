---
status: complete
---

# Paired Tinelli BP-core tuning

The canonical mixed-alphabet BP reproduction and the published Figure 3 intervals overlap at all 14 settings. The follow-up selected settings on independent samples and then confirmed them on 4,096 shared shots per circuit and rate. Both arms used a 100-sweep cap and disabled post-processing. [Figure 3](https://arxiv.org/html/2611.26395v1#S5) · [Source comparison](../../../data/reproductions/tinelli-2611-26395/baseline-checks/final/source-point-assessment.csv) · [Tuned holdout](../../../data/reproductions/tinelli-2611-26395/followup/tuned-audit.csv)

| Tinelli group | Paired shots | Source BP failures | Tuned BP failures | Relative reduction |
|---|---:|---:|---:|---:|
| BB72 | 16,384 | 1,224 | 196 | 84.0% |
| Color d=5 | 20,480 | 2,656 | 718 | 73.0% |
| Surface d=5 | 20,480 | 814 | 412 | 49.4% |
| All 14 settings | 57,344 | 4,694 | 1,326 | 71.8% |
| Three damping-only settings | 12,288 | 294 | 27 | 90.8% |

The damping-only settings were BB72 at 0.0003 and 0.0005 and color d=5 at 0.0005. The other 11 settings used min-sum with selected damping, scale and offset. Exact two-sided paired tests pass for all 14 settings after Holm correction, with a maximum adjusted p-value of 0.0126953125. Detector-inconsistent outputs fell from 4,682 to 1,288. Detector-consistent logical failures rose from 12 to 38. [Frozen settings](../../../data/reproductions/tinelli-2611-26395/followup/selection.csv) · [Follow-up report](../../../data/reproductions/tinelli-2611-26395/followup/RESULTS.md)

| Comparison | Source to tuned block failures or rate | Relative reduction |
|---|---:|---:|
| Yao A5 at p=0.06, paired at 100 sweeps | 393 to 186 on 100,000 shared shots | 52.7% |
| Yao B2 at p=0.06, paired at 100 sweeps | 255 to 100 on 100,000 shared shots | 60.8% |
| Roffe ordinary BP, largest reduction on the tested source grid, toric d=9 at p=0.02 | 20/137 to 20/275 | 50.2% |
| Wursthorn Toric128 at p=0.015, independent 25-sweep runs | 400/25,037 to 400/33,639 | 25.6% |

Tinelli gave the largest observed reductions among these matched plain-BP source comparisons. The broader studies used different codes, grids and sampling schemes. A separate Roffe-inspired depolarizing Q-BP adaptation had pointwise relative reductions as large as 97.0%. [Yao](../../../data/reproductions/yao-2312-10950-bp4-tuning-p006/fairness_t100/REPORT.md) · [Roffe](../../../data/reproductions/roffe-2005-07016-damping/RESULTS.md) · [Wursthorn](../261120-mja-compare-plain-tuned-and-published-asced-/RESULTS.md)

The workbench’s Tinelli page shows three 100-sweep paired holdout plots, 28 audited error bars and a CSV-exportable 14-row table with counts, discordant pairs, settings and two-sided p-values. Chromium passed all 13 paper-figure checks and the direct Tinelli link loaded at desktop and mobile widths. The research suite reported 189 passes and one existing builder code-family failure for GB126 and Toric128, also present in the starting registry. [Workbench](../../../web/research/index.html)
