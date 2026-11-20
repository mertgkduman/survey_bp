# aSCED CUDA replay

Replay retained Wursthorn et al. campaign samples using a hardware CUDA implementation of the same float64 BP4 arithmetic. Hold the frozen graph and map identities, damping, per-path stopping, and deterministic minimum-weight selection fixed. Report candidate, validity, iteration, winner and failure differences separately. Measure host preprocessing, GPU decode and transfers, result selection, scoring, and output costs separately. Original CPU evidence and production dispatch are read-only.

The existing CUDA BP4 backend establishes the execution pattern. The campaign uses ordered excluded-neighbor tanh products with exact-unity stabilization, so the prototype must implement that fold. The existing stable log-domain CUDA profile is a different numerical experiment. The study defines independent paths over fixed graphs. [Wursthorn et al., Section V](https://arxiv.org/html/2605.06547v2#S5).

## Hardware design

The host independently verifies the frozen graph and map hashes and holds the original stabilizer and logical matrices for evaluation. Device buffers hold graph incidence and priors across calls. Batches contain multiple independent `(shot, virtual syndrome)` tasks for one fixed graph. A CUDA block carries each task through its BP sweeps and tests convergence on the device. The host constructs mapped syndromes, validates converged candidates, applies the recorded minimum-weight tie rule, computes the logical outcomes, and writes evidence. Graph preparation and graph upload are separately timed.

## Dispatch

Hardware probe 62240745 acquired an H200 with driver 615.71.09. The first two replay arrays exposed frozen driver and ledger format differences. The corrected driver selects the exact CPU executable by its recorded SHA-256, reads each case from the frozen CPU manifest and compares the fields retained by that CPU revision. It preserves the old uint8 sweep counts as the same numeric values when emitting its uint16 GPU sweep schema. Hardware runs disable the CUDA simulator.

The frozen hardware comparison is in `/hpc/group/pfisterlab/mg551/storage/asced-cuda-261120`. `grid-design.json` names 146 completed CPU BP4 and aSCED points with 19,186,596 retained shots. Four still-running CPU points and 28 completed CPU MWPM or BP+OSD comparator points are outside that snapshot. Initial full-point timing uses array 62260304. The GB126 high-cap replay uses 62261313, independent of the slower four-worker CPU timing. Array 62261041 covers the other points, with at most six H200 tasks running at a time. Collector 62261249 waits for those arrays and writes the comparison and coverage tables. Individual log and receipt files also support progress checks.

Each CUDA receipt reconstructs the event stream from a validated CPU shard and records exact GPU field hashes plus sparse or dense replacement arrays for any differing values. `verify.py` independently reconstructs the stream and checks hashes, outcomes, first-minimum winners and sweep totals. `collect.py` audits all available full-point receipts against the frozen grid design.

## Initial hardware results

All six full pilot points agreed on every selected correction, winner and failure outcome. The first three table rows are GB46 at p = 0.10. H200 decode timing includes host mapping, transfers, CPU validity checks, selection and scoring. Ratios use the median of three warm runs on the first 256 matched input shots versus four CPU workers on the same node. Setup, JIT and audit I/O are timed separately.

| Point | Decoder | Retained shots | Type I / II on both | Warm speedup |
|---|---|---:|---:|---:|
| 007 | BP4 | 950 | 400 / 0 | 12.9× |
| 031 | BP4-aSCED16 | 1,286 | 399 / 1 | 73.3× |
| 055 | OBP4-aSCED64 | 10,155 | 0 / 400 | 98.4× |
| 113 | Toric128 OBP4-aSCED256, p = 0.15 | 1,483 | 64 / 336 | 46.3× |
| 145 | GB126 OBP4-aSCED256, p = 0.10 | 1,251 | 366 / 34 | — |
| 175 | GB46 BP4 strict ties, p = 0.06 | 3,152 | 400 / 0 | 5.66× |

On the full OBP4-aSCED64 point, GPU execution and transfers took 7.76 seconds and warm decode including host work took 11.56 seconds. Verification against the retained CPU event bytes took the measured replay total to 11.79 seconds. The small CUDA simulator check compared four fixture inputs under three profiles with exact candidates, stopping and iteration agreement. Simulator results are correctness diagnostics.

The Toric128 and strict-tie runs also agreed on every retained field. On Toric128, the CUDA and transfer stage took 1.16 seconds of the 5.61-second warm replay. The time distribution gives a direct reason to consider porting the per-shot syndrome map and candidate validation after the BP kernel.

The 200-sweep GB126 arm retained 320,256 path records. At the path level, 24 iteration counts, 18 validity flags and 1,928 terminal candidate weights differed. The selected corrections and both outcome categories agreed on all 1,251 shots. The device and transfer stage took 8.46 seconds and warm full replay took 9.62 seconds. The matched microbenchmark skipped the fresh four-worker CPU pass for this point. A follow-up replay on an allocated H200 traced two affected paths. The first posterior differences were about 1.8e-15 at sweep 1. One path stopped one sweep earlier on CUDA, and the other hit its cap after the CPU path had converged. This establishes accumulation from small numerical differences without attributing the first differing bit to a specific operation.

## Device-side ensemble

Long Toric128 points spent most of their warm replay in per-path host work. A second orchestration keeps the same CUDA BP4 kernel and moves the syndrome maps, original-syndrome validation of each converged path, and first-minimum selection onto the device. The host computes the original observation for each simulated shot, validates the selected correction and evaluates logical outcomes independently. Result transfer is the winner and path evidence once per shot batch.

The hardware check compared 1,024 shots across GB46, Toric128 and GB126, including a 16-virtual-syndrome graph case. The device orchestration matched all CPU fields for the three shorter-sweep samples and reproduced the first GB126 batch's measured CPU/GPU path differences exactly. Those were correctness runs on a GPU already assigned to the study. In the separate hardware timing runs in array 62261831, the first 256 shots of the Toric128 p = 0.15 point took 0.193 seconds with device-side mapping and selection, compared with 0.963 seconds in the warm host-orchestrated sample. All reported fields matched. The qualified device orchestration replaces 36 original groups through job 62262097, covering 136 points. The remaining four groups and the six pilot points retain their original receipts. Both frozen execution variants use the same numerical BP kernel and CPU shot prefix.

## Relative GPU fit

| Decoder | Parallel work | Steps that retain order |
|---|---|---|
| aSCED | Each virtual syndrome and initial graph is known before decoding. Both shots and paths are independent throughout flooding. | A final deterministic weight and path-order reduction chooses the winner. |
| BP-SF | Once the initial oscillation screen selects flip candidates, trial BP paths can run independently. | The screen precedes the trials and the terminal policy still selects a result. |
| PriorTilt | Circuit graph, base priors and BP sweeps can stay on the device. Parallel reductions can accumulate the statistics per variable. | Each round's offsets depend on earlier posteriors and outgoing messages. |
| Relay-BP | Independent shots and within-leg BP work can run in parallel on a fixed graph. | The next leg inherits the preceding posterior, and the canonical stopping order matters. |
| BeamSearch | Siblings of a ready frontier can be batched. | The frontier depends on reliability, fixed variables, candidate ranking and pruning. |

Different circuit fault priors are static device inputs. The controller dependencies determine how much parallel work the accelerator can keep in flight. The MWPM and OSD comparators have their own algorithms and timing requirements.

## Completed grid audit

Collector 62261249 completed with all 146 frozen points and all 19,186,596 retained shots reconstructed from their hash-bound event ledgers. The device-side ensemble ran 136 points. The host-orchestrated ensemble ran 10. All replays used H200 hardware.

| Code | Points | Matched shots | Changed outcome categories | Points with a different block LER |
|---|---:|---:|---:|---:|
| GB46 | 68 | 8,350,742 | 0 | 0 |
| Toric128 | 49 | 8,245,218 | 0 | 0 |
| GB126 | 29 | 2,590,636 | 31 | 11 |

Across GB126, the audit found 33 differing selected corrections. Eleven shots failed only on CPU, 16 failed only on GPU, and four changed failure category while failing on both. At the largest absolute pointwise difference, GB126 OBP4 at p = 0.08, the CPU counted 400 failures and the GPU counted 398 on the same 2,037 shots. The absolute block LER difference is approximately 0.000982. This paired comparison uses the original CPU stopping prefixes.

The [full comparison](../../../../asced-cuda-261120/comparison.csv) includes Type I fractions for Fig. 4, the CPU and GPU failure counts, field difference counts, timing and execution variants. It lives beside `coverage.json`, `grid-design.json`, the event receipts and the Slurm logs in `/hpc/group/pfisterlab/mg551/storage/asced-cuda-261120`.
