# BB70 circuit aSCED on binary and mixed-alphabet DEMs

This sweep extends the [audited BB72 width protocol](../../../../docs/asced/mixed-dem-width-campaign.md) to the `[[70,6,9]]` bivariate bicycle code. It uses the eight released PriorTilt circuits and the original moving-qubit circuit noise without loss or leakage. Each basis and physical rate shares its sampled faults between all widths and both detector error models. [PriorTilt Figure 1 and Table 6](https://arxiv.org/html/2611.13373v1#S5) · [Pinned circuit evidence](../../priortilt-2611-13373/README.md)

## Frozen comparison

| Parameter | Value |
| --- | --- |
| Memory and noise | Nine syndrome rounds in X and Z at each of 0.0005, 0.0008, 0.001, and 0.002 |
| Original scoring maps | 350 detectors and six logical observables per circuit |
| Binary DEM | Undecomposed Stim DEM represented by 3,850 independent rank-one groups and 15,680 edges |
| Mixed-alphabet DEM | Canonical split–merge–regroup model with 3,115 rank-one groups, 350 rank-two groups, and 15,155 edges |
| Common BP kernel | Flooded scalar messages with the same canonical implementation in both representations |
| Controls | One tuned BP trajectory and 4, 8, 16, 32, 64, 128, and 256 aSCED paths per DEM |
| Affine checks | Two weight-four rows per graph with disjoint fault groups within a graph. Four assignments per graph, with nested graph prefixes through 64 graphs. |
| Path cap | 32 completed BP sweeps per path |
| Selection | Lowest original categorical negative log prior among original-detector-valid candidates, with path order breaking ties. The first path supplies the prediction if no path passes the detector check. |
| Stop | At each rate and basis the first shared chronological prefix with 50 logical errors in **each of the 16 arms**, or 128 million conditional draws |
| Outcome and work | Wrong logical observations, detector mismatches, their union, executed sweeps, and directed check and variable messages |

The confirmed width comparison stands alone. The one-path control and all affine paths use the same frozen controls within each basis, rate, and DEM. Each DEM is tuned independently at the comparison's 32-sweep cap. The tuner screens 96 ordinary plus 96 hard shots shared across the two DEMs, using 512 separate unfiltered selection shots. The selection rank is block failures followed by directed messages. The trial controls, scores, and frozen winners are recorded in `selection.json` for each case.

The two rows are independent modulo the original joint detector and logical row space. The search can end early with a qualified likelihood certificate excluding competitive candidates in a different logical class. Full-width replays check the certificate and every path cap. Sweep counts sum actual work and omit certification time.

## Physical sampling and scoring

The moving-qubit circuits have several site-specific probabilities. The fault inventory uses the released operation and probability for each site. Zero-fault and one-fault signatures are enumerated and weighted exactly. The shared stream conditions on at least two faulty sites. For each distinct site probability, it draws an independent binomial count and chooses a uniform subset of those sites, then rejects total counts below two. Fault states retain the physical operation's uniform nonidentity Pauli distribution. Circuit, model, graph, fault-table, training, and audit hashes bind the results to their inputs.

Each error estimate is per full nine-round memory shot. It combines exact zero- and one-fault contributions with the probability-weighted conditional stratum. A logical failure is a wrong predicted observable vector, including predictions from detector-invalid outputs. Block failure also counts detector mismatches. Pairwise differences compare wrong logical predictions on shared draws. Pointwise 95% beta-binomial confidence sequences account for stopping on error counts. The paper-style curve combines the X and Z logical rates and divides by nine. The PriorTilt, Relay-BP, and Beam Search reference curves use the paper's respective settings and independent samples.

## Run and artifacts

From a committed checkout on the Duke cluster, pass an empty run location and the absolute path to a Python environment with the repository's circuit and analysis dependencies.

```bash
data/reproductions/circuit-asced/bb70-width/launch.sh /work/USER/bb70-width-run /path/to/venv/bin/python
```

The launcher freezes and hashes the source, queues the basis/rate qualification jobs, and schedules a supervisor. The worker retains sealed per-model candidates and outcomes on the common draws. The supervisor resumes unfinished sampling, verifies the exact stopping prefix with independent audit lanes, and creates the following files in the run directory.

- `PROGRESS.md` lists sampling counts and completed audit lanes.
- `results.csv` holds audited per-basis errors, confidence sequences, exact-mixture estimates, tuning settings, and work.
- `paired.csv` compares matched binary and mixed widths and each ensemble with its own one-path control.
- `comparison.csv` gives combined per-cycle estimates and paper/local reference values only when both bases are audited.
- `figures/` contains the logical, block, work, and available per-cycle plots in PNG and PDF.
- `results-receipt.json` binds the published tables and all stopping, exact-stratum, and audit receipts.

[Earlier BB70 binary recovery and affine weights](../affine-weight-study/README.md) · [Reviewed BB72 results](../../../../docs/asced/mixed-dem-width-campaign.md)
