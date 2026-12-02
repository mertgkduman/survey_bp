# Standalone affine ensembles on mixed-alphabet circuit faults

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
