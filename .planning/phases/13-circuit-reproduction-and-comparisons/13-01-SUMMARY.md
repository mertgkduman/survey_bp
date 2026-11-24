---
phase: 13-circuit-reproduction-and-comparisons
plan: 01
subsystem: circuit benchmarks
requirements: [CEV-03]
---

# Paired circuit aSCED experiments

The six-case CPU pilot and the BB144 refinement completed with independently reproduced held-out Stim inputs and scorer results. Separate Slurm stages froze the decoder settings before confirmation. The measurements compare observable mismatches and joint failures on identical BB144, BB70 and GB102 circuit shots. The pilot and refinement use different held-out samples, and the grouped and paper-budget baselines incur different total work.

For BB144 at (p=0.005), the refined grouped decoder recorded 24 and 46 observable failures per 256 X and Z shots. The PriorTilt counts were 5 and 9. Detector inconsistency accounts for 66 of the 70 grouped errors. No reranking of the valid candidate lists can remove the observed errors on these shots. A CUDA data path passed a paired H200 circuit fixture with approximately 2.6-fold speedup for the tested configuration.

The follow-up uses a separate frozen executable and independent seeds on BB144 (p=0.004) and (p=0.005). It controls for splitter weight, ensemble width, update settings and redundancy. Broader circuit reproduction and publication claims remain open.

- [Methods, quantitative results, and replay links](../../../data/reproductions/circuit-asced/BP4-RESULTS.md)
