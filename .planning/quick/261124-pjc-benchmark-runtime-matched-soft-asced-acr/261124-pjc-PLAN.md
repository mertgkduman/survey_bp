# Runtime-matched soft aSCED over the paper grid

1. Define the auxiliary-bit method and the distinct meanings of K, L and Δ for exhaustive and soft aSCED. Keep memory linear in the graph size during virtual-bit substitution. Qualify the new implementation against the existing kernel and retained aSCED program.
2. Bind every curve in Figures 2–5, including the convergence ratio and published vector discrepancies. Use the strongest published aSCED configuration as the timing reference for each code. Compare Δ=2 and Δ=4, with one BP trajectory per splitter graph and deterministic qualified extensions of the graph bank.
3. Calibrate the soft graph count on independent shots for each code, physical rate and Δ. Measure both decoders in the same single-core allocation with warm graph setup and probes. Freeze the count before paired holdout, and retain the measured time ratio and uncertainty rather than assuming equal runtime.
4. Recompute the output metrics from the retained shot ledger. Produce machine-readable tables and standalone figures over the full paper grid, including exact interval limits for zero counts.
