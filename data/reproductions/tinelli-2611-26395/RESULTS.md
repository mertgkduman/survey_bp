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

The larger campaign is array `62738614` with collector `62738615`.
It specifies 65,536 shots per rate across four independent shards.
The low-rate OSD points can still be count-limited at that cap.
The run directory contains the immutable driver, inputs, configuration,
Slurm receipts and sealed evidence.

- [Audited full-grid pilot](pilot-audited.csv)
- [Pilot overlay](figure-3-pilot.png)
- [Production run directory](/work/mg551/nbdem-reproduction-261126/campaign-v1)
