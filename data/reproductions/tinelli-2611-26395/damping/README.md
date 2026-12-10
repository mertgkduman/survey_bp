# Sum-product damping at 100 iterations

This study uses the three Tinelli Figure 3 circuits at their 14 published noise settings. Each setting has a Stim binary DEM and a split–merge–regroup DEM. All decoders use plain flooded sum-product, scalar variable-to-check damping, and a 100-iteration limit. The damping coefficient delta weights the previous scalar message. The undamped comparison uses delta equal to zero.

The block-failure objective includes either a detector mismatch or a wrong logical observable. Ledgers record both events and the executed iterations for every decoded shot. Each stage has a distinct Stim stream. Every coefficient and both DEMs use the same shot identities within each circuit, rate, and overlapping block. The collector checks block hashes, sample identity, and iteration caps. The worker independently evaluates each candidate against its original detector and observable maps.

## Sampling and stopping

- The first 256 shots screen 16 coefficients between 0 and 0.95.
- The local stage evaluates promising coefficients and their neighboring midpoints on 512 or 1,024 fresh shots. It ranks settings by block failures, then executed iterations, then the coefficient.
- A 512-shot finer stage is eligible when a new midpoint improves on the best tested coarse coefficient by more than 1.5-fold and at least six failures were observed for the coarse coefficient in the local stage.
- The holdout uses 2,048, 4,096, or 8,192 fresh shots per point, with the sample size fixed from the selection counts. The default, selected coefficient, and runner-up share these shots. Exact pointwise binomial intervals characterize the failure probabilities. For the selected and runner-up pair, the one-sided paired bound tests whether a 1.5-fold improvement is still compatible with the observed disagreements and common failures.

The cluster run is at `/work/mg551/nbdem-sp-damping-261209`. It stores the frozen source and input checksums, stage plans and seeds, job IDs, candidate ledgers, and reduced tables. The authors' circuits and DEM producer come from the qualified [Tinelli inputs](../followup/inputs.sha256). The original Figure 3 control and published points are documented in the [reproduction protocol](../README.md).

[Coarse screen](screen.csv) · [Local selection](local.csv) · [Paired holdout](holdout.csv) · [Run receipt](run-receipt.json)

To run an individual block, call [run_block.py](run_block.py) with the parameters in its stage TSV. The `--audit` flag regenerates the stimuli and all decoded outcomes of that block. The [controller](campaign.py) assembles the plans in the order `screen`, `local`, `fine`, and `confirm`. After running each plan with the [Slurm launcher](submit.sh), invoke the next controller step. The `finish` action verifies the holdout blocks and writes `final.csv`. The [manuscript generator](write_texts.py) accepts that file and the reduced screen via `--results` and `--screen`.
