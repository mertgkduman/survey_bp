---
quick_id: 261203-vko
date: 2026-12-03
status: complete
implementation_commit: 529bc118f651a414712c6681bb1dc9ee9f472163
---

# Publish missing Tinelli ensemble results

The BB72 width chart was present in the shared checkout and missing from the public catalog. The release adds all eight widths and 32 audited points, with at least ten logical errors per point. K=256 observed 10, 10, 10, and 15 errors at p=0.0003, 0.0005, 0.001, and 0.002. [BB72 results](../../../data/reproductions/tinelli-2611-26395/standalone/BB72-TEN-ERRORS.md)

The 24-row fixed-shot width study and 370-row path-allocation study also matched their receipts. The release publishes their compact tables, reports and reproducibility code. Both reports are discoverable from Tinelli’s paper view and include measurements through K=256 for color and surface codes. [Fixed-shot comparisons](../../../data/reproductions/tinelli-2611-26395/standalone/RESULTS.md) · [Path allocations](../../../data/reproductions/tinelli-2611-26395/standalone/FACTORIAL-RESULTS.md)

The public catalog was refreshed from the registered Tinelli generator after verifying the audits. Paper-figure and static release tests passed with the current catalog. Desktop and mobile Chromium verified the eight widths and evidence links. Live Pages reproduced the 32 results and the four K=256 counts in its CSV export. The paired 100-sweep comparison also rendered there. [GitHub commit](https://github.com/mertgkduman/survey_bp/commit/529bc118f651a414712c6681bb1dc9ee9f472163) · [Live results](https://mertgkduman.github.io/survey_bp/web/research/?paper=tinelli-2611-26395-v1#results)
