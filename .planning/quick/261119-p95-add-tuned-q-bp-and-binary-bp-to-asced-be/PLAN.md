# BP comparators on the aSCED rate grids

- Add standalone binary BP, tuned binary BP and tuned joint Q-BP on the shared depolarizing-channel grids for GB46, Toric128 and GB126.
- Match the paper's ordinary BP-stage caps. Screen damping and min-sum scale/offset on code-specific training shots, choose on held-out shots, and confirm on fresh common samples across arms.
- Qualify both canonical backends and ledger accounting. Freeze the launch inputs and submit parallel Slurm arrays with separate selection dependencies and a collector.
