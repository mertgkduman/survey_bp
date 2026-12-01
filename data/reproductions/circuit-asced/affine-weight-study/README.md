# Affine row weights for BB70 at p = 0.002

The experiment reuses the nine-round BB70 X- and Z-memory circuits, the undecomposed binary Stim DEM, and the selected recovery recipe. The 40-sweep BP probe, 175 XOR detector checks, 16 groups, two affine rows per group, four assignments per group, two unpinned retries, 240-sweep cap, damping 0.20, min-sum scale 0.80, offset 0.50, and original-prior candidate score are fixed across profiles.

Each weight-one row uses the exact singleton pin from the original recovery decoder. An affine row of higher weight imposes a parity on its selected faults. It retains the singleton anchor and extends it with a prefix of the same reserved fault coordinates across layouts. Supports are disjoint, selected in residual and posterior rank order, and checked for independence modulo the original detector row space. Each layout enumerates both values of both rows. The original detector checks and logical observables determine the outcome. The CUDA kernel uses the canonical update order with the hypothesized parity rows appended.

## Uniform weights

Each screen used 512 BP40 stalls per memory basis. The uniform, mixed, and fraction-refinement screens used disjoint samples. All profiles within each stage share exactly the same draws. Ranking minimizes observable failures, then detector-inconsistent outputs, then directed message updates. The conditional error counts describe recovery on BP40 stalls.

| Uniform weight | Observable failures / 1,024 | Detector mismatches |
|---:|---:|---:|
| 1 | 4 | 2 |
| 2 | 9 | 4 |
| 3 | 10 | 5 |
| 4 | 9 | 4 |
| 6 | 9 | 5 |
| 8 | 10 | 5 |
| 12 | 9 | 4 |
| 16 | 11 | 7 |

Weight one won the uniform screen. Weight two produced the most converged affine paths, 48,536 versus 47,921 under weight one. Its additional converged trajectories did not translate into fewer logical failures on this cohort.

## Weight distributions

The next stage tested uniform weight one against pairs of weights 1 and 2, 4, 8, or 16. The lighter and heavier rows appeared either together in each group or in separate groups. Each mixture used 50% heavier rows. Uniform weight one had three errors. The best genuine mixture, (1,8) in every group, had four.

The refinement evaluated 18 layouts on the third independent cohort, varying the share of weights 4 or 8 among the 32 rows. Heavier rows filled 12.5%, 25%, 50%, or 75% of the layout, either grouped together or spread among the weight-one rows. A three-weight layout was included. The best genuine mixture advanced to fresh confirmation beside the selected uniform arm.

Eight alternating groups with weights (1,8) and eight with (8,8) won the refinement, with three errors versus seven for uniform weight one. This layout used 24 weight-eight rows and eight singleton pins. It fixed six failures and added two on the shared refinement shots.

## Independent paired confirmation

Each of the two distinct layouts decoded 131,072 fresh shots per basis. The uniform winner is the singleton control. LER per cycle is the sum of the two memory failure rates divided by nine. The two basis intervals are exact binomial intervals with at least 95% simultaneous coverage after combination.

| Affine layout | X errors | Z errors | LER per cycle | 95% interval | Mean directed updates per shot |
|---|---:|---:|---:|---:|---:|
| Uniform weight one | 24 | 26 | 4.239e-5 | [2.570e-5, 6.568e-5] | 12.14 million |
| 75% weight eight, 25% weight one | 25 | 33 | 4.917e-5 | [3.106e-5, 7.386e-5] | 13.26 million |

The mixed layout rescued 14 failures and introduced 22 on the paired holdout. The two-sided exact paired test gives p = 0.243. The LER difference remains unresolved, and the mixed layout used 9.3% more directed updates. Uniform weight one therefore remains the preferred setting for this BB70 recovery recipe within the tested family. Detector mismatches totaled 25 for the singleton arm and 24 for the mixed arm. Logical failures on detector-valid outputs increased from 28 to 35 under the mixed layout.

The original singleton recovery matched 64 archived events exactly. The weighted CUDA paths matched the canonical CPU kernel on 128 qualification trajectories, covering both bases, mixed pin-and-parity rows, and uniform parity rows through weight 16. Eighteen CPU regressions and four CUDA regressions passed. The collector independently checked shared inputs, original parity outputs, recorded winners, affine restrictions and work on every confirmation block.

- [Uniform screen](uniform-ranking.csv), [mixed screen](mixed-ranking.csv), and [fraction refinement](fraction-ranking.csv)
- [Frozen choices](choice.json), [confirmation](confirmation.csv), and [paired disagreements](paired.csv)
- [Study driver](../affine_weight_study.py), [audit driver](../affine_weight_collect.py), and [provenance](provenance.json)
- Raw ledgers, frozen code, and Slurm logs: Harvard Dataverse draft release `asced-bb70-weight-261126-harvard-r1`, campaign `asced-bb70-weight-261126`. Follow the [archive download and restore guide](../../../../docs/research-evidence-storage.md#fetch-and-restore-from-harvard-dataverse); draft access requires an authorized account and private token. [Historical plan and selected configurations](../../../../docs/evidence/historical-plans/README.md) are also retained in the repository.
