# Standalone affine decoding on Tinelli's mixed-alphabet DEMs

At 32 sweeps per path, a 16-path overcomplete ensemble with weight-six splitters reduced wrong logical predictions on both distance-five circuits at their highest noise rate. On color d5 it corrected 24 of its parent's mistakes and introduced 5 new ones in 1,024 paired shots. At a fixed 128-sweep total budget, a single BP path gave the lowest observed logical-error count at the BB72 high-rate anchor. With a larger budget, 64 affine BP paths also resolved all 15 single-path block failures on a 256-shot BB72 subset.

Every decoder used the original mixed-alphabet fault priors and emitted its own estimate. BP uses the original detector checks. OBP adds redundant parity checks. Each aSCED batch enumerates all four assignments to two additional affine equations. We tested weights 2, 4 and 6 and selected one configuration per graph family and budget on a separate 256-shot screen per circuit. The confirmation used 14,336 new Stim samples across all 14 published circuit/rate pairs. Several configurations share each sample. [Study design](README.md) · [Screen](screen-audit.csv) · [Frozen choices](choices.csv)

## Holding path depth fixed

Each entry is a count of wrong logical predictions on the same 1,024 held-out shots per row. The single-path decoders and every constituent of the ensembles could use 32 sweeps. The final column gives mean warm single-thread wall time for the OBP control and its ensemble. Timing includes selection and was measured on the CPUs assigned by Slurm.

| Circuit | Noise | BP | BP + aSCED | OBP | OBP + aSCED | Selected BP / OBP ensemble | OBP / ensemble, ms per shot |
|---|---:|---:|---:|---:|---:|---|---:|
| Surface d5 | 0.004 | 33 | 28 | 28 | 19 | 16 paths, weight 6 for both | 1.14 / 47.94 |
| Color d5 | 0.004 | 52 | 36 | 51 | 32 | 16 paths, weights 4 / 6 | 1.69 / 63.16 |
| BB72 | 0.002 | 10 | 6 | 15 | 10 | 4 paths, weight 6 for both | 16.66 / 127.84 |

On surface d5 the overcomplete ensemble fixed 10 wrong predictions and introduced 1. On BB72 it fixed 5 and introduced 0. The two-sided exact paired p-values for the OBP comparisons on surface, color and BB72 were 0.0117, 0.00055 and 0.0625. These are pointwise comparisons across a study with multiple methods and rates. Detector mismatches also fell at these three anchors, from 84 to 28, 125 to 70 and 98 to 86 respectively. [Paired logical and detector outcomes](confirm-pairs.csv)

## Holding the total sweep limit fixed

Giving each decoder 128 aggregate sweeps changed the result. A single path could use all 128 sweeps. A four-path ensemble could use 32 per path and a sixteen-path ensemble could use eight.

| Circuit | Noise | BP | BP + aSCED | OBP | OBP + aSCED | Selected BP / OBP ensemble |
|---|---:|---:|---:|---:|---:|---|
| Surface d5 | 0.004 | 32 | 33 | 25 | 35 | 4 paths, weight 4 / 16 paths, weight 6 |
| Color d5 | 0.004 | 52 | 50 | 48 | 63 | 4 paths, weight 4 / 16 paths, weight 6 |
| BB72 | 0.002 | 0 | 6 | 26 | 10 | 4 paths, weight 6 for both |

On BB72, the single 128-sweep BP path still returned 31 detector-inconsistent outputs, even though none of its emitted logical predictions were wrong. Its pointwise 95% upper limit for wrong logical predictions was 0.36%. The full tables give wrong logical predictions, original detector mismatches and their union as separate counts. Under either budget, all methods had zero wrong predictions at the three lowest surface rates and the two lowest BB72 rates. These cohorts leave rare-error rankings unresolved. [All 112 confirmation rows, exact intervals, updates and timing](confirm-audit.csv)

![Paired standalone logical error curves for surface, color and BB72](confirmation.png)

The triangles show the upper endpoint of the two-sided exact 95% interval when zero logical errors were observed. Small horizontal offsets separate methods at the same physical rate.

## Scaling the ensemble to 256 paths

Each row follows the first 256 confirmation shots at the corresponding high-rate anchor. Every cell gives **wrong logical predictions / block failures**. A block failure includes any output inconsistent with the original detectors. The single path uses the same BP parameters and depth as every constituent. Wider ensembles retain the smaller ensemble's paths and add splitter graphs, with four affine assignments per graph. [All widths, exact intervals and work](width-results.csv) · [Paired comparisons against the single path](width-pairs.csv)

| Circuit | Graph and affine weight | 1 path | 4 paths | 16 paths | 64 paths | 256 paths |
|---|---|---:|---:|---:|---:|---:|
| Surface d5 | BP, 6 | 5 / 17 | 4 / 9 | 3 / 5 | 1 / 1 | 1 / 1 |
| Surface d5 | OBP, 6 | 4 / 17 | 3 / 7 | 2 / 4 | 1 / 1 | 1 / 1 |
| Color d5 | BP, 4 | 12 / 35 | 9 / 31 | 7 / 25 | 4 / 8 | 1 / 3 |
| Color d5 | OBP, 6 | 11 / 37 | 8 / 33 | 5 / 25 | 3 / 4 | 2 / 2 |
| BB72 | BP, 6 | 3 / 15 | 2 / 11 | 2 / 9 | 0 / 0 | 0 / 0 |
| BB72 | OBP, 6 | 3 / 28 | 2 / 25 | 2 / 23 | 0 / 4 | 0 / 1 |

On surface d5 both graph families reached one block failure at 64 paths. Color d5 continued to improve from 64 to 256 paths. The color comparison also changes the splitter weight, so it cannot isolate the contribution of redundant checks. On BB72, the 64-path BP ensemble returned a detector-consistent, logically correct output on all 256 shots. Zero observed failures still allows a failure probability up to 1.43% at the two-sided exact 95% confidence level. [Paired BP and OBP comparisons](width-redundancy-pairs.csv)

The extra accuracy took substantial work. At 256 paths the BP ensemble averaged 11.79 million directed messages per surface shot, 20.95 million per color shot and 155.05 million per BB72 shot. On BB72 the 64-path BP ensemble had the same observed outcomes using 42.17 million per shot. Width-study times sum warm per-path calls across jobs and exclude final selection and graph setup. The 1,024-shot experiment above provides end-to-end timing. [Path audit](width-audit.json) · [Raw ledgers and source snapshots](archive.json)
