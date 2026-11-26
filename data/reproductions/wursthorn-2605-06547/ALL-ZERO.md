# All-zero aSCED at matched K

All 28 code/rate points stopped on their tenth logical block failure. This campaign retained 7,412,280 fresh depolarizing shots. Logical failure follows the paper's convention and includes both Type I nonconvergence and Type II logical disagreement after convergence. [Paper, simulation results](https://arxiv.org/html/2605.06547v2#S6)

| Code | Rates | All-zero graphs | Exhaustive paper graph count | Retained shots | Type I | Type II |
|---|---:|---:|---:|---:|---:|---:|
| GB46 | 10 | 64 | 16 | 137,619 | 0 | 100 |
| Toric128 | 10 | 256 | 64 | 7,212,861 | 6 | 94 |
| GB126 | 8 | 256 | 64 | 61,800 | 73 | 7 |

The strongest paper settings use Δ=2 and four affine assignments per graph, for K=64, 256, and 256 trajectories respectively. The all-zero settings use K distinct overcomplete graphs with one assignment each. The banks start with the qualified released or reconstructed prefix and use deterministic generated graphs to reach K. GB46 and Toric128 use weight-four splitters. GB126 uses the qualified weight-six reconstruction. The fixed decoder priors and iteration limits are those of each code's overcomplete setting. [Qualified graph bank construction](soft_asced_banks.py)

The candidate selector chooses the smallest Pauli weight, with the first graph winning a tie. The GPU workers reuse a decoded result for repeated measured syndromes. A graph scan can stop when its winning weight equals a certified lower bound from the measured syndrome. A later graph cannot beat that candidate under the selector. The audit checks the stopping certificate, detector and logical outcomes, the selected graph's all-zero constraints, and the exact retained prefix of each seeded stream.

## Comparison with the strongest published curves

Toric128 at $p=0.015$ was the longest point. It reached ten Type II failures after **6,887,067 shots**. The estimated LER was $1.452×10^{-6}$, with an exact 95% interval from $6.963×10^{-7}$ to $2.481×10^{-6}$. The corresponding paper ordinate is $1.300×10^{-6}$.

Twenty-five of the 26 comparable paper ordinates lie within the pointwise all-zero intervals. At GB126 $p=0.06$, the all-zero estimate is $10/282=0.03546$, versus the published $0.01661$, and all ten failures are Type I. Across GB126, 73 of the 80 failures are Type I. Across GB46, all 100 are Type II. The ten-failure stopping rule leaves wide uncertainty, so these pointwise comparisons describe the observed experiment.

GB46 at $p=0.045$ and $p=0.075$ also reached the target. Those rates appear in Figure 2 and the comparison table leaves their K=64 reference cells empty.

- [Full audited comparison](all-zero-grid/comparison.csv)
- [Figure overlays](all-zero-grid/all-zero-paper-grid.pdf)
- [Driver and audit](all_zero_grid.py)
- [Run ledgers and scheduler receipt](/hpc/group/pfisterlab/mg551/storage/asced-allzero-k-261125)
