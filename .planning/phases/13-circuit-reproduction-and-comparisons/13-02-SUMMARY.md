---
phase: 13-circuit-reproduction-and-comparisons
plan: 02
subsystem: circuit benchmarks
requirements: [CEV-03]
---

# Sparse affine parity paths on GPU

The frozen campaign tested 11 arms on BB144 at physical rates 0.004 and 0.005 in both memory bases. Sparse weights were two through four and single-coordinate conditioning supplied the controls. The GPU selected sparse paths in three of the four cases. On independent 256-shot per-case holdouts, the selected aSCED still made more observable errors than each baseline. The independent audit regenerated all Stim holdout observations and validated outcomes on the original DEM. Slurm jobs 62542334–62542338 completed.

[Paired results, code, and audit](../../../data/reproductions/circuit-asced/BP4-RESULTS.md)
