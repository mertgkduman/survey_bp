---
status: complete
---

# Runtime-matched soft aSCED over the paper grid

Canonical BP4 now compacts the active graph when a virtual bit is fixed. It preserves surviving messages and uses storage proportional to the graph size. A replay matched 378 arrays from the previous implementation across 432 adaptive decodes. The exhaustive reference also matched the retained paper reproducer on selected shots for all three code families.

The code-capacity study evaluated 28 rates for GB46, Toric128 and GB126 on 57,344 fresh physical error samples. It overlays Δ=2 and Δ=4 soft aSCED with all 23 published series in Figures 2–5. The same-core timing calibration selected each graph count on a separate sample. In the holdout, 47 of 56 comparisons were within 10% of the reference runtime. Widening the soft graph bank reduced the observed failure count in 38 configurations relative to equal graph counts.

Every terminal shot ledger was checked against regenerated samples and original check and logical matrices. Two timed-out GB126 shards were replaced by identical-seed replays. Both final plots were inspected. The 233 quaternary and campaign tests passed across the initial run and two fixture-backed reruns after restoring the pinned external source files.

[Definition, figures, and audited tables](../../../data/reproductions/wursthorn-2605-06547/SOFT-ASCED.md)
