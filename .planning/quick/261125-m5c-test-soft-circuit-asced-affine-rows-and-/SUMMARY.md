---
status: complete
---

# Soft circuit aSCED with single assignments

Implemented all-zero and auxiliary-driven fixing on the original binary Stim DEMs using canonical masked min-sum. The screen tested 45 recipes and four inference rules. Every emitted correction and affine lineage was scored on the held-out input and original maps. Eighteen related regressions passed.

Four all-zero groups gave about a fourfold time saving on BP40 stalls compared with four exhaustive groups. Widening the all-zero bank to sixteen groups came within 6% of the exhaustive time on fresh shots, with three versus two errors on BB144 and one versus zero on BB70. The run preserved both the original bank prefix and the frozen per-shot outputs.

[Methods and audited comparison](../../../data/reproductions/circuit-asced/SOFT-ASCED.md)
