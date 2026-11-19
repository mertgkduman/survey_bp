# Wursthorn et al. aSCED

This campaign reproduces the depolarizing-channel experiments in
[Figs. 2–5 of arXiv:2605.06547v2](https://arxiv.org/pdf/2605.06547v2)
with the canonical compiled BP4 kernel. The rate grid covers GB46, Toric128
and GB126. The launch receipt records Slurm task ranges and CPU requests.
Shared run data and frozen executable snapshots live at
`/hpc/group/pfisterlab/mg551/storage/asced-2605-06547-261119`.

## Configuration

Every point retains the deterministic shot prefix ending at 400 block
failures or one million shots. The graph sees the measured syndrome and the
enumerated virtual bits. Each constituent path runs to syndrome convergence
or its iteration cap. The ensemble retains the first minimum-weight valid
candidate in batch order. An independent original-code evaluation classifies
syndrome failures as Type I and nontrivial logical residuals as Type II.
The compressed per-shot ledgers store the truth, syndrome, selected
candidate, winner, outcome, per-path validity, weight and iterations.

- **GB46, Fig. 2** uses 25 flooding SPA sweeps for BP4 at prior (p), and 12
  sweeps for OBP4 at prior 0.30. The ordinary ensemble uses splitter rows
  from the released extended graphs. The overcomplete arms use the released
  800-row matrices and exact syndrome maps.
- **Toric128, Figs. 3–4** uses the released 384-row graphs, prior 0.49,
  and 12 OBP4 sweeps. The paired Fig. 4 readout is the fraction of Type I
  failures among all block failures. The comparators use two binary
  matching graphs or PyMatching's correlated decoder with (X/Z)
  graphlike components for each physical (Y) event.
- **GB126, Fig. 5** uses 200 sweeps and prior 0.10 for OBP4. The release
  has weight-four splitters, so the weight-six adaptation reconstructs
  independent splitter pairs and certifies the syndrome maps for
  126-row working graphs. The BP+OSD comparator uses canonical binary
  flooding SPA with 200 sweeps per CSS component and order-10 OSD-CS,
  using the component-prior convention in the authors' released script.
- **Strict-decision diagnostics** compare default and author-style Pauli
  hard decisions at two GB46 rates, with shared sampled prefixes. The
  author-style ties use the existing strict Pauli policy. The canonical
  implementation retains its own floating-point reduction.

The [author matrix release](https://github.com/kit-cel/quantum_asced/tree/816772071486615dfc7d71d1e15df597edc58a26)
is pinned by commit. Point manifests record the SHA-256 of the exact graph
and logical inputs. The provided matrices and source settings have known
differences from the paper, so these are canonical adaptations.

## Results

`paper-points.csv` contains the approximate published vector ordinates.
The released numerical values and the PDF ordinates are separate columns
in the comparison. The upper baseline in Fig. 2 matches the released
Toric128 path numerically. At (p=0.03) the original GB46 BP4 canonical
LER is 0.01472 (400 failures in 27,166 trials) and the released GB46
value is 0.01885. The figure's ordinate is about 0.06442. Both source
discrepancies are retained in the report.

`comparison-initial.csv` records an interim queue snapshot. Refresh the
table with the following command. The dependent collector produces an audited
comparison after the array tasks exit.

```sh
.venv/bin/python data/reproductions/wursthorn-2605-06547/report.py \
  /hpc/group/pfisterlab/mg551/storage/asced-2605-06547-261119
```
