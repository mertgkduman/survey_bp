# Experiment status, November 20 at 00:49 ET

Slurm showed 39 running experiment tasks using 393 CPUs. The standalone
aSCED BP array, its tuning jobs and other pending decode tasks are waiting
for capacity under the lab account's 400-CPU limit.

| Campaign | Results available | Remaining |
| --- | ---: | --- |
| Wursthorn aSCED and strict-tie tests | 154/178 complete | 12 running and 12 queued |
| Standalone aSCED BP, tuned BP and tuned Q-BP | 0/78 complete | 26 regular points and six tuning tasks await CPUs. The 52 tuned confirmations wait on their selections. |
| PriorTilt Fig. 1, XZ | 39/39 audited | All 39 published values are inside local pointwise 95% intervals. |
| PriorTilt Table 4, XYZ | 1/2 audited | Relay-BP-5 has 19/284,416 X-memory errors and 20/282,118 Z-memory errors in the running receipt. |
| Ordinary and tuned BP on PriorTilt circuits | 25/28 audited, two more finished sampling | Both GB102 XZ runs at p = 0.0005 await audit. BB144 XYZ tuning selected damping 0.5, scale 1 and offset 0. Its evaluation waits on CPUs. |
| Advanced decoder tuning | 6/11 audited | Five confirmations are sampling. |
| Separate native p-bit/PriorTilt campaign | 111/168 basis runs at a stop, yielding 50/84 completed decoder points | 19 workers running. The original array shows 29 failures and its audit job is pending. |

The LP1054 stack, LP1054 Relay gamma tuning and Roffe OSD-0/CS-10
campaigns are complete at 72/72, 12/12 and 218/218 respectively.

## New aSCED results

GB46 is at 66/68, Toric128 at 65/70, and GB126 at 23/40. At Toric128
p = 0.075 the larger ensembles lower both LER and the Type I fraction.

| Method | Block LER | Type I / II among 400 failures | Paper Type I fraction |
| --- | ---: | ---: | ---: |
| OBP4 | 0.05196 | 318 / 82 | 76.1% |
| OBP4-aSCED16 | 0.01529 | 64 / 336 | 15.5% |
| OBP4-aSCED64 | 0.009050 | 7 / 393 | 2.49% |
| OBP4-aSCED256 | 0.006919 | 1 / 399 | 0.256% |

Correlated matching measured 0.01410 at the same rate. The aSCED256
Type I percentage is 0.25%, close to the paper value. The paper's
aSCED256 LER is 0.007907, slightly above the local 95% interval
[0.006259, 0.007610].

The reconstructed weight-6 GB126 aSCED16 arm has seven of eight
rates complete. At p = 0.06 it measured 0.02840 block LER
[0.02572, 0.03121], versus 0.02865 in the paper and 0.15968 for
local BP+OSD-CS10. Five of seven paper ordinates lie in local
pointwise intervals.

## PriorTilt and tuning

Original XYZ PriorTilt remains at an audited 9.001e-6 LER/cycle
[5.103e-6, 1.410e-5] versus the paper's 1.039e-5. The two GB102
XZ BP points at p = 0.0005 each finished with 18 X errors and
13 Z errors at 100 million shots per basis. Their terminal receipts
give 3.444e-8 LER/cycle pending audit.

Tuned Beam Search has two new audited results at p = 0.001.
For BB70 the estimate rose from 1.081e-6 to 2.557e-6 and intervals
overlap. For GB102 it rose from 6.145e-7 to 2.846e-6 with disjoint
intervals. The previously audited BB144 XYZ PriorTilt tuning point
remains 7.992e-5 versus 9.001e-6 for the original, with disjoint intervals.

## Separate native p-bit study

The live dispatch binds 45,021 blocks in ordered prefixes. At BB144
XZ p = 0.003, full PriorTilt measured 5.842e-5 LER/cycle, pure native
p-bits measured 2.918e-4, and the four hybrids measured 6.731e-4
to 8.976e-4. These estimates use ten errors per basis. Terminal counts
here come from the live dispatch and await its final audit. The worker
logs report duplicate block publication errors. The original audit job
62173306 depends on all array tasks succeeding.

[aSCED rate results](asced.csv) · [Standalone BP](asced-bp.csv) ·
[PriorTilt follow-ups](priortilt-followups.csv) ·
[Native p-bit basis results](native-pbit.csv) · [Slurm snapshot](scheduler.tsv)
