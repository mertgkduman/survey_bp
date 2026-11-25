---
status: complete
---

# Matched circuit decoder timings

Timed the final first-wave and recovery binary circuit aSCED settings against PriorTilt, Relay-BP, and Beam Search on the same detector samples. Each method ran three warm calls per cohort. The audit independently scored original-DEM candidates, recomputed work and logical counts, and confirmed all 80 timing rows.

On the 256-shot unfiltered H200 batches, recovery took 15.60–15.65× as long as first aSCED at BB144 and 5.36–5.65× at BB70. Each reference was faster than either aSCED arm in every timing cohort. The shorter BB144 CPU replays retained the same shot prefixes across arms and backends. All 2,920 common decoder–shot pairs returned identical candidates and committed work.

[Methods and results](RESULTS.md) · [Audited timings](runtime.csv)
