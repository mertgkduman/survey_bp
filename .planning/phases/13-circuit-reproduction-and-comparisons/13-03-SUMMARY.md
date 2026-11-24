---
phase: 13-circuit-reproduction-and-comparisons
plan: 03
subsystem: circuit decoding
requirements: [CEV-03]
---

# Detector-validity-gated aSCED and PriorTilt

The hybrid ran one grouped BP4 attempt and at most three affine attempts, then invoked PriorTilt only after detector-invalid outcomes from all prefix attempts. On fresh BB144 X/Z memory inputs there were 37/31 hybrid observable errors and 35/31 PriorTilt errors across 1,024 shots per basis. The directed-update ratios were 0.830 in X and 0.930 in Z. The result supports similar observed accuracy at lower message counts for these circuit settings. Statistical equivalence and wall-clock speedup require separate evidence. Slurm jobs 62549193 and 62549209 completed.

[Held-out evidence and replay](../../../data/reproductions/circuit-asced/BP4-RESULTS.md)
