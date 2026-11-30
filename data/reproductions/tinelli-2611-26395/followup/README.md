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

The archive locator records the shared group directory and its checksum.
Set `archive` to that directory and restore into a new target directory.

```sh
python scripts/evidence_storage.py restore "$archive/manifest.json" "$archive" \
  tinelli-2611-26395-followup-261129 "$restore_dir"
```

The restored evidence is under `data/reproductions/tinelli-2611-26395/followup/results/`.
It contains the exact source snapshot, producer, circuits, selections,
paired shot ledgers, audit receipts, and Slurm records. An independent
restoration verified all 4,312 files.

[aSCED source method](https://arxiv.org/html/2605.06547v2) ·
[Audited source baseline](../RESULTS.md)
