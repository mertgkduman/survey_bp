# Circuit decoder CPU and H200 scaling

The workload tests the four prototype routes from [spike 065](../065-circuit-controller-cuda/README.md) on the BB144, BB70, and GB102 circuits retained for the PriorTilt Figure 1 campaign. Each code contributes its published X- and Z-memory circuits at physical error probabilities of 0.001 and 0.002. The 12 contexts use the frozen circuit inputs and float64 decoder parameters from that campaign. The bounded BP-SF variant retains spike 065's min-sum root and four fixed syndrome-flip attempts. Its quality is specific to that circuit adaptation and budget.

Each of the 48 circuit–decoder trials uses the same 16-, 128-, 512-, and 1,024-shot prefixes on CPU and GPU. The consecutive 64 hard cases come from after index 1,023 and are selected solely by a 40-sweep plain min-sum stall. The study also measures the first 32 unfiltered and first 16 hard cases individually. The input receipts preserve source chunk hashes, original shot indices, and the graph representation. The GPU uses the same shot identities and seeds as the CPU. Both backends return the trivial candidate with zero sweeps and zero directed updates for a zero syndrome.

Each batch measurement is the median of three warm calls with rotating backend order on the same node. CPU measurements use one thread and a warm four-worker thread pool. GPU measurements include transfers, candidate/work readback, and the host portions of BeamSearch and BP-SF. Setup, JIT, sampling, and audit are outside timing. CPU calls construct their existing controller traces. The GPU returns candidates and work counters. GPU BeamSearch records speculative sweeps separately from the sweeps that count toward the CPU-compatible decision.

The collector checks file identities, exact shot order, invariance across nested prefixes, terminal candidates, work, and logical predictions. It recomputes detector parities and observable predictions directly from the original Stim DEM. Each trial also checks CPU worker-count invariance and the effect of isolating a shot from its batch.

## Results

All 48 circuit–decoder trials ran on one NVIDIA H200 per trial, with one- and four-worker Intel Xeon Platinum 8568Y+ CPU baselines on the same node. The audit covered 240 batch measurements, 96 single-shot latency summaries, and 52,224 distinct decoder–shot pairs. CPU and GPU agreed exactly on fault candidates, convergence, committed sweeps and directed edge updates, observable predictions, and failure outcomes.

The table reports the median speedup over four CPU workers across the 12 contexts. Each cell compares the same decoder, settings, and shots on both backends.

| Decoder | 16 shots | 128 shots | 512 shots | 1,024 shots | 64 hard shots | Median H200 shots/s at 1,024 |
|---|---:|---:|---:|---:|---:|---:|
| PriorTilt | 1.64× | 5.69× | 5.99× | 7.62× | 1.41× | 7,014 |
| Relay-BP | 1.49× | 6.02× | 9.96× | 8.67× | 2.26× | 13,251 |
| BeamSearch | 1.59× | 3.19× | 4.67× | 5.34× | 4.28× | 3,588 |
| Bounded BP-SF | 1.87× | 10.16× | 19.99× | 23.94× | 13.22× | 22,561 |

At 1,024 shots, the H200 beat four CPU workers in 12 of 12 contexts for PriorTilt and bounded BP-SF, and 11 of 12 for Relay-BP and BeamSearch. Median single-shot times across the unfiltered contexts were 2.08 / 4.15 ms for PriorTilt, 1.67 / 3.42 ms for Relay-BP, 2.19 / 4.66 ms for BeamSearch, and 2.08 / 4.31 ms for bounded BP-SF, in CPU / H200 order.

| Decoder | BB144 | BB70 | GB102 |
|---|---:|---:|---:|
| PriorTilt | 9.51× | 6.31× | 12.64× |
| Relay-BP | 10.35× | 8.67× | 11.75× |
| BeamSearch | 5.27× | 3.34× | 5.97× |
| Bounded BP-SF | 24.93× | 19.19× | 27.23× |

These 1,024-shot speedups are medians across the two bases and two noise rates for each code. The BB144, BB70, and GB102 graphs respectively have 936, 350, and 510 detectors and 30,672, 15,680, and 32,538 detector–fault edges.

- GB102 X memory illustrates the effect of the long-running shots. At p = 0.001 and p = 0.002, PriorTilt's longest shot grew from 62 to 6,160 sweeps and speedup fell from 23.56× to 1.13×. Relay-BP went from 76 to 18,080 sweeps and from 21.05× to 0.84×.
- BeamSearch did 10,698 extra speculative GPU sweeps on top of 163,215 committed sweeps across the twelve 1,024-shot batches. The end-to-end results include both the speculative work and the CPU-side ranking.
- The bounded BP-SF controller converged on 152 of 768 hard shots. Its speedups describe the bounded implementation at its configured stopping budget. The limited sample sizes support implementation agreement and timing comparisons.
- The initial GB102 X-memory BeamSearch run at p = 0.001 took approximately 28 s and 27 s per H200 call at 512 and 1,024 shots. The zero-syndrome rerun and two independent replications on three other H200 nodes took 118–119 ms and 212–216 ms, respectively. The retained ledgers agree across the three reruns. The cause of the initial timing anomaly is undetermined.

## Evidence

The result directory is `/hpc/group/pfisterlab/mg551/storage/circuit-cuda-scaling-261123`. It contains the exact GPU drivers used for the run, source hashes, Slurm CPU and GPU logs, the 12 input receipts, per-shot candidate and work ledgers, and all timed calls. Slurm preparation ID `62546297`. H200 first-pass array ID `62546298`.

The primary comparison, latency, and figure are under `shortcut/`. Its 48 trial records combine the 28 first-pass trials with nonzero syndromes throughout and the 20 rerun trials from array `62550968` on contexts with at least one zero syndrome. Both passes used the same circuit, shot IDs, controller settings, and timing procedure. The initial trials remain in the parent folder. BeamSearch replications `62550969` and `62550970` are in `replicate-a/` and `replicate-b/`.

To regenerate the CSVs and plot from retained evidence, run the collector from the repository root with that directory as the argument.

```bash
run_dir=/hpc/group/pfisterlab/mg551/storage/circuit-cuda-scaling-261123/shortcut
PYTHONPATH="$PWD/src:$run_dir/frozen" .venv/bin/python \
  .planning/spikes/066-circuit-cuda-scaling/collect.py "$run_dir"
```
