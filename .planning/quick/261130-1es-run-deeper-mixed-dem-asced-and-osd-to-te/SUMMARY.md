---
status: in-progress
---

# Deep aSCED and OSD comparison

The runner uses the frozen settings from Phase 13.4 and the same 14
circuit and noise-rate pairs on a new paired Stim stream. The aggregate
ceiling is 400 sweeps per route. Each point stops when all eight arms
reach ten wrong logical observations. The separate convergence counters
do not determine the stopping point.

The pilot covered all three circuit families. The out-of-order block
fixture verified the exact stopping prefix. The mixed-model regression
suite passed five tests. A shared-filesystem read error affected some
workers. The recovery job retries transient stale handles and keeps
the original sealed blocks and sample stream.

Production jobs 62983519 and 62987055 feed audit 62988914 and report
62988915. The live production root is
`/work/mg551/nbdem-deep-261130`. Completed points were audited
independently while the lowest rates continue sampling.

[Protocol and output locations](../../../data/reproductions/tinelli-2611-26395/followup/DEEP-400.md)
