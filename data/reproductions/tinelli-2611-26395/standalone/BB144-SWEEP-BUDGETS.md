# BB144 comparisons at 60 and 80 sweeps per path

The experiment uses the same 12-round Z-memory circuits and five physical noise rates as the [32-sweep comparison](BB144-MIXED.md). Both longer caps keep the previously selected rate-specific tuned BP controls, categorical priors and two weight-four affine rows per graph. Each cap includes default mixed-alphabet BP, tuned mixed-alphabet BP and standalone aSCED at \(K=4,8,16,32,64,128,256\). Each limit applies to one BP path.

The 60- and 80-sweep arms share an independent Stim confirmation stream. The kernel saves both decisions from one flooding trajectory while preserving the work counts of each capped call. Qualification compares both snapshots, selected paths, terminal states and work against separate full trajectories. The likelihood proof can shorten the ensemble after it excludes any admissible candidate with a competing logical prediction at a lower or tied prior cost.

The follow-up confirmation jobs launch after the original 32-sweep table has passed its final audit. At each rate, the new study ends at the first shared shot where all 18 arms have at least ten logical errors. The audit reconstructs the original detector and observable projections, checks the selected paths, and fully replays the new widest-arm logical errors. The paired report gives the 80-minus-60 logical error-rate difference and pointwise 95% confidence bounds for each matching decoder.

The fraction of evaluated 32-sweep affine paths that reached the ceiling rose from 5.5% at 0.001 to 63.5% at 0.005. The diagnostic uses the first 16,384 paired shots at 0.001 and the audited stopping prefixes at the four other rates. [32-sweep cap diagnostic](</work/mg551/bb144-mixed-261203/bb144-32-cap-diagnostic.json>)

At 0.001, the sampler resumed the same shot sequence with the deeper likelihood proof used for the 32-sweep campaign. The proofs matched the selected detector validity and logical predictions for all 18 arms on 32 fresh qualification shots and eight previously untruncated pilot shots. Four fresh shots also passed full separate 60- and 80-sweep replay. The original and extended proof blocks carry their own provenance and the auditor checks each with its recorded proof. [Qualification](</work/mg551/bb144-budgets-261203/extended/qualification.json>) · [Paired pilot comparison](</work/mg551/bb144-budgets-261203/extended/pilot-audit.json>)

The audited rates table gives side-by-side counts, confidence bounds, and paired changes for each rate that has passed its exact-prefix audit. [Audited rates to date](</work/mg551/bb144-budgets-261203/bb144-budget-audited-rates.csv>) · [Audit receipt](</work/mg551/bb144-budgets-261203/bb144-budget-audited-rates-receipt.json>)

The Slurm job history and frozen inputs are under `/work/mg551/bb144-budgets-261203`. [Campaign jobs](</work/mg551/bb144-budgets-261203/jobs.tsv>)
