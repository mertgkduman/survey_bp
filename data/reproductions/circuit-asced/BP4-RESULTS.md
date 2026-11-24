# Circuit aSCED with exact four-state fault regrouping

The experiments used released BB144, BB70 and GB102 X/Z memory circuits and independent Stim circuit samples. The decoder consumed the undecomposed Stim detector error model. Circuit outcomes were scored from logical-observable predictions. The audit retained the joint failure rate that includes every detector-inconsistent correction.

## Paired pilot holdout

Each row contains 512 shots sampled after freezing a setting using 64 independent tuning shots. Baselines use the canonical implementations of the PriorTilt paper's run settings. The aSCED arms exercised affine-only, independently generated XOR checks, duplicated checks, mixed redundancy, damping and three list scores. Sweeps and directed updates include every attempted path. The decoder first runs ordinary grouped BP and starts the ensemble only on nonconvergence.

| Circuit | Physical rate | aSCED setting | aSCED errors | PriorTilt | Relay-BP | BeamSearch | aSCED detector mismatches |
|---|---:|---|---:|---:|---:|---:|---:|
| BB144 X | 0.005 | 32 paths, 24 XOR checks | 135 | 14 | 20 | 31 | 134 |
| BB144 Z | 0.005 | 32 paths, 24 XOR checks | 137 | 12 | 23 | 27 | 145 |
| BB70 X | 0.002 | 32 paths, 24 XOR checks | 0 | 0 | 0 | 1 | 0 |
| BB70 Z | 0.002 | 4 affine paths | 3 | 0 | 0 | 0 | 3 |
| GB102 X | 0.002 | 4 affine paths | 0 | 0 | 0 | 0 | 0 |
| GB102 Z | 0.002 | 4 affine paths | 0 | 0 | 0 | 0 | 0 |

BB144 aSCED used 901–930 sweeps per shot on average. Owing to its smaller grouped graph, it used 34.1 million and 38.8 million directed edge updates per shot in X and Z. PriorTilt used 56.1 million and 53.8 million. These are decoder-specific work counts. A quaternary variable update costs more arithmetic than a binary update.

BB144 X/Z plain grouped BP found 97/89 valid corrections. The affine ensemble added 281/278 valid corrections, leaving 134/145 shots without a detector-consistent correction. Of the 272 observable errors, 267 occurred on these nonconverged shots. On every shot with a detector-valid candidate whose predicted observable vector matched the simulated truth, the selector chose a correct candidate. Replacing the selector with an oracle that only reranks the retained valid list would therefore fix none of the observed errors. The BB144 deficit in this experiment is primarily a search/convergence deficit.

The 32-path arm reduced the matched BB144 tuning error counts from 51 to 20 for X and from 44 to 19 for Z versus ordinary grouped BP. The pilot comparisons with few or zero errors have insufficient precision for claims of parity. For 0/512, the upper endpoint of a two-sided 95% exact binomial interval is approximately 0.72% per memory shot.

## Relation to code-capacity experiments

The Wursthorn code-capacity result uses stabilizer checks, physically local Pauli states, and sparse splitters constructed for those checks. The circuit adaptation applies parity checks to a much larger space of possible faults across rounds. Grouping rank-two triples exactly preserved the declared detector/observable distribution and removed 33–40% of Tanner edges and 40–56% of 4-cycles across the six cases. BB144 still had 23,111 X and 27,755 Z 4-cycles after grouping. The affine ensemble found additional corrections, and BP still failed to converge on about a quarter of the BB144 holdout shots.

These measurements cover specific circuits, physical rates, splitters, and work budgets. They identify where the tested circuit adaptation loses accuracy. The code families, graph constructions, priors, update rules, and ensemble path budgets differ between the two studies, leaving the contribution of circuit noise itself unidentified. [aSCED source](https://arxiv.org/html/2605.06547v2) · [PriorTilt source and circuit comparisons](https://arxiv.org/abs/2611.13373v1) · [Non-binary DEMs](https://arxiv.org/html/2611.26395v1) · [Circuit BP trapping-set study](https://arxiv.org/abs/2603.19126)

## Evidence and replay

Pilot Slurm arrays and collectors 62529409, 62529410, 62529411, and 62529433 completed successfully. The archived per-shot events include the original detectors, candidate, observable prediction, truth and work. The audit regenerates each held-out Stim sample and rescored correction, checks the path work sums and verifies the paired discordant counts. The raw pilot, graph diagnostics and refinement records are on the shared HPC volume.

- [Pilot configuration](bp4-pilot-config.json)
- [Paired benchmark runner](../../../scripts/benchmark_circuit_asced.py)
- [Independent audit script](../../../scripts/audit_circuit_asced_holdout.py)
- [Pilot frozen manifest](/hpc/group/pfisterlab/mg551/storage/circuit-asced-bp4-261123-pilot/plan.json)
- [Pilot paired report](/hpc/group/pfisterlab/mg551/storage/circuit-asced-bp4-261123-pilot/report.json)
- [Independent holdout audit](/hpc/group/pfisterlab/mg551/storage/circuit-asced-bp4-261123-pilot/holdout-audit.json)
- [Detector graph measurements](/hpc/group/pfisterlab/mg551/storage/circuit-asced-bp4-261123-mechanisms/grouping.json)
- [Refinement configuration](bp4-refinement-config.json)

## BB144 refinement

The second search tuned 22 combinations of path/depth budget, redundant-row count, duplicate and mixed rows, scaling, damping and the grouping ablation. It included the first pilot winner as a reference. Settings were selected on 64 new tuning shots per basis. Matched baselines and the selected decoder then ran on 256 new held-out shots per basis.

| Basis | Selected setting | aSCED errors | PriorTilt | Relay-BP | BeamSearch | aSCED detector mismatches |
|---|---|---:|---:|---:|---:|---:|
| X | 48 paths, 60 sweeps/path, 128 XOR checks, scaling 1.0 | 24 | 5 | 10 | 13 | 23 |
| Z | 48 paths, 100 sweeps/path, 128 XOR checks, scaling 0.85 | 46 | 9 | 14 | 23 | 43 |

The detector search still accounts for 66 of 70 observable errors. The aSCED/PriorTilt discordant counts were 20/1 for X and 38/1 for Z. Again, the selector chose a correct prediction whenever the valid list contained one. The lower point estimates relative to the first holdout use new shots and changed parameter budgets. The refinement receipts distinguish these results from the first holdout.

The successful refinement used a frozen source copy after shared workspace edits caused the first launch to fail its preflight checks. Slurm jobs 62538788–62538791 completed the replacement run.

- [Refinement paired report](/hpc/group/pfisterlab/mg551/storage/circuit-asced-bp4-261123-refinement-r1/report.json)
- [Refinement independent audit](/hpc/group/pfisterlab/mg551/storage/circuit-asced-bp4-261123-refinement-r1/holdout-audit.json)

## CUDA qualification and sparse splitter comparison

In a 32-shot BB144 (p=0.005) qualification, the H200 and CPU produced the same final candidates and predictions, selected the same paths, and agreed on all 288 path receipts and work counts. Warm full-decode time was 2.72 seconds on one CPU core and 1.05 seconds on the H200 for this fixture. A separate real-device RTX 6000 Ada job passed four binary and quaternary tests against canonical CPU oracles. [H200 replay evidence](/hpc/group/pfisterlab/mg551/storage/asced-circuit-gpu-261123/result.json) · [RTX test log](/hpc/group/pfisterlab/mg551/storage/asced-batch-gpu-62520124.log)

A follow-up evaluates XOR splitters of weight two through four over free coordinates. It adds these sparse parities as check factors, enumerates every virtual assignment, and tracks whether a failed path nevertheless fits the original detector equations. The comparison uses BB144 at (p=0.004) and (p=0.005) in both bases. The tuning grid includes single-coordinate controls, and the final choice is assessed on a disjoint 256-shot holdout per basis and rate.

- [GPU campaign configuration](bp4-sparse-gpu-config.json)
- [GPU campaign job receipts](/hpc/group/pfisterlab/mg551/storage/circuit-asced-bp4-261123-sparse-gpu/job-ids.tsv)

### Sparse splitter holdout

The CUDA tuning, selection, GPU holdout, baseline arrays and collector all completed. Two- and four-coordinate splitters won three of four tuning cells. Every selected configuration still had more observable errors than each matched baseline.

| BB144 case | Frozen setting | aSCED | PriorTilt | Relay-BP | BeamSearch | aSCED detector mismatches |
|---|---|---:|---:|---:|---:|---:|
| X, 0.004 | 48 paths, weight 2 | 6 | 0 | 0 | 1 | 8 |
| Z, 0.004 | 48 paths, weight 2 | 8 | 2 | 2 | 2 | 9 |
| X, 0.005 | 96 paths, weight 1 | 30 | 9 | 11 | 20 | 25 |
| Z, 0.005 | 48 paths, weight 4 | 30 | 5 | 11 | 16 | 30 |

Each row uses 256 holdout shots. In the two higher-rate cells, an oracle rerank could have fixed two errors per cell. Most errors still came from the search's inability to supply a valid correction or the correct logical class. The contemporaneous binary aSCED campaign saw the same overall failure mode in its first wave of BB144 runs. Across four audited X/Z rates, 135 of 160 erroneous predictions came from detector-invalid fallback candidates. [Binary aSCED fresh results](../../../.planning/quick/261123-jov-develop-and-launch-circuit-dem-asced-tun/RECOVERY.md)

- [Sparse GPU paired report](/hpc/group/pfisterlab/mg551/storage/circuit-asced-bp4-261123-sparse-gpu/report.json)
- [Sparse GPU independent audit](/hpc/group/pfisterlab/mg551/storage/circuit-asced-bp4-261123-sparse-gpu/holdout-audit.json)

An independent CPU ablation controlled splitter widths one through four under two update and budget profiles, with free coordinates chosen modulo the detector row space. At (p=0.005), X selected weight one and Z selected weight two. On 256 held-out shots per basis they gave 27 and 33 observable errors, versus 4 and 10 for PriorTilt, 8 and 6 for Relay-BP, and 13 and 15 for BeamSearch. The aSCED decoder had 26 and 34 detector mismatches. Sparse factors provide another valid search strategy, with gains that vary by setting and cohort.

- [Sparse CPU configuration](bp4-sparse-cpu-config.json)
- [Sparse CPU paired report](/hpc/group/pfisterlab/mg551/storage/circuit-asced-bp4-261123-parity-cpu/report.json)
- [Sparse CPU independent audit](/hpc/group/pfisterlab/mg551/storage/circuit-asced-bp4-261123-parity-cpu/holdout-audit.json)

## Detector-gated hybrid

The standalone runs suggested testing a bounded aSCED prefix in front of PriorTilt. A replay of the earlier ledgers identified a three-path budget. The executable stops at the first original-detector-consistent correction from its initial BP4 and first three affine attempts. If that prefix fails, it runs the original PriorTilt configuration on the same detector sample. The decision uses only detector validity. Observable truth is owned by the evaluator.

The hybrid settings and seeds were fixed before an independent BB144 (p=0.005) run of 1,024 shots per basis. Every fallback returned the same candidate and work as its paired standalone PriorTilt execution.

| Basis | Hybrid errors | PriorTilt errors | Hybrid-only / PriorTilt-only errors | PriorTilt fallbacks | Hybrid directed updates / PriorTilt |
|---|---:|---:|---:|---:|---:|
| X | 37 | 35 | 3 / 1 | 305 | 0.830 |
| Z | 31 | 31 | 0 / 0 | 331 | 0.930 |

The hybrid preserved similar observed accuracy and used fewer directed updates. Each basis had the same detector-valid count under both decoders. The number of discordant cases is too small to establish a predetermined noninferiority margin. The directed-update count measures messages. Timing qualification covers the separate CUDA aSCED fixture, and a four-state update costs more arithmetic than a binary update.

- [Hybrid implementation](../../../src/bp_registry/circuit/asced_hybrid.py)
- [Confirmation runner](../../../scripts/qualify_circuit_asced_hybrid.py)
- [Hybrid paired report](/hpc/group/pfisterlab/mg551/storage/circuit-asced-bp4-261123-hybrid/report.json)
- [Hybrid independent audit](/hpc/group/pfisterlab/mg551/storage/circuit-asced-bp4-261123-hybrid/holdout-audit.json)
