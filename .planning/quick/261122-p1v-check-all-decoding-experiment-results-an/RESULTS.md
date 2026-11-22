# Decoding experiment status, November 22 at 6:16 p.m. ET

Two decoding experiment tasks were running on 40 CPUs. Both were
GB126 K256 damping confirmations. Other jobs in the user's queue
belonged to separate workflows.

| Campaign | Status |
| --- | --- |
| Original aSCED, including tie controls | 177/178 complete. GB126 K256 at p = 0.03 hit its 48-hour limit. The collector completed and published the partial grid. |
| aSCED sum-product damping | 24/26 rate points complete, including 18 reused GB46 and Toric128 control points. GB126 has 6/8 confirmations and two active rates. |
| aSCED CUDA replay | 146/146 audited on 19,186,596 matched CPU shots. All 31 changed outcome categories were on GB126. |
| Standalone BP on aSCED codes | 78/78 audited. Tuned binary BP has lower LER than regular BP at all 26 rates. Tuned Q-BP is lower again at all 26. |
| PriorTilt paper reproduction | 39/39 XZ and 2/2 XYZ audited. All 41 paper ordinates fall within the corresponding local pointwise intervals. |
| Regular and tuned BP on PriorTilt circuits | 28/28 audited. |
| Advanced decoder tuning | 11/11 audited. Collector 62150056 completed successfully. |
| Native p-bit comparison | 84/84 paired points audited. |
| Native seven-vote majority | 40/42 paired points stopped. Two workers timed out, and the final audit has an unsatisfied all-success dependency. |

MacKay, Yao BPGD, Roffe, and the two LP1054 studies remain complete.

## Original and tuned GB126 ensembles

The original K64 point at p = 0.03 stopped at 179 failures in one million
shots. The original K256 point at p = 0.04 stopped at 400 failures in
402,056 shots. The two digitized Fig. 5 ordinates lie within the respective
local pointwise intervals.

| Remaining GB126 runs | Physical p | Failures / shots | Scheduler status |
| --- | ---: | ---: | --- |
| Original K256, d = 0.1 | 0.03 | 97 / 651,520 | Timed out at the published checkpoint, job 62171530_138 |
| Tuned K256, d = 0.2 | 0.03 | 62 / 459,008 | Running, job 62237249_0 |
| Tuned K256, d = 0.2 | 0.04 | 387 / 397,568 | Running, job 62237249_1 |

At the newly completed tuned p = 0.05 point, LER fell from 0.004680
to 0.004480. Across all six completed rates, tuned LER is 0.7%–4.3%
lower, and the pointwise intervals overlap. On 124,293 common retained
shots across the six comparisons, damping changed 76 control failures to
successes and introduced 23 failures. The collector is waiting for the
two active tuned points. [Original rates](asced.csv) ·
[Damping confirmations](damping-confirmation.csv)

## Advanced circuit decoders and native voting

All 11 advanced tuning points used fewer mean BP sweeps than their
original reference. Three had lower LER estimates and eight had higher
estimates. The notable BB144 XYZ Relay-BP-5 result remains 7.36e-6
versus 1.17e-5 LER/cycle, with a 70% reduction in mean BP sweeps and
overlapping pointwise intervals.

The final BB70 XZ PriorTilt point at p = 0.001 stopped on 20 errors
in each basis. Its tuned LER/cycle is 2.16e-6 versus 3.96e-7 untuned,
about 5.46 times higher, with disjoint pointwise intervals. The tuned
run used 55% fewer BP sweeps per shot. [All 11 comparisons](advanced-tuning.csv)

The remaining BB144 XYZ majority-vote workers stopped at their 24-hour
wall-time limits. Full PriorTilt and valid-only voting both had four
X errors and five Z errors in 41,216 shots per basis at the last
checkpoint. The all-vote arm had already reached both 10-error targets.
The failed array dependency blocks collector 62236863.
[Majority-vote checkpoints](native-majority.csv)

[Slurm queue](scheduler.psv) · [Final accounting and time limits](accounting.psv)
