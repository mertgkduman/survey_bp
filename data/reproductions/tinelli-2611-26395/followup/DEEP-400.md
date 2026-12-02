# Deep BP and aSCED on mixed-alphabet detector models

This study keeps the 14 published circuit and rate inputs and the
settings selected on the earlier independent tuning stream. Untuned
BP uses neutral flooded sum-product. The four routes each have a
400-sweep ceiling. Plain BP uses one 400-sweep path, aSCED uses two
200-sweep paths or four 100-sweep paths, and every route stops a path
early on convergence.

Each decoder saves its plain candidate. The matched OSD-CS7 arm
invokes OSD once on the original detector model only if the decoder
admits no path. For aSCED the fallback uses the terminal bit posterior
of affine assignment zero. Both versions use the same BP computation.
The CPU BP timing therefore includes any terminal posterior extraction.

The paired stimulus is a fresh Stim stream. Each point stops at the
first shot where all eight arms have recorded at least ten wrong
logical observations. The counters distinguish wrong observations,
original detector nonconvergence, their overlap, controller
nonconvergence, and total failures of either type. Logical errors can
also occur on nonconverged shots. Nonconvergence alone contributes
zero to the target. The report includes confidence sequences, executed
work, and CPU timings.

The production root is `/work/mg551/nbdem-deep-261130`. It contains the
frozen source, settings, simulator inputs, checkpointed shot ledgers,
and a Slurm job index in `jobs.tsv`. A network filesystem read failure
required restarting some workers against the original sealed blocks.
The recovery worker in `recovery/` retries stale handles. The parallel
auditor in `auditor/` independently reconstructs every shot, compares
the detector and logical projections, validates the path work, and
checks the exact stopping prefix.

Production job 62983519 and recovery job 62987055 feed the final
audit array 62988914 and report job 62988915. The full `RESULTS.md` and
`final-results.csv` are written in the production root after the
final audit. Snapshot jobs 62988912 and 62988913 write separate interim
tables under `snapshot/`.

All 14 points have passed the final audit. At the two lowest BB72
rates the paired denominators were 35,185,806 shots at 0.0003 and
5,378,274 shots at 0.0005. All eight arms yielded at least ten wrong
logical predictions at each rate.

[Final 400-sweep results](deep-400-results.md) · [Audited measurements](deep-400-final.csv) ·
[Audit receipt](deep-400-audit.json) · [100-sweep follow-up](RESULTS.md) · [Frozen controls](selection.csv)
