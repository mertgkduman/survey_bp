# Test BP-inferred affine virtual bits at code capacity

1. Attach unbiased auxiliary bits through the certified affine syndrome map. Infer their values from the canonical BP4 posterior and eliminate each variable exactly when it is fixed. Carry the surviving messages forward.
2. Compare confidence-ordered and simultaneous fixes starting at sweep one, delayed fixing, and hard-zero and staged-zero controls. Verify immediate conditioning against the existing aSCED path for every fixed assignment.
3. Tune using nonconvergence first and total failures second on separate samples. Evaluate the frozen setting against exhaustive aSCED using matched released GB46 and Toric128 cases. Retain per-shot logical outcomes, work, and virtual-bit histories.
4. Use a new holdout to compare wider banks of released splitter graphs using the frozen fixing schedules. Measure the accuracy trade-off while still taking one soft trajectory per graph.
