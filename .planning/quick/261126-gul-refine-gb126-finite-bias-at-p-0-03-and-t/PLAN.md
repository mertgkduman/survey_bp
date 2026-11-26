# GB126 finite-bias refinement

- Reuse the previous GB126 256-graph splitter bank, physical prior, iteration cap, selection policy, and exact pruning.
- At p=.03, screen finite zero log odds from 4.5 to 14 on paired, independently seeded conditional Pauli draws. Allocate extra draws to the weights that contributed most failures in the previous screen, then weight rates by the exact binomial law. Choose the lowest estimated LER, breaking ties with Type I and then proximity to 6.5. Confirm the choice, 6.5, and hard zero on a separate shared unfiltered sample of 262,144 shots.
- At p=.06, replay the archived paired 282 shots with finite bias 14 and hard zero. Repeat on 1,024 fresh paired shots. Measure convergence on identical graph/shot coordinates, total sweeps including capped paths, directed edge updates, and warmed GPU wall time for both complete and exact-pruned decoding.
- At p=.03, time the selected finite bias and hard zero on the first 4,096 holdout shots on the same H200. Verify both decoders reproduce their archived corrections.
- Preserve checksum-addressed experiment inputs and ledgers, independently score original checks and observables, and record confidence intervals, paired differences, and observed resource timing.
