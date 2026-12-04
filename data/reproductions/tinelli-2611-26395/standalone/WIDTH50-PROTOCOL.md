# Tuned BP and aSCED through K=256 on three Z-memory circuits

The comparison covers all 14 physical error rates in Tinelli Figure 3 across BB72, color d=5 and surface d=5. The tuned mixed-alphabet BP baseline uses 32 sweeps at most. The aSCED widths are 4, 8, 16, 32, 64, 128 and 256 paths, each capped at 32 sweeps. They use nested prefixes of the frozen 64-graph banks with two weight-four affine rows per graph. All arms use the same per-rate [frozen BP settings](../followup/selection.csv) and emit their BP or aSCED terminal predictions without post-processing. The banks come from the [affine path allocation study](FACTORIAL.md).

At a given rate every arm sees the same physical faults. The sampler draws site counts and fault states under the circuit noise model conditioned on at least two faulty sites. BB72 keeps its [audited representative prefix](BB72-TEN-ERRORS.md) and adds independent draws. Color and surface use newly sampled prefixes. The sampler stops at the first chronological shot where all eight widths have at least 50 wrong logical predictions. Each rate can use up to 128 million new conditional shots. Zero- and one-fault contributions are exact.

The [point table](width50-audited.csv) gives logical, detector and block counts and their weighted rate estimates. The intervals are pointwise 95% beta-binomial confidence sequences. For BB72, the confidence sequences for the earlier cohorts and the new draws are combined with a Bonferroni allocation. The denominator in the count columns is the number of representative multiple-fault draws. In Figure 3, Type I is any detector mismatch and Type II is a wrong logical prediction with matched detectors. In the logical-error view, Type I is a joint detector mismatch and wrong logical prediction. Mean sweeps per shot count the completed BP sweeps across the visited paths, with the same physical weighting used for the rates.

The [audit receipt](width50-audited.json) binds the table to 32 lane receipts per rate. The audit regenerates the draws, scores terminal candidates against the original detector and observable maps, checks path work and verifies the stopping shot. Full-width replays test the certified early exits and observed maximum-width logical errors.

## Replay

Restore the [frozen factorial inputs](factorial-archive.json) and the [BB72 predecessor](bb72-ten-archive.json). Use the environment in the repository and the same circuits and grouped-model producer as the factorial input snapshot. Use a fresh run directory and copy the public width runner and its imports into its `frozen` source tree as in the [standalone replay instructions](README.md). The preparation step binds the circuits, model, graph banks and selected controls to the per-rate manifests. It also compiles the likelihood certificate.

```bash
study=data/reproductions/tinelli-2611-26395
driver="$study/standalone"
export PYTHONPATH="src:$study:$study/followup:$driver"
python "$driver/width50.py" prepare "$run" "$factorial_root" "$bb72_root"
```

Place `bb72-ten-work.csv` and `bb72-ten-work.json` in the new run directory. Start `width50_supervise.py RUN PYTHON` with the frozen `PYTHONPATH` and adjust the Slurm partition and resource settings to your site. It runs the qualification, resumes sealed sampling blocks, dispatches lane audits and writes `width50-audited.csv` and `width50-audited.json`. The original sampling checkpoints and per-shot ledgers are in the Duke campaign run directory `/work/mg551/nbdem-width50-261203`.
