---
status: complete
---

# Soft virtual affine syndromes at code capacity

Canonical BP4 now infers initially unbiased auxiliary bits and freezes them by exact substitution. The controller preserves surviving messages when a bit is removed. The study tuned 12 fixing schedules on separate samples, tested hard-zero and staged-zero controls, and qualified the paired enumerated reference. The first and wider fixed holdouts each used 4,096 shots per case.

The best schedules started fixing after one or two sweeps. On overcomplete GB46, the wider soft ensemble had 22 errors versus 24 for enumeration at Δ=2 and 24 versus 25 at Δ=4, with zero Type I failures in both soft arms. These arms were 6.26× and 4.62× faster on warm CPU decoding. The original Δ=4 graph had 1,389 failures with all-zero affine targets, compared with 64 using inferred bits on the same shots.

All Slurm workers and collectors completed. Twenty-five targeted regressions passed. The reference matched 512 released-graph path outcomes and candidate selections. The result is scoped to these code-capacity points.

[Methods and audited results](../../../data/reproductions/wursthorn-2605-06547/VIRTUAL-BITS.md)
