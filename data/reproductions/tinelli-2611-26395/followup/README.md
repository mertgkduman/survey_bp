# Mixed-alphabet BP tuning and aSCED

The controls are the qualified Tinelli circuits and their exact
split–merge–regroup categorical priors. The two source BP arms retain
the 100-check and 99-check posterior conventions. The tuning and aSCED
arms share a 100-sweep ceiling. They are controlled canonical adaptations.

Tuning uses joint Sobol proposals for V2C damping, normalization and
offset, plus damped sum-product. Two successively smaller neighborhoods
center on the strongest candidates. The search combines 96 IID shots
and 96 decoder-hard shots, with the latter chosen by neutral BP sweep
count. The finalists run on fresh unfiltered selection shots. Failure
count ranks first, followed by directed message count. The selected
parameters are sealed before a separate 4,096-shot confirmation per
circuit/rate. This confirmation has both source controls and tuned BP,
with matched OSD-CS7 variants.

The independent aSCED holdout compares tuned BP, a sparse redundant XOR
check control, and exhaustive one- and two-form ensembles. Every form
acts on the original basis bits, with nonoverlapping coordinates in
the free set of the joint detector and observable row space. This
preserves every original logical class under every affine assignment.
The decoder keeps the original categorical priors. It scores admitted
candidates by joint negative log prior, privileging the first path at
a tie. The two- and four-path ensembles use 50 or 25 sweeps per path
and count all paths in work and latency. The zero-syndrome shortcut
precedes the ensemble and OSD.

The tuner, confirmation and aSCED stages use distinct seeded cohorts.
A Slurm dependency and a receipt hash require the full tuning audit
before aSCED starts. The independent audit regenerates stimulus shots,
checks every path and selected correction against detector and
observable maps and checks the per-path and aggregate budgets.

The tables give mean CPU time per shot, BP time per executed sweep,
total sweeps, directed scalar updates and total decode time. OSD work
and time are separate, with timing after warmup. GPU fields are empty
because this mixed-alphabet kernel executes on CPU.

[Production results](RESULTS.md) · [Frozen settings](selection.csv) ·
[Restorable evidence archive](archive.json)

The longer-budget study uses 400 aggregate sweeps and separate
logical-error and nonconvergence counters. [Study protocol](DEEP-400.md)

A separate standalone experiment compares BP and overcomplete BP with affine ensembles on surface d5, color d5 and BB72. It varies splitter weight and path count under both aggregate and per-path limits. [Standalone confirmation results](../standalone/RESULTS.md)

The completed raw evidence is in Harvard Dataverse draft [doi:10.7910/DVN/PORHKZ](https://doi.org/10.7910/DVN/PORHKZ), release and campaign `tinelli-2611-26395-followup-261129`. The draft requires authorized access and a private API token until publication. The [archive locator](archive.json) records the checksums and the historical cluster location.

From the repository root, fetch and restore to a fresh scratch directory:

```sh
token="$HOME/.config/survey-bp/harvard-dataverse.token"
objects="/work/$USER/survey-bp-readback/tinelli-2611-26395-followup-261129"
restore_dir="/work/$USER/survey-bp-readback/restored-tinelli-followup"
python scripts/evidence_dataverse.py --release tinelli-2611-26395-followup-261129 "$objects" --campaign tinelli-2611-26395-followup-261129 --token-file "$token"
python scripts/evidence_storage.py restore "$objects/manifest.json" "$objects" tinelli-2611-26395-followup-261129 "$restore_dir"
```

The token file must have mode 600. After public release, omit `--token-file` if the dataset is public. The restored evidence is under `data/reproductions/tinelli-2611-26395/followup/results/`. It contains the exact source snapshot, producer, circuits, selections, paired shot ledgers, audit receipts, and Slurm records. An earlier independent restoration verified all 4,312 files. See the [research evidence guide](../../../../docs/research-evidence-storage.md#fetch-and-restore-from-harvard-dataverse) for prerequisites and verification details.

[aSCED source method](https://arxiv.org/html/2605.06547v2) ·
[Audited source baseline](../RESULTS.md)
