# BB144 aSCED tuning pilot

The original BB144 mixed-DEM study selected BP controls using single-path results. The ensemble used two weight-four rows from one random bank. This pilot varies the BP kernel and the affine geometry while keeping the circuit, grouped fault probabilities, and original-problem scoring fixed.

Development uses 64 shots per rate, half ordinary and half selected by single-path sweep count. The next stage uses 128 independently sampled unfiltered shots per rate to compare the 3 × 3 cross of the original settings and the two highest-ranked alternatives on each axis. Confirmation uses 2,048 new paired shots per rate at 0.003 and 0.005. Its four arms are the frozen baseline, the selected joint settings, and both components of the selected joint settings tested separately. It scores nested K = 16 and 64 at 60 sweeps per path. All assignments are executed. Directed check and variable messages record realized work.

The source-bound plan stores the tuning inputs, seeds and all graph banks. A separate GF(2) implementation verified affine rank modulo the detector and logical row spaces. At both rates the separated weight-four bank added zero detector 4-cycles, compared with 0.15625 on average per row in the legacy bank. The original affine worker and a manual replay agreed on all eight path candidates, choices, scores and work at 0.003. Original-space scoring and path accounting passed the smoke tests at both physical rates and depths of one through three.

The complete sequence from freezing inputs through confirmation also passed with small cohorts on the actual 0.003 circuit. The nonbinary DEM regression suite passed all six tests.

Twelve of thirteen development settings at 0.005 have verified results at K = 16. The original settings had 26 logical block failures in 64 shots at 46.71 million directed messages per shot. Damped min-sum on the original bank had 25 failures at 47.15 million messages. The separated weight-four, depth-three bank with the original BP parameters also had 25 failures, at 48.56 million messages. Those two variants had seven and six failures on the 32 ordinary development shots, respectively, compared with four for the original settings. All observed logical failures occurred on detector-invalid outputs across these development settings. The sample deliberately includes hard shots and is suitable for screening.

The screen, selection, and confirmation arrays and their collectors are submitted. The first array is waiting for cluster CPU slots and can reuse the twelve independently checked development ledgers. Confirmation results will appear after every ledger passes independent original-space projection and paired-count reconciliation. The run targets exploratory tuning and reports the ten-failure coverage separately.

- [Development results at 0.005](/work/mg551/bb144-opt-261204.5dikWg/development-p005-preview.csv)
- [Frozen plan](/work/mg551/bb144-opt-261204.5dikWg/run/plan.json)
- [Slurm job IDs](/work/mg551/bb144-opt-261204.5dikWg/jobs.tsv)
