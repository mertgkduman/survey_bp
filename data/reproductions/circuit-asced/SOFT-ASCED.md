# Single-assignment aSCED on binary circuit DEMs

After a 40-sweep BP probe stalls, the decoder constructs sparse parity rows $A$ over fault coordinates, using the residual detectors and the root BP beliefs to rank coordinates. Row weights may differ within a graph. It adds these rows to the original, duplicate, XOR-overcomplete, or mixed detector graph. Supports use disjoint subsets of nonpivot coordinates of the stacked detector and logical-observable matrices. This gives the affine rows full rank on the kernel of the stacked matrix, so every affine assignment is feasible within every original detector-and-observable class. Every accepted correction is checked on the original detector model.

The all-zero control solves the graph with $Ae=0$ immediately. Inferred policies start with $Ae\oplus u=0$, where each auxiliary bit has zero prior log odds. After the chosen sweep, the controller takes the sign of a score, substitutes that bit exactly, and retains surviving BP edge messages. An interval of zero fixes all bits together. Positive intervals fix one bit at a time. Both routes use one trajectory per group, and choose the minimum prior-weight valid candidate across the groups. The exhaustive control uses the same supports and $2^\Delta$ assignments per group.

| Rule | Sign used for fixation | Order |
|---|---|---|
| BPGD-inspired | Latest auxiliary posterior LLR | Largest magnitude first |
| History | Signed mean auxiliary LLR since the last fixation | Largest magnitude first |
| Beam-inspired history | Same signed history | Smallest magnitude first |
| PriorTilt-inspired | Signed history with a seeded, extrema-derived offset for unstable bits | Largest perturbed magnitude first |

Beam Search uses the signed LLR sum to detect oscillation and branches on its least reliable variable. This study uses its reliability order while making one decision per bit. PriorTilt's original offsets change variable priors inside BP. This adaptation uses the recent positive and negative extrema only to perturb the auxiliary decision score when it is unstable. [BPGD source](https://arxiv.org/html/2312.10950v2) · [Beam Search source](https://arxiv.org/html/2512.07057#S2) · [PriorTilt source](https://arxiv.org/html/2611.13373v1#S3)

## Experiments

The screen ran 45 recipes on each of BB144 X and Z at $p=0.003$ and BB70 X and Z at $p=0.002$. It tested row weights 1, 2 and 4, mixed weights, two through four auxiliary bits, four or eight groups, four redundancy choices, and fixing after one to three sweeps. The screen used 24 archived BP40 stalls per basis. Each rule's recipe minimized total tuning errors, then detector-invalid results and directed work across X and Z. The confirmation used a disjoint set of 64 BP40 stalls per basis and 256 fresh unfiltered Stim shots per basis. The 16-group all-zero follow-up extended the matched four-group bank without changing its prefix. It ran on the same held-out shots for a paired comparison.

On the held-out bank, BB144 used weights $(4,4)$ and BB70 used $(1,1)$, each with 50% additional XOR checks and a 48-sweep per-path cap. The extrema-perturbed rule won the inferred-mode tuning selection on both codes. All 4,224 decisions made immediately after sweep one in the tuning archive set the bit to zero. In these sparse DEMs the first auxiliary beliefs see physical channel messages. A later freeze can incorporate syndrome-conditioned messages.

## Matched comparison

The entries are observable failures followed by warm wall-clock milliseconds per shot, pooled over X and Z. Timing is the sum of the two median basis-level times divided by their total shots. Decode calls include the BP40 probe and affine graph construction. All runs used one CPU thread in the same allocation.

| Code and cohort | All-zero $L=4$ | All-zero $L=16$ | Inferred $L=4$ | Exhaustive $L=4$ |
|---|---:|---:|---:|---:|
| BB144, 128 BP40 stalls | 4 / 116.67 | 4 / 387.96 | 12 / 123.89 | 3 / 452.11 |
| BB70, 128 BP40 stalls | 8 / 46.98 | 5 / 175.85 | 9 / 50.07 | 2 / 177.01 |
| BB144, 512 fresh shots | 7 / 43.37 | 3 / 138.10 | 9 / 47.53 | 2 / 141.79 |
| BB70, 512 fresh shots | 2 / 4.15 | 1 / 9.11 | 2 / 4.54 | 0 / 8.63 |

On the archived stalls, four all-zero graphs ran 3.77–3.88× faster than enumeration on the same graphs. On fresh shots, the 16-group all-zero decoder used 0.974× and 1.055× the exhaustive time for BB144 and BB70 respectively. Both perform 16 affine trajectories per stalled shot. Increasing the zero bank from four to sixteen graphs reduced fresh failures from seven to three on BB144 and two to one on BB70. These low counts leave the true LER gap uncertain.

On BB144, the separately tuned all-zero bank chose weights $(1,2,4)$ and recorded five fresh errors at 46.11 ms per shot. The $L=8$ Beam-inspired arm recorded six errors at 71.51 ms per shot. Widening the selected inferred rule from four to eight graphs changed the fresh counts from nine to eight on BB144 and two to one on BB70. The fresh BB144 counts for PriorTilt, Relay-BP, and Beam Search were all zero, at 76.91, 20.70, and 50.70 ms per shot. The fresh BB70 counts were one, zero, and one, at 5.22, 3.24, and 3.51 ms per shot.

The audit rescored all 96 comparisons against the original detector and observable maps, verified the splitters and fixing times, and reconciled path work. The account CPU limit kept the new arrays pending. The same frozen study ran on an already allocated core, and the duplicate queued jobs were canceled.

- [Implementation](../../../src/bp_registry/circuit/asced_soft.py)
- [Study](soft_circuit_study.py) and [audit](audit_soft_circuit.py)
- [Comparison CSV](soft-study/comparison.csv) and [frozen selections](soft-study/selection.json)
- [Shot ledgers](/hpc/group/pfisterlab/mg551/storage/soft-circuit-asced-261125/existing-allocation) and [Slurm receipts](/hpc/group/pfisterlab/mg551/storage/soft-circuit-asced-261125/jobs.tsv)
