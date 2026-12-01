# GB126 finite-bias refinement

Both decoders use the same 256 overcomplete graphs, two affine rows per graph, a physical decoding prior of 0.1, and a 200-sweep flooding BP4 cap. Each graph has a single BP path. The finite-bias arm augments each affine equation with a free binary variable with prior odds $e^\lambda$ to 1 for zero. Both decoders choose the valid correction of minimum physical Pauli weight and break ties by graph order. Exact pruning stops scanning when the current correction attains a certified physical-weight lower bound.

## Bias selection at p = 0.03

The paired screen used 37,377 new samples at each of 13 finite log odds and hard zero. It sampled conditional Pauli weights 0–17, with more draws at weights 8–12, and reconstructed LER by weighting the stratum rates by their exact binomial probabilities. The omitted probability mass was $4.89\times10^{-8}$.

Log odds 10 (zero prior 0.9999546) gave the lowest weighted estimate, $1.658\times10^{-4}$, versus $1.681\times10^{-4}$ for the old bias 6.5 and $1.783\times10^{-4}$ for hard zero. Log odds 10 rescued 31 screen shots and lost 31 versus 6.5. Weighting those discordances by prevalence gave a difference of $-2.38\times10^{-6}$, with an estimated paired stratified standard error of $3.05\times10^{-6}$.

The independent holdout uses a fixed shared set of 262,144 unfiltered depolarizing shots. The error metric combines Type I (no converged correction) and Type II (a logical error after convergence).

| Setting | Type I | Type II | LER | Exact 95% interval |
|---|---:|---:|---:|---:|
| Finite 10 | 26 | 34 | $2.289\times10^{-4}$ | $[1.747, 2.946]\times10^{-4}$ |
| Finite 6.5 | 26 | 35 | $2.327\times10^{-4}$ | $[1.780, 2.989]\times10^{-4}$ |
| Hard zero | 28 | 30 | $2.213\times10^{-4}$ | $[1.680, 2.860]\times10^{-4}$ |

Log odds 10 removed one failure versus 6.5 and added zero. Versus hard zero, it rescued two shots and lost four (two-sided exact paired $p=0.6875$). The holdout leaves the LER differences unresolved.

An H200 replay of the first 4,096 holdout shots compared log odds 10 with hard zero on identical inputs. The full scan used 93.0% fewer BP sweeps and 38.9% less time (1.721 → 1.052 ms/shot). The exact-pruned decode used 93.3% fewer sweeps and 31.6% less time (1.587 → 1.086 ms/shot). The two arms selected identical physical corrections on all 4,096 shots. Finite bias supplied 784 of those corrections from graphs with nonzero affine assignments, all of which capped under hard zero.

## Convergence at p = 0.06

Log odds 14 gives a zero prior of 0.99999917. The complete replay cost includes all 256 paths per shot and counts capped paths as 200 sweeps. The exact-pruned cost excludes unexecuted suffixes and counts each syndrome once within a batch. Wall time is the median of three warmed alternating-order measurements on a single H200, expressed per input shot. The full-scan time includes transfer of the per-path diagnostics. The pruned time includes host scoring and syndrome deduplication.

| Cohort | Shots | Full BP sweeps, hard zero → finite | Full GPU ms/shot, hard zero → finite | Pruned GPU ms/shot, hard zero → finite |
|---|---:|---:|---:|---:|
| Archived prefix | 282 | 5,791,938 → 1,416,856 | 15.425 → 14.948 | 14.805 → 14.886 |
| Fresh | 1,024 | 20,256,225 → 4,357,566 | 5.193 → 4.439 | 5.294 → 4.713 |

The fresh batch used 78.5% fewer full-scan sweeps and 78.2% fewer pruned sweeps under finite bias. Full-scan time fell 14.5% and pruned time fell 11.0%. The archived batch used 75.5% fewer full-scan sweeps, with a 3.1% decrease in full-scan time and a 0.6% increase in pruned time. These are batch throughput measurements. The replay sizes and launch overhead affect milliseconds per shot.

On the 282 archived shots, the decoders selected identical physical corrections. Finite bias selected a nonzero affine assignment on 88 of 272 converged shots. On all 88, hard zero hit the cap on that same graph and obtained the correction on another graph. The fresh batch had 341 nonzero winners among 995 converged finite-bias shots, with hard zero again capping on all 341 winning graphs. The fresh batch had two hard-zero-only failures, both due to nonconvergence, and zero finite-bias-only failures.

Across fresh shot/graph pairs, both arms converged on 164,195 paths, finite bias alone on 82,988, and hard zero alone on 75. Where both converged, the mean was 4.079 sweeps for finite bias and 4.082 for hard zero. The median sweep count on the selected path was four for finite bias and three for hard zero. The fastest valid path used fewer sweeps under finite bias on eight fresh shots and tied on the other 1,016, including 29 shots on which neither arm converged on any path. The full-work savings come from paths that would otherwise run to the cap.

## Evidence

- [Screen estimates](screen.csv), [per-weight counts](screen-strata.csv), and [frozen selection](selection.json)
- [Independent holdout](holdout.csv)
- [Convergence work and time at p = 0.06](convergence.csv) and [paired path counts](convergence-pairs.csv)
- [Convergence work and time at p = 0.03](convergence-030.csv) and [paired path counts](convergence-030-pairs.csv)
- [Experiment driver](../gb126_bias_refine.py). Raw ledgers and job logs are in Harvard Dataverse draft release `asced-gb126-refine-261126-harvard-r1`, campaign `asced-gb126-refine-261126`; follow the [archive download and restore guide](../../../../docs/research-evidence-storage.md#fetch-and-restore-from-harvard-dataverse). Draft access requires an authorized account and private token.
