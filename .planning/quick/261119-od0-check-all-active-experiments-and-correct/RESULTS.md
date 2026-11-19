# Experiment snapshot, November 19 at 17:36 ET

| Campaign | Complete | Current status |
| --- | ---: | --- |
| Wursthorn aSCED and strict-decision tests | 111/178 | 11 running on 144 CPUs and 56 waiting at the association CPU limit |
| PriorTilt Fig. 1 XZ | 39/39 audited | Complete. All 39 author ordinates lie in local pointwise 95% intervals. |
| PriorTilt Table 4 XYZ | 1/2 audited | Relay-BP-5 is still sampling on 50 CPUs. |
| Ordinary and tuned BP on PriorTilt circuits | 25/28 audited | Both GB102 XZ runs at p = 0.0005 are sampling. BB144 XYZ tuning is in round 2 and its evaluation awaits selection. |
| Advanced decoder tuning | 4/11 audited | Seven confirmations are sampling on 140 CPUs. |

The scheduler showed 22 running experiment tasks using 394 CPUs. Four
collectors are waiting on dependencies. The older LP1054 full-stack,
LP1054 Relay gamma and Roffe OSD campaigns remain complete at 72/72,
12/12 and 218/218 respectively.

## Wursthorn aSCED

GB46 has 48/68 complete points including the four strict-decision controls.
Toric128 has 47/70 and GB126 has 16/40. The two GB126 baseline curves have
eight points each and all 24 reconstructed weight-six ensemble points
await CPU capacity. The eight GB126 BP+OSD-CS10 paper ordinates are inside
the local pointwise intervals. The eight plotted GB126 OBP4 baseline
ordinates are all above the corresponding local intervals. Four of eight
released author OBP4 values are inside the local intervals.

| GB46 arm | p | Default canonical LER | Strict-decision LER | Released author LER |
| --- | ---: | ---: | ---: | ---: |
| BP4 | 0.03 | 0.01472 | 0.02085 | 0.01885 |
| BP4 | 0.06 | 0.11474 | 0.12690 | 0.12782 |
| BP4-aSCED16 | 0.03 | 0.005148 | 0.006623 | 0.006652 |
| BP4-aSCED16 | 0.06 | 0.06234 | 0.07072 | 0.07054 |

Both strict BP4-aSCED16 comparisons agree closely with the author release.
The Fig. 2 ordinary BP4 curve matches the released Toric128 ordinates
numerically and its comparison with GB46 remains flagged. At Toric128
p = 0.075, Type I failures account for 318/400 (79.5%) under OBP4 and
64/400 (16.0%) under OBP4-aSCED16. The corresponding Fig. 4 estimates are
76.1% and 15.5%. The report formats the Fig. 4 fractions separately from LER.

## PriorTilt follow-ups

At BB144 p = 0.003, original XYZ PriorTilt measured 9.001e-6 LER/cycle,
with pointwise 95% interval [5.103e-6, 1.410e-5]. The released Table 4
value is 1.039e-5. The retained X and Z counts are 20/491,003 and
20/297,260. XYZ Relay-BP-5 has 11/211,072 and 14/211,200 errors in its
running receipts. Both GB102 plain and tuned BP runs at p = 0.0005 have
17/~76.8M X errors and 10/~76.8M Z errors in running receipts.

| BB144 at p = 0.003 | Original LER/cycle | Tuned LER/cycle | Damping / scaling / offset |
| --- | ---: | ---: | --- |
| XZ PriorTilt | 5.574e-5 | 6.771e-5 | 0.25 / 1.0 / 0.0 |
| XZ Relay-BP | 1.187e-4 | 1.007e-4 | 0.15 / 0.9 / 0.5 |
| XZ Beam Search | 1.312e-4 | 1.295e-4 | 0.35 / 0.9 / 0.0 |
| XYZ PriorTilt | 9.001e-6 | 7.992e-5 | 0.50 / 0.9 / 0.0 |

The three XZ tuned intervals overlap the original intervals. The tuned XYZ
PriorTilt estimate is 8.88 times the original and their intervals are
disjoint. Ordinary XYZ BP at the same physical rate and with 18,080 sweeps
has an audited LER/cycle of 2.877e-3.

[aSCED points](asced.csv) · [PriorTilt follow-ups](priortilt-followups.csv) ·
[Slurm queue](scheduler.tsv)
