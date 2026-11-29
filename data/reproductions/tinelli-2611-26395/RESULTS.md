# Non-binary DEM reproduction results

## The independent producer matches the authors' model

All 14 source circuit/rate inputs matched the author export's ordered
groups and bases. The largest difference in any state probability
was $1.56\times10^{-15}$. The reference also matched the installed
Stim binary image at the released input rate.

At $p=0.001$, construction medians use 31 warm in-process repeats
on one pinned Xeon Gold 6252 logical CPU. They exclude parsing
and JSON serialization. The independent producer is the canonical
execution path for these circuits.

| Circuit | Our construction | Author construction | Speedup | Binary to mixed edges |
| --- | ---: | ---: | ---: | ---: |
| Surface d5 | 2.57 ms | 21.00 ms | 8.18× | 5,004 → 1,156 |
| Color d5 | 3.31 ms | 23.77 ms | 7.18× | 8,617 → 1,908 |
| BB72 | 25.84 ms | 340.09 ms | 13.16× | 91,116 → 17,352 |

Full CLI speedups were 2.79×, 2.75× and 7.51× in that order. The
author JSON includes binary-part provenance. The two timing scopes
are recorded separately. [Producer timings](producer.csv) ·
[Repeated measurements](producer-samples.json) ·
[Full-grid object checks](qualification-grid.json)

## Matched decoding at p = 0.001

Each row uses 256 identical fresh Stim shots on one pinned Xeon Gold
6252 logical CPU. The table reports warm per-shot time in milliseconds.
The audit regenerated the samples and rescored all retained candidates
against their original detector and observable maps.

| Circuit | BP failures, binary / mixed | BP time, binary / mixed | BP+OSD failures, binary / mixed | BP+OSD time, binary / mixed | BP+OSD speedup |
| --- | ---: | ---: | ---: | ---: | ---: |
| Surface d5 | 13 / 2 | 5.19 / 0.863 | 0 / 0 | 5.47 / 0.902 | 6.07× |
| Color d5 | 39 / 18 | 9.45 / 2.45 | 1 / 0 | 10.08 / 2.62 | 3.84× |
| BB72 | 74 / 19 | 231.86 / 35.32 | 1 / 0 | 275.08 / 40.40 | 6.81× |

The complete [timing table](isolated-latency.csv) separates CPU mean
time, mean BP time per iteration, aggregate sweep and message counts,
OSD work, and total BP and OSD times. The paper reports BP+OSD CPU
speedups of 2.8–4.2× on the surface/color circuits and 7.5–9.4× on BB72
on its AMD EPYC system. The local measurements recover the speed
advantage at this rate with implementation-specific magnitudes.
[Paper, Section V](https://arxiv.org/html/2611.26395v1#S5)

## Figure 3 grid

The pilot ran all 14 rates and four arms on 3,584 independent draws.
Mixed DEM BP reduced failures at every rate. All 54 plotted paper
ordinates fell in the corresponding pointwise pilot intervals. Nineteen
of the 28 OSD rows had zero failures. At 256 draws, their confidence
sequence upper bound is about 0.0245, so the pilot has little resolving
power for the smallest published OSD probabilities.

- [Audited full-grid pilot](pilot-audited.csv)
- [Pilot overlay](figure-3-pilot.png)

## Completed production grid

Slurm array 62738614 and collector 62738615 completed successfully.
The audit regenerated 917,504 paired Stim shots across all 14 rates
and rescored the stored candidates against the detector and observable
maps. It found 56 complete rows and 65,536 shots per circuit/rate.

Mixed DEM plain BP reduced logical block failures at every rate.
Across the four BB72 rates, the failure count decreased by
3.38–6.52×. At $p=0.002$, binary BP+OSD had 1,145 failures and
mixed BP+OSD had 101, a reduction of 11.34×. The paper's two rates at
that point give an 11.26× reduction. The two lowest BB72 rates each
had zero mixed BP+OSD failures. At $p=0.0003$, both arms had zero.

Surface BP+OSD failure counts were close. On color d5, mixed BP+OSD
had more failures at four of five rates. At $p=0.001$ and $0.002$,
the binary/mixed counts were 90/113 and 369/415. The corresponding
binary-only and mixed-only counts were 47/70 and 207/253. The three highest
mixed color BP+OSD points exceeded the paper's point estimates
and their local intervals exclude those point estimates.

The local pointwise 95% confidence sequences cover 46 of 54 published
point estimates. All 54 local intervals overlap the corresponding
published pointwise intervals. That overlap leaves room for
implementation differences and for small effects that the sample
cannot resolve.

CPU BP+OSD mean latency speedups across the production rates were
2.78–3.48× for surface, 2.58–3.97× for color, and 5.83–7.51× for BB72.
Each ratio compares the paired binary and mixed arms in the same
Slurm tasks. The isolated measurements above are the reference
for absolute latency on one CPU.

[Figure 3 production overlay](figure-3-grid-v1.png) ·
[Audited LER, timings and work](grid-v1-audited.csv) ·
[Paired OSD outcomes](grid-v1-paired-osd.csv) ·
[Paper, Section V](https://arxiv.org/html/2611.26395v1#S5)

## Fresh confirmation

The fixed confirmation grid contains 13,500,416 fresh paired shots at
12 rates, with a different seed from the production run. It allocates
6,291,456 shots to BB72 at $p=0.0003$, 2,097,152 to BB72 at $p=0.0005$,
and more shots to the small or inconsistent surface and color OSD
effects. At the lowest BB72 point, the published mixed BP+OSD LER
implies about 3.2 expected failures at this cap. A zero count or a
few events will leave substantial uncertainty at that point.

The collector requires every planned lane and shot block, replays the
stimulus and original-problem outcomes, and reports whether only the
binary arm, only the mixed arm, or both failed each shot. The prior
and confirmation grids retain separate seed and timing identities.
[Fixed budgets](confirmation-plan.csv) · [Slurm jobs](confirmation-jobs.tsv)

## Baseline discrepancy checks

An interim audit independently replayed 3,014,656 fresh paired shots at
five color and three surface rates. At color p = 0.002 and 0.004,
mixed BP+OSD had 198 and 202 more failures. The subsets where both BP
decoders invoked OSD accounted for 281 and 275 excess failures.
The mixed decoder's more frequent convergence offset part of this gap.

The equation oracle reproduced BP convergence, hard decisions, and the
final correction on all 64 traced disagreements. The pinned LDPC
reference and our OSD produced the same 125 ordered candidate lists
when applied to the same posterior. Independently computed costs
verified the winners.

The projected binary correction was absent from the mixed OSD list
in 63 of 64 examined jointly unconverged shots where the mixed decoder
failed and the binary decoder succeeded. In 55 cases the missing
correction had a lower mixed-model joint prior cost. This identifies
a list-coverage limitation among the traced failures. The authors'
public exporter does not include the implementation used to generate
Figure 3, so the difference from the paper remains open.

The completed confirmation audit feeds source assessment job 62796817.
BP tuning follows the baseline reproduction, with mixed-DEM aSCED
after the tuned BP comparison. [Diagnostic data and code](baseline-checks/README.md)

The completed schedule check uses the same shots and fault models.
Stable log-domain parity arithmetic preserved all BP+OSD logical
failure outcomes. Taking the mixed posterior one check update earlier
reduced the color failures from 1,628 to 959 out of 262,144 at p = 0.002
and from 3,323 to 2,528 out of 131,072 at p = 0.004. Binary BP+OSD had
1,430 and 3,121 failures on those samples. The earlier mixed posterior
restores the direction of the advantage in the paper at these two rates.
The full-grid replay keeps both interpretations and their recorded
denominators. [Color sensitivity](baseline-checks/color-sensitivity.csv) ·
[Full-grid replay jobs](baseline-checks/posterior-order/jobs.tsv)

## Final source assessment

All 228 workers and both posterior replays completed. The independent
confirmation audited 13,500,416 paired shots. Original mixed plain BP
reduced failures at all 14 rates. Earlier-posterior mixed BP+OSD reduced
failures at all 13 published rates.
The original posterior intervals overlap 51 of 54 published intervals.
The consistently earlier posterior overlaps 52 of 54. Surface binary BP
and earlier-posterior mixed BB72 BP+OSD at p = 0.002 remain discrepant.
BP tuning and aSCED follow as controlled adaptations on the same inputs.

[Confirmation audit](baseline-checks/final/confirmation-audited.csv) ·
[Pointwise source assessment](baseline-checks/final/source-point-assessment.csv) ·
[Posterior timing comparison](baseline-checks/final/order-assessment.csv) ·
[Tuned BP and aSCED study](followup/README.md)
