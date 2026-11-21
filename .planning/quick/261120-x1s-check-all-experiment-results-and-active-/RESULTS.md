# Experiment status, November 20 at 11:49 p.m. ET

Nine experiment tasks used 130 CPUs. Six were GB126 aSCED points,
one was the BB70 PriorTilt tuning confirmation, and two were native
majority-vote workers. Slurm also showed an interactive session and a
separate project's closeout workflow.

| Campaign | Status |
| --- | --- |
| aSCED paper campaign and tie controls | 175/178 terminal. GB46 and Toric128 are complete. Three GB126 low-rate points are sampling. |
| aSCED sum-product damping | 23/26 rate points terminal. GB46 and Toric128 selected 0.1 and reuse all 18 original results. GB126 selected 0.2 and has 5/8 confirmations. |
| aSCED CUDA replay | 146/146 audited on H200, matching 19,186,596 retained CPU shots. |
| Standalone BP on aSCED codes | 78/78 audited. Tuned binary BP beat regular BP at all 26 rates, and tuned Q-BP beat tuned binary BP at all 26. |
| PriorTilt paper reproduction | 39/39 XZ and 2/2 XYZ audited. All 41 paper ordinates fall inside their local pointwise intervals. |
| Regular and tuned BP on PriorTilt circuits | 28/28 audited. |
| Advanced decoder tuning | 10/11 audited. The last point is BB70 XZ tuned PriorTilt. |
| Native p-bit versus PriorTilt | 84/84 paired points audited. |
| Native seven-vote majority | 40/42 paired points stopped. Two BB144 XYZ arms are still sampling on the same X and Z workers. |

The MacKay, Yao BPGD, Roffe, and two LP1054 studies remain complete.

## GB126 K256 damping confirmation

The first five completed d = 0.2 points have lower block LER estimates
than d = 0.1, by 0.7% to 3.0%. The pointwise 95% intervals overlap at
all five rates. On the common retained prefixes, the tuned setting
changed 58 control failures to successes and introduced 17 failures.
Mean BP sweeps per shot decreased by 0.04% to 0.12%.

| Physical p | Control LER | Tuned LER | Failures avoided / added on matched shots |
| --- | ---: | ---: | ---: |
| 0.06 | 0.017394 | 0.017066 | 15 / 3 |
| 0.07 | 0.044823 | 0.044140 | 12 / 8 |
| 0.08 | 0.110497 | 0.107181 | 14 / 2 |
| 0.09 | 0.197433 | 0.196078 | 9 / 3 |
| 0.10 | 0.319744 | 0.313480 | 8 / 1 |

| Active GB126 arm | Physical p | Failures / shots |
| --- | ---: | ---: |
| Original K64 | 0.03 | 104 / 602,368 |
| Original K256 | 0.03 | 43 / 295,168 |
| Original K256 | 0.04 | 287 / 299,264 |
| Tuned K256 | 0.03 | 5 / 61,696 |
| Tuned K256 | 0.04 | 45 / 49,408 |
| Tuned K256 | 0.05 | 220 / 49,408 |

[All original aSCED rates](asced.csv) · [Damping confirmations](damping-confirmation.csv)

## CUDA aSCED replay

All retained GB46 and Toric128 shots had the same CPU and GPU outcome
category. GB126 had 31 outcome-category changes across 2.59 million
shots and a changed block LER at 11 of 29 points. Eleven shots failed
only on CPU, 16 only on GPU, and four failed in different categories.
The largest absolute point difference was 0.000982, on GB126 plain OBP4
at p = 0.08. The audit replays the same CPU shot prefixes.
[CUDA audit report](../../spikes/064-asced-cuda/README.md) · [Coverage totals](cuda-audit-coverage.json)

## PriorTilt and native p-bits

- **GB102 XZ tuned PriorTilt at p = 0.001 passed audit.** Its
  LER/cycle was 4.72e-7 versus 3.85e-7 for the original local decoder
  and 3.64e-7 in the paper. The local intervals overlap. Mean BP
  sweeps decreased from 9.47 to 6.94 per shot.
- **BB70 XZ tuned PriorTilt at p = 0.001** has 16 X errors in
  8,228,864 shots. Z stopped with 20 in 1,126,990.
  [Advanced receipts](advanced-tuning.csv)
- **BB144 XYZ native majority voting at p = 0.003.** The all-vote
  arm stopped at 1.78e-4 LER/cycle. On 20,736 shots per basis, the
  reference and valid-only arms both have zero X errors and three
  Z errors. Both arms are sampling. [Majority-vote points](native-majority.csv)

[Slurm snapshot](scheduler.psv)
