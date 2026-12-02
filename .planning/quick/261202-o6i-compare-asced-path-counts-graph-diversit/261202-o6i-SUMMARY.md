# Matched aSCED path allocation on Tinelli circuits

Completed a fresh standalone BP and OBP comparison for surface d5, color d5 and BB72. Fourteen circuit and noise pairs each used 1,024 shared Stim shots. Weight-four graphs covered two, four and six affine rows wherever the path budget allowed, through 64 paths at every rate and 256 at the three high-rate anchors. The anchors add matched weight-six arms through 64 paths. Every path used a cap of 32 sweeps.

- Verified 14 frozen graph banks, 1,472 sealed path tiles and 224 audited case, family and block tiles. The final collector produced 370 measurements and 1,027 paired contrasts.
- At 16 paths, one four-splitter graph yielded fewer block failures in 18 of 28 comparisons against four two-splitter graphs. At 64 paths, sixteen two-splitter graphs tied or beat both deeper allocations at all 28 circuit, rate and family combinations. At least ten wrong logical predictions were observed in 92 measurements.
- Verified both rendered figures against the final receipt. The mixed-model splitter geometry introduced 4-cycles on some graphs. A second graph checker reconciled 36 first-graph cycle counts. Seventeen targeted decoder and audit tests passed.
- Results, figures, resolution, geometry and the archive locator are indexed in the [experiment report](../../../data/reproductions/tinelli-2611-26395/standalone/FACTORIAL.md).
