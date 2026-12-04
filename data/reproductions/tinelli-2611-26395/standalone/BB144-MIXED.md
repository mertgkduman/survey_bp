# BB144 mixed-alphabet detector decoding

The comparison uses the released 12-round BB144 Z-memory circuits at physical noise rates 0.001, 0.002, 0.003, 0.004 and 0.005. The mixed detector model has 936 detectors, 12 logical observables, 6,840 binary fault groups and 936 four-state fault groups at each rate. The unit of logical error probability is one 12-round memory shot.

All arms use the same mixed detector model and the canonical scalar-message kernel. The controls are default sum-product BP and independently tuned BP. The aSCED arms run the tuned kernel at nested widths \(K=4,8,16,32,64,128,256\). Each path has a cap of 32 sweeps. Each affine graph has two weight-four rows, with one coordinate per categorical group and independent rows modulo the joint detector and logical rowspace. Eligibility and logical errors use the original detector and observable maps. Candidate likelihoods use the original categorical priors. All arms are standalone.

Each noise rate uses separate screening, training, selection and confirmation seeds. Selection ranks policies by wrong logical observations, then block failures, then directed-message count on the independent selection shots. A block failure is either a detector mismatch or a wrong logical observation. The independent physical qualification compares Stim fault replays and parity moments with the mixed model. The decoder qualification checks the nested path outcomes against the full canonical search.

Confirmation uses fresh independent Stim shots shared by all arms at a given rate. Each rate retains the first chronological common prefix in which every arm has at least ten wrong logical observations. Outcomes, terminal candidates and per-path work are sealed before advancing the prefix. The audit regenerates shot inputs, checks original parity projections and selected paths, and reproduces the exact stopping shot.

## Audited stopping counts

All five rates passed the outcome and exact-prefix audits. At 0.001, the tenth K=256 logical error was independently replayed at the stopping shot of 6,591,323.

| Physical noise | Shots | Default BP | Tuned BP | K=4 | K=8 | K=16 | K=32 | K=64 | K=128 | K=256 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.001 | 6,591,323 | 228,707 | 4,685 | 2,335 | 1,420 | 655 | 297 | 108 | 36 | 10 |
| 0.002 | 23,973 | 3,103 | 333 | 272 | 215 | 137 | 87 | 43 | 19 | 10 |
| 0.003 | 683 | 202 | 56 | 51 | 44 | 38 | 24 | 16 | 12 | 10 |
| 0.004 | 117 | 60 | 24 | 24 | 19 | 16 | 16 | 14 | 11 | 10 |
| 0.005 | 63 | 42 | 26 | 25 | 23 | 21 | 20 | 20 | 17 | 10 |

[Audited BB144 results and confidence bounds](</work/mg551/bb144-mixed-261203/bb144-results.csv>) · [Final audit receipt](</work/mg551/bb144-mixed-261203/bb144-results-receipt.json>)

The [60- and 80-sweep follow-up](BB144-SWEEP-BUDGETS.md) uses the same circuits and tuned settings on a new shared confirmation sample after the 32-sweep audit.
