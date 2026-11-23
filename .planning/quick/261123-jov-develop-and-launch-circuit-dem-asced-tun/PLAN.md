# Circuit aSCED implementation and tuning

1. Reuse exact released Stim XZ memory circuits and the BB144 XYZ pair. Preserve the original detector model, observable matrix and fault priors.
2. Implement syndrome-equivalent duplicated and XOR parity rows. Use free DEM fault coordinates for affine subcodes. Compare original, duplicate, XOR and mixed graphs, ensemble widths, update parameters and selection rules.
3. Qualify CPU and CUDA against the existing binary min-sum sweep and independent GF(2) checks. Compare matched archive cohorts on both backends and isolate independent confirmation shots.
4. Overqueue the CPU and H200 screens under Slurm limits. Select per code and DEM mode on held-out syndromes and dispatch the released rate grid for fresh comparisons against PriorTilt, Relay-BP and Beam Search.
