# Standalone affine ensembles on mixed-alphabet circuit faults

The path-allocation study compares two, four and six affine splitters at matched path counts on all 14 Tinelli inputs. It keeps the BP and overcomplete BP controls and extends the three high-rate anchors to 256 paths. [Path-allocation findings and protocol](FACTORIAL.md) · [Measured curves and counts](FACTORIAL-RESULTS.md)

The BB72 precision study keeps the tuned per-rate settings and runs standalone BP and aSCED through 256 paths at all four BB72 rates. [Measured BB72 curves and counts](BB72-WIDTH-RESULTS.md) · [Protocol and sampling](BB72-WIDTH.md)

The audited follow-up records at least ten logical errors at every BB72 width and rate. [Measured curves and paired results](BB72-TEN-ERRORS.md) · [Continuation protocol](BB72-TEN-ERRORS-PROTOCOL.md)

The BB144 comparison uses default BP, tuned BP and aSCED through 256 paths on five noise rates of the 12-round Z-memory circuit. [BB144 protocol and live results](BB144-MIXED.md)

This controlled study tests whether affine splitting helps BP on Tinelli's surface d5, color d5 and BB72 memory circuits. The original mixed-alphabet variables, categorical priors, detector rows and logical maps define each problem. Every arm emits its own correction from BP on the specified graphs. Detector consistency and wrong logical predictions are scored independently on every sampled shot.

## Design

The two base graphs use original checks (BP) or original checks plus sparse redundant parity checks (overcomplete BP, abbreviated OBP). Each has a single-path control. The ensembles append two independent affine equations to each graph and enumerate all four right-hand sides. A four-path ensemble uses one splitter pair. A sixteen-path ensemble uses four different pairs. The design crosses both graph families with affine weights 2, 4 and 6. Wursthorn et al. used weight 4 for GB46 and toric decoding and weight 6 for GB126. Their Figure 2 identified increasing the number of distinct graphs as a promising way to spend additional paths. The present experiment applies that construction to circuit fault variables. [aSCED, Sections V–VI](https://arxiv.org/html/2605.06547v2) · [Mixed DEM, Sections III–V](https://arxiv.org/html/2611.26395v1)

Two comparisons expose the effect of allocating more sweeps to a larger ensemble. The first caps the sum of the constituent sweep limits at 128. The second gives every constituent up to 32 sweeps, including the single-path controls. Within a given code and noise rate, every arm inherits the same previously frozen BP update parameters. The selected candidate minimizes the negative log of the original joint fault prior among all paths satisfying the original detectors. Stable path order resolves ties. If no path satisfies the detectors, the decoder emits the first path's terminal estimate. With zero detector syndrome it returns the all-zero candidate directly. The ledgers record directed message counts and warm single-thread wall time, including path selection. Slurm assigned several CPU models. [Tuned controls](../followup/selection.csv)

## Sampling and selection

Screening uses 256 fresh, unfiltered, paired Stim shots at the highest published rate of each circuit. For each circuit, budget and graph family, select the affine arm with the fewest wrong logical observations, breaking ties by block failures, total directed messages and stable arm identifier. A block failure is a wrong logical prediction or a mismatch with the original detector syndrome. Freeze the winners before opening the independent confirmation stream.

Confirmation uses 1,024 unfiltered paired shots per published circuit/rate pair, with the selected ensembles and corresponding single-path controls at all 14 points. Each rate within a circuit uses the structural choice made at that circuit's screening rate. Every estimate has a fixed denominator. Low-rate zero counts supply upper bounds. Performance conclusions use confirmation, keep circuit families separate and compare the two budget conventions separately.

### Large ensembles at the three anchor rates

The paper also tested 64 and 256 paths. Before inspecting confirmation results, we specified a width study on its first 256 held-out shots at each high-rate anchor. For each graph family, keep the weight picked by the fixed-depth screen, give each path 32 sweeps, and retain the same two affine equations per graph. Increase the number of distinct splitter graphs from 1 to 4, 16 and 64. The resulting 4-, 16-, 64- and 256-path lists are nested, so every size can be scored against the same single-path baseline on the same samples. The three anchor cohorts are subsets of confirmation and share their shot identities.

## Replaying the study

From the project root, choose a new output directory and the qualified Tinelli input directory containing the three source circuits and the compiled producer. The freeze step checks their identities and records the full source snapshot and parameter table. Run the screen, audit it, and use the resulting frozen choices to run the confirmation. The commands below use Slurm. Wait for each array to finish before invoking its audit. For individual blocks, the same frozen runner accepts the case, stage, arm, and block recorded in the task CSV.

```sh
st=data/reproductions/tinelli-2611-26395/standalone
run=/work/mg551/nbdem-standalone-replay
inputs=/work/mg551/nbdem-deep-261130
.venv/bin/python "$st/freeze.py" "$run" "$inputs"
export PYTHONPATH="$run/frozen/src" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
frozen="$run/frozen/$st"
.venv/bin/python "$frozen/dispatch.py" submit "$run" screen
# Once the screen array finishes
.venv/bin/python "$frozen/audit.py" "$run" screen --workers 3
.venv/bin/python "$frozen/dispatch.py" submit "$run" confirm
# Once the confirmation array finishes
.venv/bin/python "$frozen/audit.py" "$run" confirm --workers 3
.venv/bin/python "$frozen/plot.py" "$run/confirm-audit.csv" "$run/confirmation.png"
```

## Nested large-ensemble extension

A separate, predeclared extension uses the 256 shots in blocks 0–3 of the primary confirmation stream at the three highest-rate anchors. For each code and graph family, the weight is the frozen depth-32 screening choice. It fixes 32 sweeps per path and evaluates the nested first 4, 16, 64 and 256 paths of one 64-graph bank. Each graph has two affine equations and four assignments. The first four graphs match the primary four-graph bank exactly. A seeded generator supplies the remaining distinct splitter pairs. Swapping the order of two forms counts as the same pair. Equal-weight BP and OBP banks have identical affine forms. OBP adds 15 redundant detector checks for surface d5, 11 for color d5 and 24 for BB72. The selected color weights differ between BP and OBP.

The 384 segment jobs each process four graphs and one 64-shot block. The collector verifies every segment hash and sample, the original and augmented parity of each candidate, joint-prior selection, all-path work and independent joint detector/observable GF(2) rank. It checks the selected primary K4/K16 path candidates and work exactly and verifies the primary K1 controls against the original ledgers. Output intervals are pointwise fixed-sample intervals. The paired table gives discordances, exact McNemar p-values and conservative bounds on the failure-rate difference. Zero failures in 256 shots give a 95% upper endpoint of 0.0143. Width-study timing sums warm per-path wall-clock calls across segment jobs. Graph setup and final selection are excluded.

The Pfister Lab archive holds the per-shot ledgers, frozen graph banks and source files. The original scratch run is `/work/mg551/nbdem-standalone-width-v2-261201`. The earlier `/work/mg551/nbdem-standalone-width-261201` contains six preliminary pilots with family-dependent graph generation. [Archive locator](archive.json) · [Results](width-results.csv) · [Paired K1 comparisons](width-pairs.csv) · [BP/OBP comparisons](width-redundancy-pairs.csv) · [Audit](width-audit.json)

To reproduce on the same cluster, first restore the primary experiment's complete inputs, selected choices and audited confirmation path ledgers. The source, producer, selection, choices and circuit hashes must match the original manifests. Use a fresh destination and run from the repository root. The scheduler settings below reproduce the submitted resource limits. Adapt the account and partitions for the target site. The pilot tasks are a subset of the full array and are reused after receipt checks.

```bash
primary=/work/mg551/nbdem-standalone-261201
width_root=/work/$USER/nbdem-width-replay
study=data/reproductions/tinelli-2611-26395/standalone
interpreter="$PWD/.venv/bin/python"

"$interpreter" "$study/freeze.py" "$width_root" "$primary"
frozen="$width_root/frozen/data/reproductions/tinelli-2611-26395/standalone"
export PYTHONPATH="$width_root/frozen/src"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1

srun --account=pfisterlab --partition=common,scavenger --cpus-per-task=1 --mem=6G --time=01:00:00 \
  "$interpreter" "$frozen/width.py" prepare "$width_root" "$primary"
srun --account=pfisterlab --partition=common,scavenger --cpus-per-task=1 --mem=6G --time=01:00:00 \
  "$interpreter" "$frozen/width_bank_audit.py" "$width_root"
sbatch --wait --account=pfisterlab --partition=common,scavenger --array=0,64,128,192,256,320%6 \
  --cpus-per-task=1 --mem=4G --time=01:00:00 --output="$width_root/logs/pilot-%a.log" \
  "$frozen/width_worker.sh" "$width_root" "$interpreter"
srun --account=pfisterlab --partition=common,scavenger --cpus-per-task=1 --mem=6G --time=01:00:00 \
  "$interpreter" "$frozen/width_pilot_audit.py" "$width_root" "$primary"
sbatch --wait --account=pfisterlab --partition=common,scavenger --array=0-383%64 \
  --cpus-per-task=1 --mem=4G --time=01:00:00 --output="$width_root/logs/width-%a.log" \
  "$frozen/width_worker.sh" "$width_root" "$interpreter"
srun --account=pfisterlab --partition=common,scavenger --cpus-per-task=3 --mem=12G --time=02:00:00 \
  "$interpreter" "$frozen/width_audit.py" "$width_root" "$primary" --workers 3
srun --account=pfisterlab --partition=common,scavenger --cpus-per-task=1 --mem=3G --time=00:10:00 \
  "$interpreter" "$frozen/width_compare.py" "$width_root"
```

Sample bytes are tied to the recorded Stim version, circuit, phase, case and block seeds. Warm times vary with hardware and scheduler conditions. The compact files describe these specific 256-shot cohorts and do not establish rare-event performance.
