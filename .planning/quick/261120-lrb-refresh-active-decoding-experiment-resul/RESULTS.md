# Experiment status, November 20 at 3:41 p.m. ET

Ten experiment tasks used 146 CPUs. Four were original aSCED points,
two were GB126 damping validation tasks, two were tuned PriorTilt
confirmations, and two were native majority-vote workers.

| Campaign | Status |
| --- | --- |
| aSCED sum-product damping | 21/21 screens and 7/9 held-out trials complete. GB46 and Toric128 selected the existing d = 0.1. GB126 is still validating. |
| aSCED paper campaign and tie controls | 174/178 complete. GB46 68/68, Toric128 69/70, GB126 37/40. |
| Standalone BP comparisons on aSCED codes | 78/78 audited. Tuned BP improves the block LER estimate over regular BP at 26/26 rates, and tuned Q-BP improves it over tuned BP at 26/26. |
| PriorTilt paper experiments | 39/39 XZ and 2/2 XYZ audited. All 41 published estimates fall within the corresponding local pointwise intervals. |
| Regular and tuned BP on PriorTilt circuits | 28/28 audited. |
| Advanced decoder tuning | 9/11 audited. BB70 and GB102 tuned PriorTilt are still sampling. |
| Native p-bit and PriorTilt comparison | 84/84 paired points audited. Collector 62173306 completed. |
| Native p-bit seven-vote majority | 39/42 paired points reached a stop. The remaining three arms share the two BB144 XYZ workers at p = 0.003. |

## aSCED damping selections

The held-out trial uses 16,384 matched shots per candidate. Sweeps
count all BP paths and are averaged per shot.

| Code | Physical p | Held-out failures by damping | Selection |
| --- | ---: | --- | --- |
| GB46 | 0.060 | 45 at d = 0.1, 48 at 0.35, 50 at 0.5 | d = 0.1 by LER |
| Toric128 | 0.075 | 99 at d = 0.1, 99 at 0.2, 102 at 0 | d = 0.1 by work, 2,238.49 vs. 2,329.73 mean sweeps |
| GB126 | 0.060 | On the matched 12,544-shot prefix, 232 at d = 0.1, 226 at 0.2, 227 at 0.35 | Pending the full validation cohort |

GB126's d = 0.2 challenger repaired seven control failures and added one
on the shared prefix. The original d = 0.1 trials serve as the confirmation
for GB46 and Toric128. Seventeen of those 18 rate points are complete
and one is still sampling. The eight GB126 rate tasks await selection.
[Damping trials](asced-damping-trials.csv) · [Confirmation status](asced-damping-confirmation.csv)

## Remaining aSCED reproduction samples

| Code | Paths | Physical p | Failures / shots |
| --- | ---: | ---: | ---: |
| Toric128 | 256 | 0.045 | 343 / 971,008 |
| GB126 | 64 | 0.030 | 66 / 393,472 |
| GB126 | 256 | 0.030 | 21 / 188,672 |
| GB126 | 256 | 0.040 | 171 / 188,672 |

The Toric128 K256 point at p = 0.03 reached one million shots with 29
failures. Its 95% upper endpoint is 4.16e-5, just below the released
estimate of 4.20e-5. [All aSCED rates](asced.csv)

## PriorTilt and p-bit follow-ups

- **Tuned Relay-BP-5 on BB144 XYZ at p = 0.003 passed audit.**
  With damping 0.35, LER/cycle was 7.36e-6 versus 1.17e-5 for the
  untuned run, a 37% lower estimate with overlapping pointwise intervals.
  Mean BP sweeps fell from 628.64 to 186.86 per shot, a 70% reduction
  averaging the X and Z means equally. [Advanced receipts](advanced-tuning.csv)
- **Tuned PriorTilt XZ at p = 0.001.** The BB70 X basis has 13 errors
  in 6,714,112 shots. The GB102 Z basis has 19 errors in 11,687,936
  shots. Each companion basis reached 20 errors.
- **The native p-bit comparison passed its complete audit.** The
  audit index binds 62,849 blocks to the freeze. Standalone native
  p-bits had higher LER than PriorTilt at all 14 shared circuit points.
  Each of the four hybrids had 13 higher estimates and one tie.
  In the 10-error BB144 XYZ comparison, PriorTilt measured 2.04e-5
  per cycle and standalone p-bits measured 4.19e-5. Their intervals
  overlap. [Final paired table](native-pbit-points.csv)
- **Native p-bit seven-vote majority.** Of 13 circuit points where all
  arms reached a stop, valid-only votes gave eight equal, one lower
  and four higher LER estimates relative to PriorTilt. All-vote LER
  was higher at all 13. [Paired status](native-majority-points.csv)

MacKay, Yao BPGD, Roffe, and both LP1054 studies remain complete.
[Slurm snapshot](scheduler.psv)
