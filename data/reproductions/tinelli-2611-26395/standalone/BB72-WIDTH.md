# Tuned standalone aSCED on BB72

[Measured BB72 curves, error counts and intervals](BB72-WIDTH-RESULTS.md)

The four Tinelli BB72 Z-memory rates share the audited two-splitter graph bank from the path-allocation experiment. At each rate a single tuned BP control and the nested aSCED widths $K=4,8,16,32,64,128,256$ receive 32 sweeps per path. The affine rows have weight four and each graph contributes four assignments. Candidate selection uses the original detector parity and the minimum negative log categorical prior. The decoders operate without OSD. [Existing graph bank and path-allocation study](FACTORIAL.md)

| Physical noise | Update rule | Damping | Min-sum scale | Min-sum offset |
|---:|---|---:|---:|---:|
| 0.0003 | Sum-product | 0.576684 | | |
| 0.0005 | Sum-product | 0.512401 | | |
| 0.001 | Min-sum | 0.210839 | 1.148472 | 0.360711 |
| 0.002 | Min-sum | 0.342709 | 1.246857 | 0.395445 |

## Physical sampling and validation

The 3,924 physical noise locations each have probability $p$ of a fault. Conditioned on a count $F$, the faulty locations form a uniform subset and each location chooses a uniform nonidentity Pauli permitted by its channel. Joint detector and observable signatures are XORed. The physical sampling table was independently tested on 64 deterministic Stim replays. It agreed within $3.3\times10^{-14}$ with the grouped model on 572 parity moments at each rate. The 16,165 distinct single-fault signatures are exhausted with exact rational multiplicities totaling 58,860. Zero faults are also exact. Counts $F=2$ through 15 and the complete $F>15$ tail use independent draws, paired across all widths. Each stratum contributes its unconditional binomial mass at the target rate.

A candidate certificate can skip later paths when an original-detector-consistent candidate has a cost low enough to exclude all states with three or more changed fault groups. The certificate also checks singles and pairs for every possible competitor with a different logical projection and lower or tied cost. This preserves the block and logical outcomes of the full ensemble. The visited-path count measures the accelerator's work. The qualification compared the shortcut with 28 exhaustive replays and checked 24 shots against the earlier factorial evidence. The event audit independently recalculates the original parities, verifies the nested selections and retains the stop certificate.

## Resolution

The stratified estimate uses every audited shot with its physical stratum's weight. The bounds combine beta-binomial confidence sequences over the strata. Raw failures in a high fault-count stratum can carry very little probability at low rates. The CSV records each contribution and a variance-based effective error count. The resolution flag requires at least ten sampled logical errors, at least ten variance-equivalent errors, and a pointwise upper endpoint no more than twice the estimate.

A second estimate forms an IID conditional stream for $F\ge2$ using a separately seeded sequence of binomially distributed stratum labels, fixed before topping up the required sample counts. Each label advances its independent conditional sequence by one shot. This stream has a single Bernoulli confidence sequence for each width and metric. Its result is multiplied by $\Pr(F\ge2)$ and added to the exact zero- and one-fault contribution.

The paired comparison uses that same stream to count repairs and new failures. Its difference includes the exact change from the zero- and one-fault populations. The confidence sequence combines bounds on the two discordant outcomes.

The prior 400-sweep campaign supplies an additional lower bound. The replay visits every old shot on which any of its four OSD arms emitted the wrong logical outcome. The count of those shots that the current decoder also misses is an intersection over the full prior cohort. Its lower confidence bound also bounds the unconditional error rate from below. The replay uses the standalone decoder and the original old shot denominator. [Prior 400-sweep study](../followup/deep-400-results.md)

At the two lowest rates, a targeted sample conditions on three physical fault locations connected through shared detector support. It draws centered wedges uniformly and accepts triangles with probability one third, so every connected triple has equal probability. The connected triple count and binomial three-fault probability give its unconditional mass. [Three-fault outcomes](bb72-width-three-fault.json)

The evidence root is `/work/mg551/nbdem-bb72-width-precision-261203`. The verified archive retains the frozen input and code inventories, job IDs, physical sampler, candidate traces and audit receipts. [Archive locator and checksums](bb72-width-archive.json)
