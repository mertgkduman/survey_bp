# Non-Binary Detector Error Models

This reproduction follows Tinelli, Lázaro and García Herrero, arXiv
2611.26395v1. It covers Table II and the three Z-memory circuit families
in Figure 3. The 14 source rates have 54 plotted ordinates. At the lowest
surface-code rate Figure 3 omits both OSD ordinates. The comparison CSV
retains blank paper cells there. [Paper](https://arxiv.org/html/2611.26395v1)

## Canonical model and decoder

The producer traverses the circuit backward to propagate a compact
detector/observable signature for each Pauli axis. It splits the
depolarizing channels, merges identical joint signatures by XOR
probability, and assigns each merged signature to the highest-rank
contributing circuit location, with ties in circuit order. Each group
prefers the location's native axes in their original order and completes
its basis by binary row reduction. An XOR convolution gives the prior
over the group's states. The released source circuits require Pauli
flips, one- and two-qubit depolarization, Clifford basis changes and
CNOT gates, resets and Pauli measurements, detectors and logical includes.
The producer reports unsupported operations with an error.

The mixed graph variable is the fault-group coordinate $u_j$. Its
detector contribution is $b_{ij}(u_j)=h_{ij}\cdot u_j$ over $\mathbb F_2$.
The variable update forms the log posterior
$T_j(u)=\log\pi_j(u)-\sum_i m_{i\to j}b_{ij}(u)$.
The outgoing LLR is the difference of the log-sums of $T_j$ for parity
zero and parity one, with the incoming $m_{i\to j}$ removed. The shared
binary check relation gives the sum-product check update. The detector
and observable maps preserve their original row indices. The decoder
uses a zero-syndrome shortcut and validates convergence on the original
detector projection. Its scope includes 2-, 4-, 8- and 16-state variables.

The four arms use flooded sum-product with a 100-sweep cap. Optional
OSD-CS of depth seven starts only on BP nonconvergence. It reuses the
canonical OSD elimination and list generation. The mixed prior scores
each candidate after reconstructing the grouped states. Plain BP counts
detector inconsistency or observable failure, consistent with the paper.
The ledger retains these outcomes separately. The OSD arm keeps
detector-consistent output and counts observable failures.

[Qualified models, latency and pilot results](RESULTS.md)

The controlled follow-up tunes canonical BP and applies aSCED to the
same 14 circuit and noise-rate pairs, with separate paired validation
cohorts. [Tuned BP and aSCED results](followup/RESULTS.md)

The standalone study compares ordinary and overcomplete BP, sweeps affine
row weights 2, 4 and 6, and scales ensembles to 256 paths on the three
highest-rate circuits. [Standalone aSCED measured curves and results](standalone/RESULTS.md)

The matched path-allocation sweep varies $K$, $L$ and $\Delta$ for standalone BP and OBP on all three circuits. [aSCED path-allocation findings](standalone/FACTORIAL.md) · [Measured curves and counts](standalone/FACTORIAL-RESULTS.md)

## Reference and execution

The three input circuits and native exporter come from
[nbdem](https://github.com/s-tinelli/nbdem/tree/3615988e595d7aee61f41a3f5748a7c5ba11cdcb),
using the authors' Stim revision
`ffe0d043598ed5df0851a3e6b4920359a23fafbd`. The native CLI is an
independent reference for construction. The canonical BP and OSD paths
consume the repository producer's checked model.

Build the producer with a C++20 compiler from the repository root.

```bash
c++ -std=c++20 -O3 -DNDEBUG \
  src/bp_registry/circuit/native/nonbinary_dem.cc -o /tmp/nonbinary-dem
/tmp/nonbinary-dem path/to/paper-circuit.stim
```

[Source points](paper-figure-3.csv) come from the vector paths in the
arXiv source PDF. [Digitizer](digitize.py) retains the plot coordinates'
conversion and source digest. [Reference comparison](reference.py)
certifies every grouped joint distribution and ordered basis. For
construction-only timing, save the unmodified authors' CLI before
building its [instrumented copy](instrument_native.py). The timer wraps
the same construction after parsing and before serialization. Full CLI
timing includes parsing and JSON output. The author JSON carries
additional binary-part provenance. All timings record repeated readings.

Each study point shares the same fresh Stim samples across all four
arms. The manifest binds the circuit, random streams, compilation
inputs and controls. The [collector](report.py) regenerates the samples
and checks original parity and observable outcomes against every sealed
candidate. Results include mean BP and OSD time, mean time per BP
iteration, total iterations, scalar message updates, OSD candidate
counts and total time. Confidence bounds use a beta-binomial mixture
sequence. The paper ordinates are point estimates with vector-extracted
pointwise error bars.

## Evidence storage

The repository tracks the audited tables, plots, protocols and archive checksums. The raw production ledger, pilot, isolated latency shots, frozen source and producer are in Harvard Dataverse draft [doi:10.7910/DVN/PORHKZ](https://doi.org/10.7910/DVN/PORHKZ), release `tinelli-2611-26395-grid-v1`, campaign `tinelli-2611-26395`. The draft requires authorized access and a private API token until publication. The [archive locator](archive.json) records the manifest, member inventory and archive hashes. An earlier independent restore verified 29,267 files.

From the repository root, fetch the selected campaign and the original member inventory, then restore to a fresh scratch directory:

```sh
token="$HOME/.config/survey-bp/harvard-dataverse.token"
objects="/work/$USER/survey-bp-readback/tinelli-2611-26395-grid-v1"
restore_dir="/work/$USER/survey-bp-readback/restored-tinelli-grid"
python scripts/evidence_dataverse.py --release tinelli-2611-26395-grid-v1 "$objects" --campaign tinelli-2611-26395 --token-file "$token"
python scripts/evidence_dataverse.py --release tinelli-2611-26395-grid-v1 "$objects" --object members.jsonl --token-file "$token"
python scripts/evidence_storage.py restore "$objects/manifest.json" "$objects" tinelli-2611-26395 "$restore_dir"
```

The token file must have mode 600. After public release, omit `--token-file` if the dataset is public. The restored tree contains `data/reproductions/tinelli-2611-26395/results/`. The downloader verifies the transport index, parts, assembled archive and manifest; the separate member inventory preserves the original per-file checks. For prerequisites and detailed verification, see the [research evidence guide](../../../docs/research-evidence-storage.md#fetch-and-restore-from-harvard-dataverse). Historical cluster paths in the locator are provenance, not current download locations.
