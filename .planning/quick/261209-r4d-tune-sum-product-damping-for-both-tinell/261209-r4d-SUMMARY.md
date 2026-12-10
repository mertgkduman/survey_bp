---
status: complete
---

# Tinelli sum-product damping at 100 iterations

The paired CPU campaign screened 16 damping coefficients on 256 shared shots at each of 28 model and circuit/rate combinations. Fresh local selection compared the coarse leaders and neighboring midpoints. The largest finite improvement from choosing a midpoint over the best tested coarse coefficient was 1.02-fold. No point triggered the finer stage.

On independent holdouts, binary block failures fell from 7,646 to 1,255 over 69,632 paired shots. Mixed-DEM failures fell from 3,212 to 1,074 over 75,776 paired shots. Every point improved over undamped sum-product. A 1.5-fold gain from the tested runner-up was excluded by the pointwise paired bound at 20 of 28 points. [Run receipt](../../../data/reproductions/tinelli-2611-26395/damping/run-receipt.json)

The collector verified all 1,136 holdout block receipts and the paired stimulus identities. Independent decodes replayed one holdout block for every point. Six focused kernel tests passed. Both manuscript figures compiled in IEEEtran and the rendered axes and captions were inspected. The canonical CPU kernel supported the required fault priors and alphabet sizes. The Slurm arrays were configured for up to 384 concurrent CPU tasks.

[Results text](../../../texts/tinelli_damped_sumproduct_results.txt) · [LaTeX plot data](../../../texts/tinelli_damped_sumproduct_data.tex)

Research commit 8b3f1c85.
