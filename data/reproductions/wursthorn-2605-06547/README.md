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

## Standalone BP comparisons

The follow-up adds regular binary BP, tuned binary BP, and tuned joint Q-BP
at each of the 26 distinct code and physical rate pairs. These decoders use
the original stabilizer checks. All three arms at a given point share
depolarizing error draws and independently retain a prefix through
400 block failures or one million shots. Regular BP uses undamped binary
sum-product with the depolarizing marginal prior `2p/3` for each CSS component.
Tuned Q-BP uses the joint four-state prior `(1-p, p/3, p/3, p/3)`.

| Code | Rates | Tuning anchor | Sweep cap |
| --- | ---: | ---: | ---: |
| GB46 | 8 | 0.06 | 25 |
| Toric128 | 10 | 0.075 | 25 |
| GB126 | 8 | 0.06 | 200 |

The cap applies to the joint decoder or independently to each binary
component. The selected policies are fixed across the rates within each
code. The screen uses 8,192 shared anchor shots for 50 policies, including
sum-product damping and min-sum damping, scaling and offset.
The six screened leaders and neutral SPA are compared on 16,384 held-out
shots. The fewest sweeps decides among policies within 2% of the lowest
held-out failure count, with a minimum tolerance of one failure. The
confirmation samples are disjoint from both tuning stages.

[Slurm dispatch](bp-comparison-dispatch.tsv) lists the 20-CPU tuning tasks
and 16-CPU confirmation points. The collector will write `comparison.csv`
with Type I and II counts, block LER, pointwise intervals, selected controls,
and mean sweeps and directed edge updates per shot. Current point summaries
can be read while the arrays run.

```sh
root=/hpc/group/pfisterlab/mg551/storage/asced-standalone-bp-261119
PYTHONPATH="$root/frozen" .venv/bin/python "$root/frozen/bp_comparison.py" collect --root "$root"
```
