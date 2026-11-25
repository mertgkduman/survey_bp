# Runtime-matched soft aSCED

Soft aSCED assigns an unbiased auxiliary bit to each affine splitter. Let $H$ be the measured stabilizer checks, $s$ the measured syndrome, $A_ℓ$ the Δ splitter rows for graph ℓ, and $e$ a Pauli error. The augmented equations are $He=s$ and $A_ℓe⊕u=0$. Overcomplete row map $M_ℓ$ carries both the measured targets and the virtual-bit incidences into the working graph. A virtual bit starts with prior 1/2 for each value and receives the usual BP check messages.

After the specified number of completed sweeps, the controller fixes a live bit to the sign of its posterior log odds, with zero selected on a tie. It fixes the most confident live bit first and can fix several at the same sweep. The implementation absorbs the chosen value into the hard check targets and preserves the messages on surviving edges. It stores the physical and initially augmented graphs and compacts the active graph after substitution. A trajectory succeeds when its correction satisfies the fully fixed working checks. The selection rule chooses the lowest Pauli weight among valid candidates, keeping the earliest graph on an exact tie. An independent evaluator uses the original checks and logical observables.

With $L$ splitter graphs, soft aSCED runs $K=L$ trajectories. Exhaustive aSCED runs $K=L×2^Δ$. Increasing Δ in soft aSCED changes the augmented edges and fixing work but leaves the number of trajectories at fixed $L$ unchanged. It can also affect BP convergence, so the time penalty depends on the code, rate and graph. [Published aSCED](https://arxiv.org/html/2605.06547v2#S5) · [Soft-aSCED implementation](../../../src/bp_registry/quaternary/asced_virtual.py)

## Benchmark design

The comparison covers the 23 published series and 201 digitized ordinates in Figures 2–5. All 28 distinct code/rate combinations appearing in those panels are included. The replayed timing references are the lowest published aSCED curves in their respective LER panels. GB46 uses overcomplete K=64 and Toric128 and GB126 use overcomplete K=256. All three reference arms use Δ=2. GB126 uses the repository's qualified weight-six reconstruction. The published vector values, measured reference, and soft results have separate provenance. The BP4 series labeled GB46 in Figure 2 matches the released Toric128 values and is shown as plotted. [Paper curves](https://arxiv.org/html/2605.06547v2#S6) · [Figure 2 source audit](../../../.planning/phases/11-quaternary-reproduction-and-comparisons/11-18-EVIDENCE.md)

The soft curves use Δ=2 and Δ=4. Each available author bank starts with its released graphs. The GB126 Δ=2 bank starts with the previously qualified weight-six reconstruction. Additional graphs are deterministic adaptations using new sparse independent splitters and qualified full-rank row maps. GB46 and Toric128 retain 800 and 384 overcomplete rows respectively. GB126 retains 126. Every admitted map is checked against its original and extended parity equations. The splitter syndromes restricted to the stabilizer span have rank Δ, so they partition each original stabilizer coset into equal-cardinality parts. The new graph bank is a defined experimental choice with a distinct provenance from the author release.

For each physical rate, 32 calibration shots are decoded by the exhaustive reference and by progressively wider soft prefixes. For each Δ, the frozen $L$ minimizes the difference from the measured exhaustive warm wall time. The final accuracy and runtime ratios use 2,048 fresh matched shots per rate. Within each shard every arm runs on the same allocated CPU. Timing includes syndrome mapping, BP and candidate selection, and excludes graph setup and compilation. Holdout arm order is rotated. The equal-$L$ traces compare the two soft dimensions on the reference's graph count. These comparisons use schedules chosen per code and dimension, each recorded in the design. Zero-error LERs are shown with interval upper bounds. The Type I fraction is undefined when there are no errors.

| Code | Δ=2 fixing sweeps | Δ=4 fixing sweeps | Exhaustive $L$ | Exhaustive $K$ |
|---|---|---|---:|---:|
| GB46 | 1, 1 | 1, 3, 5, 7 | 16 | 64 |
| Toric128 | 2, 4 | 2, 4, 6, 8 | 64 | 256 |
| GB126 | 1, 2 | 1, 3, 5, 7 | 64 | 256 |

- [Certified bank builder](soft_asced_banks.py)
- [Calibration, execution and audit](soft_asced_curves.py)
- [Figure renderer](plot_soft_asced.py)
- [Frozen run design](soft-asced-grid/design.json)
- [Slurm receipts](/hpc/group/pfisterlab/mg551/storage/soft-asced-paper-grid-261124/jobs.tsv)

## What changing Δ costs

The same-graph control takes 16 identical physical Δ=4 graphs per code. For the two-live-bit arm, the other two virtual bits are substituted as zero at initialization. The two early arms fix every live bit after one sweep. The four-bit staged arm uses the main study's staged schedule. Each comparison used 512 fresh shots and shared the same CPU within each shard.

| Code and rate | Four early bits / two early bits | Four staged bits / four early bits |
|---|---:|---:|
| GB46, 0.060 | 0.981× | 1.47× |
| Toric128, 0.075 | 1.004× | 1.19× |
| GB126, 0.060 | 0.998× | 0.52× |

Under identical physical graphs and earliest fixation, doubling the virtual-bit count changed warm runtime by at most 2% in these three probes. Delaying fixation increased elapsed time on the GB46 and Toric128 probes, and reduced it on GB126 by helping BP converge sooner. The main Δ=2 and Δ=4 families also have different physical graph constructions. Their equal-$L$ runtime ratios include all of those effects.

- [Same-graph fixation-cost audit](soft-asced-grid/delta-cost-audit.json)
- [Bitwise sparse-substitution replay](/hpc/group/pfisterlab/mg551/storage/soft-asced-paper-grid-261124/streaming-equivalence.json)

## Full-grid results

The final audit covered 57,344 independent physical error samples across 28 rates. The median soft/exhaustive runtime ratio was 1.001×. Forty-seven of 56 configurations came within 10% of the reference and 53 within 15%. The full range was 0.827× to 1.175×. On GB126 at $p=0.060$, Δ=4 used 712 soft graphs and had the largest overrun at 1.175×. Widening improved the observed failure count over equal $L$ in 38 configurations, tied in 17, and increased it in one. Against exhaustive at the calibrated budget, observed counts were lower in three, tied in 18, and higher in 35.

| Code | Soft Δ=2 $K$ range | Soft Δ=4 $K$ range | Main Δ=4 / Δ=2 time at equal $L$ |
|---|---:|---:|---:|
| GB46 | 68–121 | 35–44 | 3.53–5.44× |
| Toric128 | 246–382 | 208–253 | 1.09–1.83× |
| GB126 | 286–813 | 274–1,050 | 0.76–0.99× |

| Code and rate | Exhaustive failures, $K$ | Soft Δ=2 failures, $K$, time ratio | Soft Δ=4 failures, $K$, time ratio |
|---|---:|---:|---:|
| GB46, 0.060 | 5, 64 | 4, 92, 0.98× | 5, 41, 1.01× |
| Toric128, 0.075 | 10, 256 | 10, 264, 1.00× | 9, 224, 1.02× |
| GB126, 0.050 | 11, 256 | 12, 562, 0.92× | 11, 799, 1.01× |
| Toric128, 0.150 | 580, 256 | 642, 258, 1.06× | 654, 227, 1.01× |
| GB126, 0.100 | 651, 256 | 720, 286, 0.94× | 691, 274, 0.89× |

Each row uses 2,048 shared errors. On GB126 at $p=0.050$, extending the Δ=4 prefix from 64 to 799 graphs reduced failures from 15 to 11. The wider prefix ran 3.12 times as many trajectories as exhaustive and returned the same number of failures at 1.01 times the elapsed time. Each decoder failed on two shots the other decoded correctly. At the highest Toric128 and GB126 rates, widening helped both soft dimensions and exhaustive aSCED still had fewer failures. At rates with zero observed failures, the 95% interval has an upper bound of $1.80×10^{-3}$. The comparison has limited power on those rare-error points.

At GB126 rates 0.030, 0.040, and 0.050, the initial 768-graph bank constrained calibration. Both dimensions were recalibrated and evaluated using banks with 1,536 admissible graphs and an identical initial prefix. Two GB126 $p=0.060$ shards hit their time limit. The selected replacements used the same shot seeds and frozen code on the common partition. [Extended-bank manifest](soft-asced-grid/gb126-extension.json)

- [Figures 2–5 overlays](soft-asced-grid/soft-asced-paper-curves.pdf)
- [Runtime and graph counts](soft-asced-grid/soft-asced-runtime.pdf)
- [Paired results and timings](soft-asced-grid/results.csv)
- [Comparisons for every published point](soft-asced-grid/paper-curve-comparison.csv)
- [Audited result and shot archive index](/hpc/group/pfisterlab/mg551/storage/soft-asced-paper-grid-261124/recovered-final/results.json)
- [Budget-matched BP policy companions for the same grid](../paper-policy-companions/README.md)
