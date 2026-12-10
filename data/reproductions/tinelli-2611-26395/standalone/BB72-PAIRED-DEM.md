# Paired BB72 binary and mixed DEMs at K=256

This comparison uses the six-round `[[72,12,6]]` Z-memory circuit with 432 detectors and 12 logical observables at physical noise probabilities 0.0003, 0.0005, 0.001 and 0.002. Each shot goes to two standalone aSCED decoders with 256 paths and a cap of 32 flooding BP sweeps per path. The mixed-alphabet arm uses the selected settings and sealed shot events from the [audited width campaign](../../../../docs/asced/mixed-dem-width-campaign.md).

## Audited preliminary check at p = 0.002

The first 4,096 shared multiple-fault draws gave three binary logical errors and two mixed-alphabet logical errors. Including the exact strata, the rates per six-round shot were $7.30\times10^{-4}$ and $4.87\times10^{-4}$, respectively. Two shots failed only in the binary arm and one failed only in the mixed arm. The paired pointwise 95% confidence sequence for mixed minus binary was $[-3.40\times10^{-3}, 2.81\times10^{-3}]$. Each exact stratum contributed zero logical errors. [Audited fixed-prefix data](bb72-dem-pilot-4096.json)

The full comparison continues to the paired ten-error checkpoints. The preliminary check is the first eight blocks of the production stream, split into 128 independently verified slices.

## Comparison parameters

| Setting | Binary arm | Mixed-alphabet arm |
| --- | --- | --- |
| Detector model | Undecomposed Stim DEM with independent rank-one fault groups | Split–merge–regroup DEM with categorical fault groups |
| Affine bank | 64 distinct graphs, each with two independent weight-four checks on the binary model | 64 frozen graphs, each with two independent weight-four checks on the grouped model |
| Path order | Four assignments per graph in binary order | Four assignments per graph in binary order |
| BP controls | Ranked at 32 sweeps per path on separate training and selection shots | Original frozen width-campaign controls applied at 32 sweeps per path |
| Candidate choice | Original-detector-consistent candidate of minimum binary prior cost | Original-detector-consistent candidate of minimum categorical prior cost |

The binary tuning screen selects 96 hard shots from 512 by neutral BP work and adds 96 ordinary shots. Candidate controls include the neutral rules, the existing Sobol sum-product and min-sum proposals and the frozen mixed controls. The neutral sum-product setting and the four lowest-ranked training settings are scored on 512 separate ordinary shots. Block failures rank first and directed BP messages break ties. The training seeds, selected parameters, affine banks and evidence hashes are recorded with each run. The resulting gap compares independently configured decoders with a common circuit, path width and sweep cap.

The original binary graph has 16,164 fault groups and 91,116 edges. The mixed graph has 17,352 edges. Damping δ is the weight retained from the previous variable-to-check message. For min-sum, α scales the check magnitude and β is subtracted after scaling. Sum-product uses the neutral recorded values α = 1 and β = 0.

| Physical p | Binary rule | Binary δ | Binary α | Binary β | Mixed rule | Mixed δ | Mixed α | Mixed β |
| ---: | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: |
| 0.0003 | Sum-product | 0.677219 | 1.000000 | 0.000000 | Sum-product | 0.576684 | 1.000000 | 0.000000 |
| 0.0005 | Min-sum | 0.695182 | 0.840256 | 0.321682 | Sum-product | 0.512401 | 1.000000 | 0.000000 |
| 0.001 | Min-sum | 0.650330 | 1.172735 | 0.507956 | Min-sum | 0.210839 | 1.148472 | 0.360711 |
| 0.002 | Sum-product | 0.536392 | 1.000000 | 0.000000 | Min-sum | 0.342709 | 1.246857 | 0.395445 |

## Shared draws and audit

The production stream reuses the fresh IID blocks of the original mixed-alphabet width campaign, in their original order. Conditional draws contain at least two physical faults. The first common prefix with at least ten wrong logical predictions per arm is the checkpoint for each rate. The binary arm enumerates zero- and one-fault signatures exactly, and the mixed arm uses the corresponding audited exact contributions from the original study. Logical rates are unconditional probabilities per six-round memory shot. A logical error means any wrong logical observable, regardless of whether the decoder candidate matches the detectors.

The replay binds each mixed event to its released audit chain. A separate audit regenerates the physical samples, projects binary witnesses through the original detector and logical matrices, and replays logical failures and selected other shots without the early likelihood termination. Paired differences are mixed minus binary. Their pointwise 95% confidence sequences use the binary-only and mixed-only failures on the same draws and include the exact-stratum difference.

## Reproduce on the cluster

The driver takes a new run directory, the existing audited width-50 run directory and the absolute path to the Python environment with the circuit and analysis dependencies. It freezes the committed source before submitting the BB72 workers and audits.

```bash
data/reproductions/tinelli-2611-26395/standalone/bb72_dem_replay.sh \
  /work/USER/bb72-dem-k256 /work/USER/nbdem-width50-run /path/to/venv/bin/python
```

The December 10 run is in `/work/mg551/bb72-dem-k256-261210`. `PROGRESS.md` shows the conditional draw and failure counts. `results.csv` is emitted with a hash-bound receipt as each checkpoint passes its audit.

Generate the logical-rate and paired-difference figure from the audited table.

```bash
python data/reproductions/tinelli-2611-26395/standalone/plot_bb72_dem_replay.py \
  /work/USER/bb72-dem-k256 /work/USER/bb72-dem-k256/figures/logical-gap
```
