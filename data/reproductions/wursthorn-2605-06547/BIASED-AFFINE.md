# Finite zero bias and paired comparison with regular aSCED

Each GB126 affine row is augmented with a binary variable $u_j$, so $A_j e\oplus u_j=0$. Its prior is $P(u_j=0)=1/(1+e^{-\lambda})$. Both values remain free throughout BP, and convergence requires the full augmented syndrome. The canonical BP4 kernel encodes the bit using two equal-probability Pauli states for each commutation class. The ensemble chooses the converged correction with minimum physical Pauli weight, with a stable first-graph tie rule.

All-zero and finite-bias GB126 use the same 256 overcomplete, weight-six splitter graphs and two affine rows per graph. Regular aSCED uses the first 64 graphs and exhausts the four assignments on each. The comparison fixtures verified that the regular graphs, transforms, channel priors and caps match the original runner for all three codes. A finite-bias toy graph reproduced either bit value under the same log odds when the physical evidence changed.

## Bias tuning

The screen used 10,305 draws stratified by Pauli weight from zero through 27. It tested log odds 0, 1, 2, 2.75, 3.5, 4.25, 5, 6.5, 8, 10, 14, and 20, plus fixed zero. Reweighting each stratum by its binomial mass estimates the error contribution at each physical rate. The omitted weight tail has mass at most $4.28\times10^{-5}$ on the grid. Eligible strongly biased settings start at 2.75 log odds. Selection minimized weighted logical failure, then weighted Type I failure. The held-out confirmation uses independent, unfiltered depolarizing samples.

The screen selected $\lambda=6.5$ for $p=0.03$, 0.04, and 0.05, and $\lambda=14$ for 0.06 through 0.10. These give zero probabilities of about 0.998499 and 0.999999168. The weighted tuning estimates were 0.95% to 3.47% lower than fixed zero. These are tuning observations.

## Paired stopping design

The 28-point paired comparison uses identical seeded physical-error streams for fixed zero and regular aSCED. GB126's biased arm also uses these streams. Each arm stops at its own tenth logical failure. The reported LERs and exact pointwise intervals use each arm's full retained prefix. The paired columns count disagreements on the common prefix ending at the earlier stopping time. The error metric combines Type I nonconvergence and Type II logical disagreement after convergence.

## All-zero and regular aSCED at 28 rates

| Code | Rates | Regular lower estimate | All-zero lower estimate | Tied | All-zero-only failures | Regular-only failures |
|---|---:|---:|---:|---:|---:|---:|
| GB46 | 10 | 7 | 2 | 1 | 19 | 12 |
| Toric128 | 10 | 7 | 1 | 2 | 19 | 4 |
| GB126 | 8 | 7 | 0 | 1 | 17 | 0 |
| Total | 28 | 21 | 3 | 4 | 55 | 16 |

Regular aSCED used 6,161,181 retained shots. The common prefixes total 6,069,631 shots. Both methods used $K=64$ for GB46 and $K=256$ for Toric128 and GB126. The GB46 rates 0.045 and 0.075 have measured comparisons from both decoders. At Toric128 $p=0.015$, all-zero gave $1.452\times10^{-6}$ and regular gave $1.804\times10^{-6}$. On the 5,544,671 common shots, they recorded nine and ten failures, respectively, with a single regular-only failure.

## GB126 finite-bias holdout

Each numeric denominator in the three right-hand columns ends on failure ten.

| Physical rate | Zero log odds | All-zero shots | Biased shots | Regular shots |
|---|---:|---:|---:|---:|
| 0.030 | 6.5 | 49,257 | 74,282 | 97,702 |
| 0.040 | 6.5 | 10,844 | 11,170 | 12,641 |
| 0.050 | 6.5 | 1,145 | 1,180 | 1,180 |
| 0.060 | 14 | 282 | 282 | 282 |
| 0.070 | 14 | 122 | 122 | 132 |
| 0.080 | 14 | 68 | 68 | 109 |
| 0.090 | 14 | 45 | 45 | 79 |
| 0.100 | 14 | 37 | 37 | 40 |

Bias removed one all-zero Type I failure at each of 0.030, 0.040, and 0.050 on their shared prefixes, with zero newly introduced failures. At 0.060 through 0.100 the two decoders agreed on every failure flag on their shared shots. For example, at 0.060 the log odds of 14 still produced a nonzero affine assignment in 88 of 272 converged biased corrections. The observed error estimate for the biased arm matched regular aSCED at 0.050 and 0.060. At 0.050 each decoder alone failed on one shared shot. Ten failures per arm leave substantial sampling uncertainty.

All 28 regular GPU tasks, 13 tuning tasks, and eight biased holdouts finished on H200s. The independent audit checked the seeded streams, original parity and logical scoring, selected affine conditions, and stopping prefixes. Accelerated scans matched complete scans and CPU candidate selection on the short qualification fixtures. New raw ledgers are on shared scratch.

- [28-rate paired results](bias-grid/paired-paper-grid.csv)
- [All eight GB126 holdouts](bias-grid/gb126-biased.csv)
- [Bias sweep](bias-grid/bias-screen.csv) and [frozen choices](bias-grid/selection.json)
- [GB126 bias refinement and paired GPU convergence replay](gb126-bias-refinement/README.md)
- [Comparison curves](bias-grid/paired-paper-grid.pdf)
- [Drivers and audit](bias_grid.py) and [raw ledgers](/work/mg551/asced-bias-match-261126)
