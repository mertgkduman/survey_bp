# Experiment status, November 20 at 12:40–12:42 p.m. ET

The Slurm snapshot had 42 running experiment tasks using 383 CPUs.
The aSCED damping campaign used 220 of those CPUs. Two Toric128
validation tasks were queued for CPU capacity, and the 26 confirmation
points were waiting for their per-code selections.

| Campaign | Result status |
| --- | --- |
| aSCED sum-product damping | 14/21 screens complete. GB46 and Toric128 validation started. Seven GB126 screens are sampling. |
| aSCED paper campaign and tie controls | 173/178 complete. GB46 68/68, Toric128 68/70, GB126 37/40. |
| Standalone BP comparisons on aSCED codes | 78/78 audited. Tuned BP has lower block LER than regular BP at 26/26 rates. Tuned Q-BP has lower block LER than tuned BP at 26/26. |
| PriorTilt Fig. 1 XZ and Table 4 XYZ | 39/39 and 2/2 audited. All 41 published ordinates are inside the local pointwise intervals. |
| Regular and tuned BP on PriorTilt circuits | 28/28 audited. |
| Advanced decoder BP tuning | 8/11 audited. Tuned XYZ Relay-BP-5 reached both stops and is in audit. Two tuned PriorTilt points are sampling. |
| Native p-bit versus PriorTilt | 167/168 basis arms stopped, yielding 83/84 paired points. |
| Native p-bit majority voting | 72/84 basis arms stopped, yielding 35/42 paired points. |

Earlier results remain complete. LP1054 full stack closed 72/72
points and LP1054 Relay gamma closed 12/12 workers. Roffe BP, OSD-0/CS-10,
runtime-budget and search campaigns each report 218/218 workers. MacKay
paper-rate and isolated Q-BP studies verify 30/30 and 20/20 points. The
Yao BPGD completion verifies 77/77 points.

## aSCED damping

| Code and anchor | Control d = 0.1 | Best screen | Mean total BP sweeps per shot | Held-out candidates |
| --- | ---: | --- | --- | --- |
| GB46, p = 0.06 | 32/8,192 | d = 0.35 and 0.5, both 31/8,192 | 532.37 control, 549.06 at 0.35, 563.50 at 0.5 | 0.1, 0.35, 0.5 |
| Toric128, p = 0.075 | 64/8,192 | d = 0.2, 63/8,192 | 2,243.77 control, 2,335.29 at 0.2 | 0.1, 0.2, 0 |
| GB126, p = 0.06 | Sampling | Sampling | Pending the fixed sample size | Pending |

For Toric128, d = 0.5, 0.65 and 0.8 produced 147, 1,219 and 7,160
failures respectively on the same 8,192 shots. Most of the additional
failures were Type I. No damping coefficient had been selected.
[Damping trials](asced-damping-trials.csv) · [Confirmation status](asced-damping-confirmation.csv)

## Five remaining paper-campaign points

| Code | Paths | Physical p | Failures / shots |
| --- | ---: | ---: | ---: |
| Toric128 | 256 | 0.030 | 28 / 946,432 |
| Toric128 | 256 | 0.045 | 300 / 819,456 |
| GB126 | 64 | 0.030 | 56 / 315,648 |
| GB126 | 256 | 0.030 | 15 / 143,616 |
| GB126 | 256 | 0.040 | 131 / 147,712 |

For the largest ensembles, the digitized paper LER lies inside the
local pointwise interval at 6/8 finished GB46 rates, 5/8 Toric128 rates
and 5/6 GB126 rates. The GB126 paper curve uses weight-six splitters.
The local weight-six reconstruction matches those ordinates more closely
than the separately released data. [All aSCED rates](asced.csv)

## PriorTilt and p-bit follow-ups

- **Tuned Relay-BP-5, BB144 XYZ at p = 0.003.** The terminal receipt
  gives 20/508,417 X and 20/408,414 Z errors, for (7.36\times10^{-6})
  LER per cycle. Untuned Relay-BP-5 measured (1.17\times10^{-5}).
  The estimate fell 37% with overlapping pointwise intervals.
- **Tuned PriorTilt XZ at p = 0.001.** BB70 has 12/6,164,480 X errors
  and a stopped Z basis. GB102 has 18/11,034,112 Z errors and a
  stopped X basis. [Advanced tuning receipts](advanced-tuning.csv)
- **Separate native p-bit comparison.** The only remaining basis is
  PriorTilt X memory on BB144 XYZ at p = 0.003, at 7 errors in 64,256
  shots. Z reached 10 in 85,085. The worker array has 30 recorded
  failures. The live dependency for collector 62173306 is `afterany`,
  so it can start once the array ends. The ordered-prefix audit
  still requires all arms to have reached a stop. [Basis results](native-pbit.csv) · [Paired results](native-pbit-points.csv)
- **Seven-vote majority.** Among 11 circuit points where all arms reached
  a stop, valid-only voting had eight equal LER estimates, one lower and
  two higher than PriorTilt. Counting all votes raised the estimate at
  all 11. The largest measured BP-only work saving for valid-only
  voting was 8.84% on BB144 XZ at p = 0.004.
  [Basis results](native-majority.csv) · [Paired results](native-majority-points.csv)

[Slurm snapshot](scheduler.psv)
