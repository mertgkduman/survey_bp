# Circuit aSCED runtime at the two recovery rates

Both circuit variants run an up-to-40-sweep BP probe. On a stalled shot they enumerate all $2^\Delta$ affine assignments for each chosen splitter group and select among syndrome-valid BP candidates. Both use 50% added XOR rows and the same normalization and offset. Recovery changes damping, selects splitters modulo the detector row space, and runs two additional unpinned BP legs.

| Recipe | Splitter groups | Affine bits | Affine paths | Unpinned retries | Sweeps per path | Damping |
|---|---:|---:|---:|---:|---:|---:|
| First, both codes | 8 | 2 | 32 | 0 | 80 | 0.35 |
| Recovery, BB144 | 16 | 3 | 128 | 2 | 320 | 0.20 |
| Recovery, BB70 | 16 | 2 | 64 | 2 | 240 | 0.20 |

The full fresh accuracy runs measured 3.01× lower LER at BB144 ($p=0.003$) and 3.04× lower LER at BB70 ($p=0.002$). They used 11.76–11.84× and 4.62–4.71× more directed updates per shot, respectively. The recovery settings still had higher LER than all three reference decoders at these two rates. [First campaign](/work/mg551/asced-circuit-261123/comparison.csv) · [Recovery campaign](/work/mg551/asced-circuit-recovery-261123/comparison.csv)

## Matched warm H200 timings

Each value is median batch wall time divided by its shot count, in milliseconds. The five decoders use the same detectors within each basis and cohort. An unfiltered batch contains 256 fresh Stim samples. A hard batch contains 16 archived BP40 stalls. Timings include transfers and host controller work and exclude setup, compilation, sampling, and external audit. The reference GPU implementations are the previously qualified PriorTilt, Relay-BP, and Beam Search prototypes. Circuit aSCED retains its 64-shot internal block size and its path accounting. Reference controls can process the full 256-shot batch. These are end-to-end implementation timings at the frozen settings.

| Code and cohort | First aSCED | Recovery | PriorTilt | Relay-BP | Beam Search |
|---|---:|---:|---:|---:|---:|
| BB144 X, unfiltered | 31.09 | 486.62 | 4.82 | 1.24 | 1.13 |
| BB144 Z, unfiltered | 31.80 | 496.12 | 15.55 | 2.43 | 1.68 |
| BB70 X, unfiltered | 10.88 | 61.51 | 1.38 | 1.04 | 0.22 |
| BB70 Z, unfiltered | 13.24 | 70.91 | 0.96 | 0.27 | 0.29 |
| BB144 X, BP40 stalls | 123.15 | 1,915.65 | 37.51 | 11.50 | 5.16 |
| BB144 Z, BP40 stalls | 125.13 | 1,725.62 | 51.33 | 3.81 | 4.80 |
| BB70 X, BP40 stalls | 70.38 | 421.14 | 13.30 | 7.72 | 2.68 |
| BB70 Z, BP40 stalls | 72.85 | 435.04 | 12.50 | 19.52 | 2.60 |

Recovery took 15.60–15.65× the first-wave time on unfiltered BB144 and 5.36–5.65× on unfiltered BB70. Each reference took less time than either aSCED arm in every measured H200 batch. The smaller timing study characterizes runtime. The full independent campaigns supply the LER estimates.

## Matched warm CPU timings

Each comparison uses one CPU thread and the same inputs across all five arms. BB70 uses the full H200 batches as its CPU inputs. BB144 uses their first 16 unfiltered shots and first four BP40 stalls. The CPU rerun used these shorter prefixes after the original BB144 tasks proved slow. Comparing CPU rows across code and basis also changes the sample and can change the processor. All 2,920 decoder–shot comparisons shared across CPU and GPU returned identical candidates and committed work.

| Code and cohort | First aSCED | Recovery | PriorTilt | Relay-BP | Beam Search |
|---|---:|---:|---:|---:|---:|
| BB144 X, unfiltered | 340.23 | 3,597.18 | 41.17 | 9.48 | 43.93 |
| BB144 Z, unfiltered | 323.41 | 4,270.47 | 15.96 | 9.61 | 24.57 |
| BB70 X, unfiltered | 67.87 | 341.82 | 14.65 | 9.62 | 8.97 |
| BB70 Z, unfiltered | 14.74 | 65.26 | 2.49 | 1.89 | 2.45 |
| BB144 X, BP40 stalls | 453.92 | 6,286.49 | 24.05 | 16.76 | 26.31 |
| BB144 Z, BP40 stalls | 821.70 | 7,863.13 | 29.85 | 12.88 | 25.15 |
| BB70 X, BP40 stalls | 1,576.91 | 7,813.73 | 147.18 | 67.31 | 95.93 |
| BB70 Z, BP40 stalls | 290.89 | 1,470.42 | 35.44 | 21.60 | 16.14 |

The entries are milliseconds per shot and include the warm decoder call. All final jobs completed. [Audited timing CSV](runtime.csv) · [Slurm receipts](/hpc/group/pfisterlab/mg551/storage/circuit-asced-runtime-261125/jobs.tsv) · [Replay and audit driver](collect_runtime.py)

The earlier four-state BB144 ($p=0.005$) fixture timed one standalone aSCED configuration on 32 shots at 2.72 s on one CPU and 1.05 s on H200. The detector-gated four-state hybrid qualification provides directed-update counts and observable outcomes. [Four-state and hybrid experiments](../../../data/reproductions/circuit-asced/BP4-RESULTS.md)

## Code-capacity exhaustive comparison

The paper's exhaustive decoder enumerates every assignment on each stabilizer splitter graph, using $K=L2^\Delta$ trajectories. Soft-aSCED infers one assignment per graph and uses $K=L$. At GB126 ($p=0.05$), 799 soft trajectories and 256 exhaustive trajectories gave 11 failures each in 2,048 shared shots, with a soft/exhaustive warm CPU time ratio of 1.01×. [Full code-capacity grid](../../../data/reproductions/wursthorn-2605-06547/SOFT-ASCED.md)
