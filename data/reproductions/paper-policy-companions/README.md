# Paper policy companion campaign

The campaign reads a frozen research catalog and deduplicates matching
code, channel, physical rate and sweep ceiling. The launch binds 377
distinct graph and noise points to 381 budgeted comparisons across ten
views. Each point retains the original
datasets, papers, figures, code or circuit hashes, the source of its hard BP
sweep ceiling, and the declared policy exclusions. PriorTilt figure points
bind exact X- and Z-memory files at each noise rate. Local-only reference
budgets are identified explicitly for profile and controlled studies.
Yao and Pfister comparisons on four shared B1 inputs use separate ceilings.
The retained aSCED study adds 28 GB46, Toric128 and GB126 code-capacity
points and the BB144 XYZ circuit memory. Source matrix digests and the
largest published ensemble's per-path sweep cap bind those inputs.

The hard bound counts committed BP sweeps across every leg, branch and
decimation round. Separate CSS X and Z decoding split the whole-shot limit,
while independently sampled X and Z circuit memories each apply the
per-memory limit. A run can choose a smaller admitted cap. Ordinary
full-sweep and local/scheduled iteration units differ and are recorded
separately through the width and work fields.

Adaptive tuning starts from a baseline and several joint Sobol proposals.
Successive disjoint training cohorts move the search toward the measured
leaders and shrink the perturbations. Training includes both typical and
high-work syndromes. Finalist selection uses a separate screened sample.
Only fresh IID confirmation contributes to the displayed counts. The first
wave uses 64-shot blocks and stops after at least 128 samples and 20 failures,
or at a 512-shot cap. Circuit memories retain separate denominators. These
bounded samples accompany the historical studies as controlled comparisons.

The kernel search covers damping, min-sum scale and offset jointly for the
compatible variants. PriorTilt varies its phase probabilities, coefficients
and thresholds. Relay varies its initial memory, subsequent memory center
and span, and leg lengths. BPGD tunes sweeps per fixation and the total
round budget. Q-BPGD also tunes the fixation probability and decoder prior.
The tuned min-sum BPGD variants use separate routes. A numerically
infeasible proposal has a rejection receipt and the search continues.

The report gives CPU and GPU mean decode time per shot, mean decode time per
executed iteration, total sweeps, total basic BP operations and total decode
wall time in separate columns. One basic operation means one C2V scalar or
one V2C message-coordinate update. Time per iteration is the amortized
end-to-end decode wall time divided by the iterations, so it includes
controller overhead and any device transfers. The confirmation ledgers bind
the selected configuration, input identity, candidates and typed work.

The matrix includes all 26 policy families in the research policy catalog
on their supported operands. Pauli policies need a joint Pauli graph.
Construction U needs its source code and channel. Restart requires an
exact-distance operand or the registered B1 preset. A hardware row is
available where the selected policy has a corresponding qualified route.
For the H200 lane, CPU replays use the GPU-selected controls and sealed
confirmation prefix. CPU-only arms tune directly on CPU.

## Execution records

The first arrays are 62695605 for CPU, 62695606 for H200, and 62695607 for
matched CPU replay. Their original launch roots were under `/work/mg551`.
The group filesystem reached its storage quota during execution, so replacement
jobs reused sealed samples on scratch. Completed evidence is now in Harvard
Dataverse draft release `paper-policy-companions-261125-harvard-r1`, campaign
`paper-policy-companions-261125`. Follow the [archive download and restore
guide](../../../docs/research-evidence-storage.md#fetch-and-restore-from-harvard-dataverse);
draft access requires an authorized account and private token. The
[historical plans](../../../docs/evidence/historical-plans/README.md) are
also retained in the repository.

| Launch | Run directory | CPU | H200 | Matched CPU | Collector |
| --- | --- | ---: | ---: | ---: | ---: |
| Resume | `paper-policy-companions-resume-261125` | 62697722 | 62697723 | 62697724 | 62697725 |
| Serial and work accounting | `paper-policy-companions-serial-261125` | 62699231 | | | 62699232 |
| Separate B1 paper budgets | `paper-policy-companions-scopes-261125` | 62700998 | 62700999 | 62701000 | 62701001 |
| Standalone aSCED inputs and BB144 XYZ | `paper-policy-companions-retained-261125` | 62701631 | 62701632 | 62701634 | 62701645 |

Job 62701850 follows the four collectors, retries incomplete settings
with conservative proposals and schedules the merged audit. The saved
`dispatch.json` files record the full scheduler arguments. Each Slurm
array task groups several settings. Slurm controls concurrent allocations.

The workbench loads independently audited results in each paper's
**Tuned policy comparisons** section. The report includes coverage, the
exact configuration for each device and explicit pending states.

To refresh the comparison and workbench overlay, first restore that campaign to a fresh directory, set `restore_dir` to the restore destination, then run:

```bash
PYTHONPATH=src OPENBLAS_NUM_THREADS=1 .venv/bin/python \
  data/reproductions/paper-policy-companions/report.py \
  --root "$restore_dir/paper-policy-companions-261125" \
  --supplement "$restore_dir/paper-policy-companions-resume-261125" \
  --supplement "$restore_dir/paper-policy-companions-serial-261125" \
  --supplement "$restore_dir/paper-policy-companions-scopes-261125" \
  --supplement "$restore_dir/paper-policy-companions-retained-261125" \
  --publish web/research/policy-companions.json
```

Once `paper-policy-companions-final-261125` is present in the restored tree, include that root
as the last `--supplement` to incorporate the final recovery attempts.
