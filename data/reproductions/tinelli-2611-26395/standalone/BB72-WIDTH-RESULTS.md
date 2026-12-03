# BB72 tuned aSCED results

The four noise rates use the same two-affine-row graph bank and rate-specific tuned BP at 32 sweeps per path. All widths share the same shots at a given rate. Zero- and one-fault outcomes are enumerated exactly. The column headed IID shots gives the conditional sample size for two or more physical faults. The reported probabilities combine the exact and sampled components.

## Logical error probability

The table gives measured logical error probabilities. Entries beginning with ≤ are pointwise 95% upper bounds for rows with zero observed logical errors. The event count is the number of logical errors observed in the conditional IID sample for 256 paths.

| Noise | IID shots | Single path | 64 paths | 256 paths | 256-path IID logical errors | 256-path replay errors |
|---:|---:|---:|---:|---:|---:|---:|
| 0.0003 | 32,768 | 3.01e-05 | ≤8.8e-05 | ≤8.8e-05 | 0 | 8 / 34 |
| 0.0005 | 32,768 | 7.12e-05 | 1.78e-05 | ≤0.00016 | 0 | 6 / 21 |
| 0.001 | 40,960 | 0.00457 | ≤0.0002 | ≤0.0002 | 0 | 6 / 27 |
| 0.002 | 65,536 | 0.00889 | 0.000547 | 0.000228 | 15 | 3 / 40 |

The replay column counts failures on the selected shots where at least one of the old 400-sweep OSD decoders was wrong. The replay uses the full old shot denominator to establish a lower bound on the unconditional rate. The conditional IID estimate uses the new fault-count stream.

The targeted three-fault study used 16,384 samples per lowest rate. At 0.0003 the single path observed 12 logical errors and 256 paths observed one. At 0.0005 the counts were 17 and zero. These samples measure the contribution from triples connected by shared detector support. [Three-fault outcomes](bb72-width-three-fault.json)

## Paired block failures

Compared with one tuned path, 256 paths repaired 80, 109, 1,001 and 3,715 block failures on the multiple-fault shots at the four increasing noise rates. There were two new block failures at 0.002. The pointwise paired 95% intervals favor 256 paths at every rate. At 0.002 the paired comparison of 128 and 256 paths repaired 12 wrong logical predictions and introduced two, with a difference interval that includes zero.

[Direct rates and confidence sequences](bb72-width-iid.csv) · [Paired differences](bb72-width-paired.csv) · [All stratified rates](bb72-width-results.csv) · [Fault-count strata](bb72-width-strata.csv) · [Rare replay and bounds](bb72-width-rare-replay.csv) · [Protocol](BB72-WIDTH.md)

![Logical and block failure versus path width](bb72-width-iid.png)
