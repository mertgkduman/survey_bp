---
quick_id: 261210-jg8
status: in_progress
---

# BB72 K=256 paired binary and mixed DEMs

Qualified the binary arm on the 432-detector, 12-observable BB72 Z-memory circuit at all four released rates. The run reuses the fresh IID portion of the audited mixed-alphabet stream. Existing mixed samples, parameters and likelihood-certificate evidence are bound to the replay. Binary tuning and affine graph parameters are recorded on the aSCED branch.

An exact-stratum validation found an integer overflow in the denominator of the one-fault weights. Commit `c6775cfd` corrected the weighting, preserved the original audit receipts, and rechecked the binary witnesses. The exact masses now sum with the sampled stratum to one at each rate, with zero logical errors in the exact strata for both arms.

The first 4,096 draws at `p=0.002` were independently audited in 128 slices. Binary had three logical errors and mixed had two. The paired 95% confidence sequence includes zero. The full four-rate stopping audit is active under Slurm supervisor `63661608` in `/work/mg551/bb72-dem-k256-261210`. Figure generation is queued under `63662742` after all four audit receipts.

[Protocol and preliminary results](../../../data/reproductions/tinelli-2611-26395/standalone/BB72-PAIRED-DEM.md)
