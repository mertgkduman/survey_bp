# Experiment status, November 20 at 12:07 ET

Slurm showed 26 running experiment tasks using 158 CPUs. Five aSCED
paper-campaign points, three advanced tuning confirmations and 18
native p-bit workers were running.

| Campaign | Available results | Status |
| --- | ---: | --- |
| aSCED paper campaign including tie controls | 173/178 complete | Five running. GB46 68/68, Toric128 68/70, GB126 37/40. |
| aSCED standalone BP comparisons | 78/78 audited | Collector 62172658 completed. |
| PriorTilt Fig. 1 XZ | 39/39 audited | All paper values lie inside the local pointwise intervals. |
| PriorTilt Table 4 XYZ | 2/2 audited | Both paper values lie inside the local pointwise intervals. |
| Ordinary and tuned BP on PriorTilt circuits | 28/28 audited | Collector 62119946 completed. |
| Advanced decoder tuning | 8/11 audited | BB70 and GB102 tuned PriorTilt and BB144 XYZ tuned Relay-BP-5 are sampling. |
| Native p-bit and PriorTilt | 83/84 decoder points at a stop | XYZ BB144 PriorTilt at p = 0.003 is the remaining point. The final audit is pending on the all-success array dependency. |

LP1054 full stack, LP1054 Relay gamma and Roffe OSD remain complete at
72/72, 12/12 and 218/218 points.

## Standalone BP at the aSCED tuning anchors

| Code | Physical p | Regular BP block LER | Tuned BP | Tuned Q-BP |
| --- | ---: | ---: | ---: | ---: |
| GB46 | 0.06 | 0.23529 | 0.20284 | 0.10291 |
| Toric128 | 0.075 | 0.72202 | 0.62112 | 0.13382 |
| GB126 | 0.06 | 0.36232 | 0.22936 | 0.07306 |

All six tunings selected min-sum and damping 0.5. GB46 binary BP
selected offset 0.2 and GB46 Q-BP selected scaling 0.8. All other
selected scales and offsets are 1 and 0. Tuned BP estimates were lower
than regular BP at all 26 rates, with disjoint pointwise intervals at
18. Tuned Q-BP estimates were lower than tuned BP at all 26 rates,
with disjoint pointwise intervals at all 26 and fewer mean directed
edge updates per shot at 21. On GB126, tuned Q-BP had lower LER than
the local BP+OSD-CS10 run at all eight shared rates.

Five aSCED ensemble points continue. The two Toric128 points are
K256 at p = 0.03 and 0.045. The three GB126 points are K64 at
p = 0.03 and K256 at p = 0.03 and 0.04. At the completed GB126
anchor p = 0.06, K16, K64 and K256 measured 0.02840, 0.02279
and 0.01739 respectively.

## PriorTilt

BB144 XYZ at p = 0.003 measured 9.001e-6 LER/cycle for PriorTilt
and 1.174e-5 for Relay-BP-5. The paper gives 1.039e-5 and 1.096e-5.
Ordinary XYZ BP measured 2.877e-3. Tuned BP measured 2.694e-3
with overlapping intervals and mean sweeps rising from 3,027 to 3,144.

The newly audited Relay-BP tuning measurements at p = 0.001 rose
from 9.801e-7 to 1.780e-6 on BB70 and from 4.413e-7 to 5.732e-7
on GB102. Both comparisons have overlapping intervals. The remaining
tuned Relay-BP-5 confirmation has 19/20 X and 20/20 Z errors.

The separate native p-bit campaign has 166/168 basis runs at a stop.
Its remaining reference arm, XYZ BB144 PriorTilt, has five errors in
51,968 X shots and eight in 71,936 Z shots in the running receipts.
The original array has 30 failed workers. Its final collector
62173306 requires the array to exit successfully and remains pending.

[Current aSCED points](asced.csv) · [Audited standalone comparisons](../../../../asced-standalone-bp-261119/comparison.csv) ·
[Advanced tuning](advanced-tuning.csv) · [Slurm snapshot](scheduler.tsv)
