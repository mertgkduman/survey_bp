# Soft virtual affine bits at code capacity

Published aSCED solves $2^Δ$ BP paths per splitter graph, one for every virtual syndrome. This adaptation gives each affine row an auxiliary bit. For measured stabilizer syndrome $s$, physical error $e$, and splitter rows $A$, the decoder solves $He=s$ and $Ae⊕u=0$. The overcomplete graph applies the released row map $M$ to the equations, so auxiliary bit $u_j$ attaches to every row indexed by its column of $M$. Each auxiliary bit starts with prior $P(u_j=0)=P(u_j=1)=1/2$. [Wursthorn et al., Section V](https://arxiv.org/html/2605.06547v2#S5)

At each scheduled fixation the decoder takes the sign of the BP marginal log odds. It substitutes the chosen bit exactly, XORs its contribution into the check targets, and carries over messages on surviving edges. A tentative correction can be accepted as soon as every bit is fixed and the correction fits all hard checks. The released overcomplete graph, canonical BP4 sum-product profile, and original-syndrome and logical evaluation are shared with enumeration. Candidate selection uses minimum Pauli weight. Each augmented graph uses one soft trajectory. [Implementation](../../../src/bp_registry/quaternary/asced_virtual.py)

## Fixing frequency and controls

Twelve schedules used 256 shared tuning shots per case. The first fix ranged from one to six sweeps. The grid included fixing all at once and fixing one bit every one or two sweeps, with different bit orders. Selection minimized Type I failures, then total failures, then directed edge updates. Each frozen setting ran on 4,096 fresh matched shots. The controls were all affine bits zero from the start, all affine bits fixed to zero on the same schedule, and exhaustive enumeration on the same graph bank.

| Code and graph | Fix sweeps | Soft errors | Hard-zero errors | Staged-zero errors | Enumerated errors | Soft CPU speedup |
|---|---|---:|---:|---:|---:|---:|
| GB46 ordinary, (p=0.06), Δ=2 | 1, 1 | 356 | 357 | 356 | 252 | 7.67× |
| GB46 overcomplete, (p=0.06), Δ=2 | 1, 1 | 26 | 40 | 42 | 16 | 13.03× |
| GB46 overcomplete, (p=0.06), Δ=4 | 1, 3, 5, 7 | 64 | 1,389 | 1,727 | 27 | 20.27× |
| Toric128 overcomplete, (p=0.075), Δ=2 | 2, 4 | 108 | 104 | 109 | 61 | 4.48× |

The soft variant used four paths for the Δ=2 cases and one for Δ=4, compared with 16 for enumeration. CPU timings cover warm decoding including syndrome mapping and candidate selection, with graph setup and first-call compilation excluded. All arms ran in the same process and allocation within each shard. Directed edge updates, including auxiliary-bit edges until substitution, are independently reconciled from the ledger.

The winner on ordinary GB46 inferred zero for every virtual bit. On overcomplete GB46 with four virtual bits, soft inference reduced detector-inconsistent outcomes from 217 with hard zero and 1,663 with staged zero to two. The remaining 62 soft failures were logical errors in detector-consistent corrections. This distinguishes the improvement from a change in warm-up time or stopping policy alone.

- [Tuning and holdout design](/hpc/group/pfisterlab/mg551/storage/asced-virtual-code-capacity-261124/design.json)
- [Selected schedules and all tuning arms](/hpc/group/pfisterlab/mg551/storage/asced-virtual-code-capacity-261124/selection.json)
- [Audited matched holdout, intervals and work](/hpc/group/pfisterlab/mg551/storage/asced-virtual-code-capacity-261124/report.json)
- [Slurm receipts](/hpc/group/pfisterlab/mg551/storage/asced-virtual-code-capacity-261124/job-ids.tsv)

## Wider ensembles with one trajectory per graph

The follow-up retained the same fixing schedules. An independent 4,096-shot sample per case compared the original soft bank against two wider banks of released splitter graphs. The enumerated control remained the original 16 paths. The additional width tests isolated graph diversity without adding assignment branches within any graph.

| Code and graph | Soft paths | Soft errors | Enumerated errors | Soft CPU speedup | Soft Type I |
|---|---:|---:|---:|---:|---:|
| GB46 ordinary, Δ=2 | 8 | 316 | 266 | 3.79× | 315 |
| GB46 ordinary, Δ=2 | 16 | 285 | 266 | 1.89× | 284 |
| GB46 overcomplete, Δ=2 | 8 | 22 | 24 | 6.26× | 0 |
| GB46 overcomplete, Δ=2 | 16 | 21 | 24 | 3.15× | 0 |
| GB46 overcomplete, Δ=4 | 2 | 32 | 25 | 9.26× | 0 |
| GB46 overcomplete, Δ=4 | 4 | 24 | 25 | 4.62× | 0 |
| Toric128 overcomplete, Δ=2 | 8 | 85 | 57 | 2.15× | 33 |
| Toric128 overcomplete, Δ=2 | 16 | 69 | 57 | 1.07× | 14 |

Overcomplete GB46 gave similar observed error rates to enumeration with eight soft paths at Δ=2 and four at Δ=4. Both selections had zero convergence failures. The paired disagreement counts were 4 soft-only versus 6 enumeration-only failures at Δ=2, and 10 versus 11 at Δ=4. These are matched code-capacity point estimates. The study leaves curve-level equivalence and generalization to other rates open.

All 48 tuning, 32 first-holdout and 32 wider-holdout workers exited successfully. The enumerated runner matched the original reproduction on candidates, winners, convergence and sweeps across 512 path results from the released graphs. The tests also verified exact conditioning and a toy example whose inferred bit switches from zero to one after the second sweep.

- [Audited wider holdout](/hpc/group/pfisterlab/mg551/storage/asced-virtual-wide-261124/wide-report.json)
- [Wider Slurm receipts](/hpc/group/pfisterlab/mg551/storage/asced-virtual-wide-261124/job-ids.tsv)
- [Benchmark and replay driver](asced_virtual.py)
