# Fixed-shot repeats for workbench error bars

The workbench now uses independent repeat measurements at selected physical-error rates. The simulations reuse the original circuits or code matrices, channels, decoder controls, and outcome definitions. The archive contains the repeat plans, source checksums, seeds, and per-shard audit receipts. The source tables provide the earlier measurements and any reported paper values.

## Coverage

| Paper or comparison | Repeated scope | Narrower intervals | Median reduction |
| --- | --- | ---: | ---: |
| Roffe et al. | Toric BP and Q-BP in the canonical Figure 3 dataset | 17/17 | 60.4% |
| MacKay et al. | Fixed-policy BP, Q-BP, and unicycle decoding in the paper-rate study | 9/9 | 58.4% |
| Yao et al. | Direct BPGD and matched-marginal Q-BP | 21/21 | 60.4% |
| Panteleev and Kalachev | Selected LP1054 decoder settings in Example 4 | 25/25 | 60.6% |
| Wursthorn et al. | Toric128 MWPM and cMWPM at physical error rates of 1.5% and 3% | 4/4 | 61.6% |
| BeamSearch and RelayBP | The selected BB72 profiles at 5% and 8%, with both damping settings | 8/8 | 50.4% |
| BP-SF | All 12 original BB72 factorial arms at 5% and 8% | 24/24 | 50.5% |
| PriorTilt Figure 1 | PriorTilt, BeamSearch, and RelayBP at the two highest BB144 rates and at the highest BB70 and GB102 rates | 12/12 | 49.3% |

The new 95% intervals are narrower at 120 of 120 settings. The median width reduction is 55.3%, measured on the probability scale. For example, Toric128 cMWPM at 1.5% physical error has 24 failures in 10,000,000 repeat shots and a 70.9% narrower interval.

The code-capacity repeats targeted points with 1–35 observed failures and at least four times as many new shots as in the original point. The number of shots was fixed before running. The code-capacity plans cap the work per point and spread repeats across the transition region of each measured curve. The audit bundle includes three single-rate settings. The browser requires at least two physical-error rates under the same configuration to draw a curve.

The four Wursthorn points use 10 million new physical draws at 1.5% and 3 million at 3%. The two decoders share each draw. The two BB72 studies use 2,048 and 5,120 new physical draws at their respective rates, paired across the tested configurations within each study. The chosen BeamSearch and RelayBP profiles come from the original selection lock.

The binomial intervals are two-sided 95% Clopper–Pearson intervals computed from the new fixed samples. PriorTilt retains two independent denominators. Each memory basis has a 97.5% exact interval. The two lower bounds and the two upper bounds are summed and divided by the recorded number of syndrome cycles to give a simultaneous interval with at least 95% nominal coverage. The point estimate is the sum of the two basis error rates divided by the number of cycles. The earlier target-stopped counts are published separately from these fixed-shot estimates.

Very rare Roffe BP-OSD and Wursthorn aSCED points remain limited by their low observed failure counts. Figure 4 of Wursthorn uses a conditional Type I failure fraction. Its denominator is the total number of observed failures.

## Evidence and reruns

- [Measurements and original point bindings](measurements.json)
- [Compressed plans and audit receipts](audits.json.gz)
- [Historical snapshot setup](stage_frozen.py)
- [Code-capacity worker](code_capacity.py), [Wursthorn worker](wursthorn.py), [BB72 worker](bb72.py), and [PriorTilt worker](priortilt.py)
- [Aggregation and interval calculations](collect.py)

The archive records the selected settings and individual shard commitments. `code-capacity` receipts bind verified terminal summaries to the original control and fresh seed. The Wursthorn audit regenerates every physical sample and independently checks the original parity and logical outcome. The BB72 BeamSearch and RelayBP audit replays every decode. The BP-SF audit uses the historical canonical verifier on every terminal. For two BP-SF shards, the same canonical validator replayed the completed ledgers in parallel. A completed shard reproduced the serial receipt byte for byte. PriorTilt independently verifies the original detector and observable equations and replays chunk endpoints, including controller work. Individual ledgers are stored on HPC scratch. The run location is recorded in the [local GSD task](../../../.planning/quick/261203-h2e-improve-precision-of-measured-curves-acr/run-root.txt).

From the repository root, create a new work directory and reconstruct the pinned source snapshots with the project environment.

```bash
study=data/reproductions/workbench-precision-261203
repeat_work=$(mktemp -d /work/$USER/workbench-precision-replay.XXXXXXXX)
.venv/bin/python "$study/stage_frozen.py" . "$repeat_work"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 NUMBA_NUM_THREADS=1 MKL_NUM_THREADS=1

PYTHONPATH="$repeat_work/frozen/src" .venv/bin/python "$study/code_capacity.py" "$repeat_work" --freeze
PYTHONPATH="$repeat_work/prior-frozen/src" .venv/bin/python "$study/priortilt.py" "$repeat_work" --freeze
.venv/bin/python "$study/bb72.py" "$repeat_work" fair --freeze
.venv/bin/python "$study/bb72.py" "$repeat_work" bpsf --freeze
.venv/bin/python "$study/wursthorn.py" "$repeat_work" --original /path/to/historical-wursthorn-run
```

The historical Wursthorn root needs `frozen/late`, `frozen/collector/grid.json`, `source`, and the four original point manifests identified by the plan. The worker checks their hashes before using them. Replace `--freeze` with `--index N` to run a single task. The Wursthorn worker uses `--index N` after its plan is created. Run the indices defined in each plan under the same environment. After all audits finish, rebuild the compact bundle with `collect.py`.

```bash
.venv/bin/python "$study/collect.py" "$repeat_work" . "$repeat_work/checked"
```

A repeat of the same task uses the same sampling identity. Timings may differ across nodes. The verified counts, model bindings, and deterministic shot checks are the reproducibility targets.
