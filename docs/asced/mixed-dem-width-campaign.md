# Mixed-alphabet circuit aSCED through 256 paths

[Branch results and campaign ranking](../../README.md) · [Audited CSV](../../data/reproductions/tinelli-2611-26395/standalone/width50-audited.csv) · [Independent audit receipt](../../data/reproductions/tinelli-2611-26395/standalone/width50-audited.json)

The campaign compares standalone affine subcode ensemble decoding (aSCED) with single-path tuned belief propagation (BP) on **14 circuit/noise points**. Every one of the **112 width measurements** reached at least 50 wrong logical predictions and passed the independent audit. The three code families use the released Tinelli Z-memory circuits. [Tinelli Figure 3](https://arxiv.org/html/2611.26395v1#S5) · [Original aSCED method](https://arxiv.org/html/2605.06547v2)

## Results

At 256 paths the logical error estimate was **32–325× lower on BB72**, **4.3–63× lower on surface d=5**, and **4.3–11× lower on color d=5** than its one-path tuned BP control. At BB72 p=0.001, the estimate fell from 4.63e-3 to 1.43e-5 per memory shot while mean executed sweeps increased from 6.8 to 1,024. The three lowest surface rates gave **17–63×** lower logical error estimates for **1.8–3.6×** the mean sweeps. These are equal per-path depth comparisons. End-to-end runtime was outside this campaign's measurements.

### Logical error probability

![Three log-scale panels showing logical error probability decreasing as aSCED width increases on BB72, surface d=5, and color d=5](figures/logical-error.png)

[Vector PDF](figures/logical-error.pdf)

### Block failure probability

![Three log-scale panels showing detector-or-logical block failure versus circuit noise for all eight BP and aSCED widths](figures/block-failure.png)

[Vector PDF](figures/block-failure.pdf)

### BP work

![Three log-scale panels showing mean completed BP sweeps per memory shot, with higher widths generally requiring more sweeps](figures/mean-bp-sweeps.png)

[Vector PDF](figures/mean-bp-sweeps.pdf)

### Endpoint estimates with sample counts

The counts column gives the paired draws with two or more physical faults. The rates and mean work include the exact zero- and one-fault contributions. Confidence sequences are pointwise. The full CSV retains the intermediate widths, detector and block rates, raw event counts, and interval endpoints.

| Z-memory circuit | Physical p | Multiple-fault draws | Logical rate K=1 | Logical rate K=256 | K=256 95% interval | Mean sweeps K=1 | Mean sweeps K=256 |
| --- | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| BB72 | 0.0003 | 55,425,404 | 1.64e-5 | 2.97e-7 | 1.00e-7–7.51e-7 | 1.21 | 14.2 |
| BB72 | 0.0005 | 23,351,469 | 9.70e-5 | 1.25e-6 | 4.31e-7–3.12e-6 | 1.75 | 77.3 |
| BB72 | 0.001 | 3,167,371 | 4.63e-3 | 1.43e-5 | 5.15e-6–3.47e-5 | 6.78 | 1,024 |
| BB72 | 0.002 | 188,727 | 8.34e-3 | 2.64e-4 | 9.87e-5–5.63e-4 | 8.69 | 3,674 |
| Surface d=5 | 0.00025 | 1,077,646 | 7.16e-5 | 1.14e-6 | 5.57e-7–2.02e-6 | 0.300 | 0.551 |
| Surface d=5 | 0.0005 | 483,768 | 2.93e-4 | 8.68e-6 | 4.32e-6–1.53e-5 | 0.619 | 1.74 |
| Surface d=5 | 0.001 | 212,850 | 1.02e-3 | 5.85e-5 | 2.96e-5–1.02e-4 | 1.15 | 4.12 |
| Surface d=5 | 0.002 | 66,685 | 5.53e-3 | 4.29e-4 | 2.22e-4–7.35e-4 | 2.32 | 18.1 |
| Surface d=5 | 0.004 | 8,924 | 2.18e-2 | 5.02e-3 | 2.72e-3–8.35e-3 | 5.31 | 132 |
| Color d=5 | 0.00025 | 27,389 | 2.00e-4 | 2.71e-5 | 1.43e-5–4.59e-5 | 0.317 | 1.89 |
| Color d=5 | 0.0005 | 27,075 | 1.05e-3 | 9.74e-5 | 5.15e-5–1.65e-4 | 0.647 | 4.74 |
| Color d=5 | 0.001 | 21,702 | 3.87e-3 | 3.85e-4 | 2.05e-4–6.50e-4 | 1.40 | 16.9 |
| Color d=5 | 0.002 | 7,568 | 1.68e-2 | 2.85e-3 | 1.55e-3–4.72e-3 | 3.26 | 93.4 |
| Color d=5 | 0.004 | 2,820 | 6.10e-2 | 1.40e-2 | 7.81e-3–2.28e-2 | 7.49 | 442 |

## Campaign parameters

### Circuits and physical noise

| Circuit | Basis | Syndrome rounds | Detectors | Logical observables | Physical fault sites | Physical p values |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| BB72 [[72,12,6]] | Z | 6 | 432 | 12 | 3,924 | 0.0003, 0.0005, 0.001, 0.002 |
| Surface d=5 | Z | 5 | 120 | 1 | 959 | 0.00025, 0.0005, 0.001, 0.002, 0.004 |
| Color d=5 | Z | 5 | 90 | 1 | 733 | 0.00025, 0.0005, 0.001, 0.002, 0.004 |

The physical circuits retain the released per-location Pauli channels at the indicated common fault probability. The decoder uses the canonical split–merge–regroup mixed-alphabet detector model with the original categorical fault priors and original detector and logical-observable maps. BP exchanges scalar messages across detector-check edges. The circuit and selection hashes for every rate are recorded in the selection file. [Pinned source circuits and exporter](https://github.com/s-tinelli/nbdem/tree/3615988e595d7aee61f41a3f5748a7c5ba11cdcb) · [Model definition and qualification](../../data/reproductions/tinelli-2611-26395/README.md) · [Frozen selection CSV](../../data/reproductions/tinelli-2611-26395/followup/selection.csv)

### Affine ensemble

| Setting | Value |
| --- | --- |
| Control | K=1, tuned BP on the original detector checks |
| Nominal ensemble path counts K | 4, 8, 16, 32, 64, 128, 256 |
| Distinct augmented graphs L | 1, 2, 4, 8, 16, 32, 64, respectively |
| Affine rows per graph Δ | 2, each of weight 4 on original basis coordinates |
| Affine assignments | Four assignments per graph in binary order, with $K=L2^{\Delta}$ |
| Path budget | Up to 32 flooding BP sweeps per path, including the one-path control |
| Base check graph and post-processing | Original detector checks plus the two affine rows for each graph, with standalone output |
| Candidate selection | Minimum negative log original categorical prior among original-detector-valid outputs. Path order breaks ties. If all paths miss the detector syndrome, the first affine path supplies the prediction. |

The widths use nested prefixes of the same frozen 64-graph bank at each rate. The graph bank reuses support prefixes across rates of each circuit. Within a graph, the selected coordinates act on distinct fault groups. The two rows are independent modulo the joint detector and logical row space, so each affine assignment is feasible within every original detector and observable class. These are circuit-specific parity rows, and some tested graphs add Tanner 4-cycles. [Graph bank, rank checks, and geometry](../../data/reproductions/tinelli-2611-26395/standalone/FACTORIAL.md)

Zero detector syndromes use the zero-syndrome shortcut. A qualified likelihood certificate can stop visiting paths early when it rules out any detector-valid candidate with a different logical prediction at a better or tied original prior cost. The work estimate counts the BP sweeps actually completed across visited paths. It excludes certificate overhead and cannot establish wall-clock speed. [Width driver and decoder](../../data/reproductions/tinelli-2611-26395/standalone/width50.py) · [Work accounting](../../data/reproductions/tinelli-2611-26395/standalone/bb72_width_work.py)

### Frozen BP controls

All widths at a rate share the same check rule and controls, with coefficients frozen before the width campaign. Damping δ is the weight of the previous variable-to-check message, so the raw update receives weight 1 − δ. For min-sum, α multiplies the excluded minimum magnitude and β is subtracted after scaling, with the outgoing magnitude clipped below at zero. Sum-product uses the neutral recorded values α = 1 and β = 0.

The controls came from an earlier 100-sweep tuning study. It screened mixed ordinary and high-work shots and chose finalists on 512 separate unfiltered shots per circuit/rate. Block failures ranked first, followed by directed message count. The width campaign applies these frozen settings at 32 sweeps per path. [Tuning protocol](../../data/reproductions/tinelli-2611-26395/followup/README.md) · [BP implementation](../../src/bp_registry/canonical/nonbinary.py)

| Circuit | Physical p | Check rule | Damping δ | Min-sum scale α | Post-scaling offset β |
| --- | ---: | --- | ---: | ---: | ---: |
| BB72 | 0.0003 | Sum-product | 0.576684 | 1.000000 | 0.000000 |
| BB72 | 0.0005 | Sum-product | 0.512401 | 1.000000 | 0.000000 |
| BB72 | 0.001 | Min-sum | 0.210839 | 1.148472 | 0.360711 |
| BB72 | 0.002 | Min-sum | 0.342709 | 1.246857 | 0.395445 |
| Surface d=5 | 0.00025 | Min-sum | 0.483246 | 1.069743 | 0.626666 |
| Surface d=5 | 0.0005 | Min-sum | 0.410838 | 1.211205 | 0.678056 |
| Surface d=5 | 0.001 | Min-sum | 0.389609 | 1.114441 | 0.218123 |
| Surface d=5 | 0.002 | Min-sum | 0.464700 | 1.152357 | 0.737643 |
| Surface d=5 | 0.004 | Min-sum | 0.390046 | 1.158586 | 0.000000 |
| Color d=5 | 0.00025 | Min-sum | 0.626178 | 1.059084 | 0.000000 |
| Color d=5 | 0.0005 | Sum-product | 0.623891 | 1.000000 | 0.000000 |
| Color d=5 | 0.001 | Min-sum | 0.591840 | 1.086764 | 0.426360 |
| Color d=5 | 0.002 | Min-sum | 0.598549 | 1.192170 | 0.173811 |
| Color d=5 | 0.004 | Min-sum | 0.474262 | 1.156776 | 0.167186 |

### Sampling, scoring, and stopping

- **Paired physical samples.** At each circuit and rate, every width sees the same fault events. Zero- and one-fault outcomes are enumerated exactly. The sampler draws the number of faulty sites from the binomial distribution conditioned on two or more, then selects the affected sites and Pauli fault states. Unconditional estimates add the weighted exact contributions and the conditional estimate times the probability of two or more faults.
- **Randomness and stopping.** The fresh continuation uses root seed `2612045037`, deterministic case and block seeds, and 512 draws per block. Each rate retains the first common chronological prefix with **50 wrong logical predictions at all eight widths**, subject to a cap of 128 million new conditional draws. BB72 incorporates its audited earlier representative samples. Color and surface use new samples.
- **Outcomes.** A logical error is a wrong logical-observable vector on any emitted output. A detector mismatch is an output whose original detector projection differs from the observed syndrome. Block failure is the union of those events. All three probabilities use one complete Z-memory shot as the unit.
- **Uncertainty and audit.** Pointwise 95% beta-binomial confidence sequences account for the error-based stopping rule. BB72 combines cohort intervals with a Bonferroni allocation. The audit binds 32 lanes per rate, checks the sampled faults, original detector and logical projections, path work and exact stopping shot, and replays certificate exits and selected full-width logical failures.

[Complete protocol and replay commands](../../data/reproductions/tinelli-2611-26395/standalone/WIDTH50-PROTOCOL.md) · [Independent audit implementation](../../data/reproductions/tinelli-2611-26395/standalone/width50_audit.py) · [BB72 predecessor cohorts](../../data/reproductions/tinelli-2611-26395/standalone/BB72-TEN-ERRORS.md)

## Regenerate the plots

From the repository root, run the plotting script in a Python environment with Matplotlib. It verifies the released CSV against the audit receipt before generating the PNG and PDF figures.

```bash
python docs/asced/plot_width_campaign.py
```

The two probability plots use the same ordinate within each figure and show confidence sequences for K=1 and K=256. The CSV supplies intervals for every width. The 100- and 400-sweep studies use aggregate budgets and report separate measured CPU timings. The 256-path campaign's larger budget and sweep accounting are the relevant scope for comparing these figures. [100-sweep comparison](../../data/reproductions/tinelli-2611-26395/followup/RESULTS.md) · [400-sweep comparison](../../data/reproductions/tinelli-2611-26395/followup/deep-400-results.md)
