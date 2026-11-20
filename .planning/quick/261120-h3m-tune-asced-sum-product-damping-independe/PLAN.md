# Tune sum-product damping inside OBP4-aSCED

1. Add an explicit V2C damping override to the existing experiment driver. Retain the graph, prior, path order, first-minimum selection and per-path cap. Check the original ledgers to identify the control setting.
2. At one anchor per code, screen seven damping values on 8,192 matched shots. Evaluate the incumbent and the two strongest challengers on 16,384 fresh matched shots. Rank by block failures and break exact ties by total BP sweeps.
3. Freeze the winner per code and evaluate its strongest published ensemble at every rate in the corresponding figure. Reuse the original physical shot stream for pairing and retain the production stop of 400 failures or 1,000,000 shots. Reuse the original result if the incumbent wins.
4. Verify the protocol on the released inputs, freeze the implementation, and submit 20-CPU Slurm tasks with per-code dependencies and a final ledger audit.
