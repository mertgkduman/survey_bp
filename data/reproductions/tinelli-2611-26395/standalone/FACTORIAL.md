# aSCED path allocation on mixed-alphabet circuit models

Wursthorn et al. compare increasing the number of distinct check matrices with increasing the number of affine assignments per matrix. This study transfers that comparison to Tinelli's surface d5, color d5 and BB72 memory circuits. Here $K=L2^\Delta$, $L$ is the number of augmented graphs, and $\Delta$ is the number of independent affine rows on each graph. [aSCED, Sections V and VI-A](https://arxiv.org/html/2605.06547v2#S6.SS1) · [Tinelli circuits](https://arxiv.org/html/2611.26395v1#S5)

## Findings

- With weight-four rows and $K=16$, one graph with four splitters reduced block failures relative to four graphs with two splitters in 18 of 28 rate and BP-family comparisons. It tied in seven and increased failures in three. Across these comparisons it produced 135 fewer detector failures and 52 more detector-consistent logical failures, for 83 fewer block failures.
- At $K=64$, the 16 graphs with two splitters beat four graphs with four splitters in 13 comparisons and one graph with six splitters in 17. The other comparisons tied. The two-splitter configuration beat both deeper alternatives on all six high-rate circuit and family pairs. Replacing weight four with weight six at $K=64$ reduced block failures in 12 of 18 anchor comparisons, with three ties and three increases.
- Growing the two-splitter ensemble from 64 to 256 paths further reduced color d5 block failures from 31 to 15 with BP and from 22 to 12 with OBP. BB72 OBP fell from 17 to 2. Both surface ensembles changed by at most two failures. The 256-path ensembles used roughly four times as many directed messages as the 64-path ensembles at these anchors.
- The study resolved ten wrong logical predictions in 92 of 370 rows. All BB72 rows observed fewer than ten. Zero BB72 BP block failures in 1,024 shots at $K=256$ with two splitters still allows a pointwise 95% upper limit of 0.36%.

[Measured curves, counts and paired comparisons](FACTORIAL-RESULTS.md)

## Design

| Total paths $K$ | $L$ with $\Delta=2$ | $L$ with $\Delta=4$ | $L$ with $\Delta=6$ |
|---:|---:|---:|---:|
| 4 | 1 | | |
| 8 | 2 | | |
| 16 | 4 | 1 | |
| 32 | 8 | 2 | |
| 64 | 16 | 4 | 1 |
| 128 | 32 | 8 | 2 |
| 256 | 64 | 16 | 4 |

Weight four and $K\le64$ cover all 14 published circuit and noise pairs. The high anchors extend weight four to $K=256$ and add a matched weight-six comparison through $K=64$. Every row uses 1,024 fresh shared shots, eight unfiltered 128-shot Stim blocks per rate. The sample seed is independent of the earlier screen and confirmation cohorts. Every path can use 32 sweeps and inherits the frozen earlier BP settings for that circuit and rate. The ordinary and overcomplete BP controls use the same cap. There is no OSD or hybrid fallback.

At each rate, the matched graph families carry the same affine rows. The default ordinary graph has the original checks. The overcomplete graph adds the earlier frozen sparse detector XOR checks. Each graph for $\Delta=4$ extends its two-row prefix, and $\Delta=6$ extends the four-row prefix. The same support prefixes are used across rates of a circuit. The nonzero coordinates across a graph's affine rows belong to distinct fault groups. An independent GF(2) check verifies independence modulo the joint detector and observable row space, which guarantees that every old logical class admits all assignments. This is a circuit adaptation of the paper's splitter experiment.

The paper selects rows to avoid adding Tanner 4-cycles. The mixed-model graph banks preserve the earlier splitters and can introduce 4-cycles. The geometry table measures those cycles against the unaugmented BP or OBP graph for every tested prefix at the three anchors. [Graph geometry](factorial-geometry.csv)

The standalone decoder picks the lowest negative log joint prior among the terminal candidates that match the original detector syndrome. Path order breaks ties. If every candidate misses the detector syndrome, the first affine path supplies the emitted estimate. A zero syndrome uses only assignment zero of the first graph. Equal detector inputs share computation within a block. The ledgers retain the individual logical outcomes and count the BP work of each decoded path for every shot. The reported work is the number of directed updates. The segmented, deduplicated runs do not measure decoder latency.

The primary paper-style response is block failure, the union of detector mismatch and a wrong logical prediction. We also report wrong logical predictions on all emitted outputs, detector mismatch, and logical failure among detector-consistent outputs as a joint event on the same denominator. Matched contrasts show how many failures each arm repairs or adds when doubling the path count or changing the allocation at fixed path count. Individual intervals are exact binomial intervals on the fixed cohorts. Paired tests and intervals are pointwise. The tables retain the observed counts so that the resolution of each comparison is visible.

## Execution and audit

The production root is `/work/mg551/nbdem-asced-factorial-v2-261202`. It contains the frozen inputs, counted graph banks, immutable per-tile ledgers, auditor receipts and Slurm IDs in `jobs.tsv`. Array 63161413 decoded the paths. Arrays 63161414 and 63164378 ran the same frozen auditor, which independently reconstructs the matched Stim samples, checks every original and affine parity, rescans every nested prefix and checks the BP message work. The collector checks the complete case, family and block grid. [Evidence archive](factorial-archive.json)

To replay, freeze the qualified source circuits, grouped-model producer and standalone scripts with `freeze.py`. Use the frozen `factorial.py ROOT prepare` to build the banks, `factorial.py ROOT tasks` to enumerate the tiles, and `factorial_audit.py ROOT banks` to verify the banks. Run `factorial-worker.sh ROOT PYTHON work` as a Slurm array indexed by `factorial-work.tsv` and its `audit` mode indexed by `factorial-audit.tsv`. After all audits succeed, run `factorial_report.py ROOT` using the same frozen package and local Python environment.
