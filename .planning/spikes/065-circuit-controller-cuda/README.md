# Matched CUDA circuit decoder benchmark

Use real H200 hardware and a source-bound BB144 memory regime. Compare canonical CPU and CUDA decoding on two frozen samples. The first uses an unfiltered prefix. The second uses failures of a fixed 40-sweep ordinary BP screen, selected before comparing the controller results. Timing measures full decoder calls, warm batch throughput and batch-one latency. The four controllers admit the same inputs and preserve their CPU-side ordering and stopping policies. The BP-SF experiment uses the repository's bounded four-test study design adapted to the binary DEM, with an explicitly shared min-sum update.

## Execution and timing

All cases use the saved BB144 Z-memory chunk at p = 0.003 in the PriorTilt reproduction. Priors are DEM fault priors. PriorTilt uses the frozen three-phase settings, Relay-BP uses the frozen first-valid leg settings, and BeamSearch uses width 32 with the frozen 40/30-sweep settings. The bounded BP-SF adaptation runs a 20-sweep screen and all four five-sweep trials, with ties ranked by variable index. It lifts the first valid trial in that order. This is a small-budget circuit timing fixture.

PriorTilt and Relay-BP keep their controller state and loops on the device. BeamSearch uses GPU sweeps and speculative siblings with host-side expansion, ranking and selection. BP-SF calculates oscillations on the GPU and batches the trial decodes. The host ranks and lifts the trials. GPU timings include data transfer and host scheduling. The CPU side uses one or four warmed Numba workers on the same allocated node as the GPU for each arm. Times are medians of three warm calls. Single-shot medians cover the first eight matched shots in each cohort. Setup, compilation, logical scoring and ledger writes are outside the decode time. The CPU implementations build their existing internal traces while the CUDA prototype exports terminal work counters.

## 128-shot and 16-shot results

Array 62508536 completed all four H200 jobs. All 576 decoder-shot comparisons agree exactly on candidate, observable outcome, convergence, sweeps and committed directed updates. BeamSearch measured 3,611 extra GPU sweeps on the unfiltered batch and 873 on the hard batch as later siblings finish speculatively. The bounded BP-SF arm had 77 and 15 nonconvergences respectively, so timing comparisons apply within each decoder.

| Decoder | 128-shot GPU time | Speedup vs four CPU workers | 16 hard-shot GPU time | Speedup vs four CPU workers | Batch-one CPU / H200 median, unfiltered |
|---|---:|---:|---:|---:|---:|
| PriorTilt | 3,730 ms | 0.72× | 489 ms | 0.96× | 6.07 / 11.30 ms |
| Relay-BP | 401 ms | 1.28× | 161 ms | 0.86× | 4.36 / 7.73 ms |
| BeamSearch | 317 ms | 5.73× | 97 ms | 3.04× | 6.27 / 12.12 ms |
| BP-SF | 35 ms | 12.65× | 16 ms | 4.77× | 10.61 / 13.29 ms |

The 128-shot PriorTilt batch had one 6,229-sweep trajectory out of 14,624 aggregate sweeps. The persistent CUDA block for that trajectory outlasts the shorter shots. BeamSearch and BP-SF expose parallelism inside an individual shot once its frontier or trial set is ready. Their batch timings include host-side orchestration.

## 512-shot and 64-shot results

Array 62509481 completed all four H200 jobs. The independent archive audit covers both arrays, 16 timing rows and 2,880 decoder-shot comparisons. Some inputs recur across batch sizes. All paired corrections, work counts and observable outcomes agree.

| Decoder | 512-shot CPU4 / H200 | Speedup vs four CPU workers | 64 hard-shot CPU4 / H200 | Speedup vs four CPU workers |
|---|---:|---:|---:|---:|
| PriorTilt | 6.33 / 3.76 s | 1.68× | 4.94 / 3.67 s | 1.35× |
| Relay-BP | 1.60 / 0.644 s | 2.48× | 0.662 / 0.517 s | 1.28× |
| BeamSearch | 4.54 / 0.584 s | 7.78× | 1.13 / 0.204 s | 5.56× |
| BP-SF | 1.78 / 0.082 s | 21.71× | 0.296 / 0.022 s | 13.32× |

The larger unfiltered batch shares the 6,229-sweep PriorTilt trajectory with the 128-shot prefix. Device time was 3.73 and 3.76 seconds respectively. BeamSearch's parallel siblings executed 8,308 and 2,544 extra sweeps on the larger unfiltered and hard batches, with the same committed work and selected corrections as CPU. BP-SF had 316 nonconvergences among the 512 unfiltered shots and 64 among the 64 hard shots. The three frozen PriorTilt-paper decoders converged on all 576 shots in the larger experiment. Convergence and accuracy depend on the decoder and its configured budget.

The median batch-one latency favored one CPU worker for every decoder, including on the hard cohort. The batch-one statistics cover eight shots per cohort and describe this sample. Batch speedups measure throughput with the GPU's speculative work and host orchestration included.

The [audited CSV](../../../../circuit-controller-cuda-261123/comparison.csv) contains all sizes, cohorts, one- and four-worker comparisons, latency, agreement counts and evidence hashes. The shot archives and timing receipts live beside it in `/hpc/group/pfisterlab/mg551/storage/circuit-controller-cuda-261123`.

Algorithm references [PriorTilt and shared circuit setup](https://arxiv.org/abs/2611.13373v1), [Relay-BP](https://arxiv.org/abs/2506.01779v2), [BeamSearch](https://arxiv.org/abs/2512.07057v2), and [BP-SF](https://arxiv.org/abs/2507.00254v1).
