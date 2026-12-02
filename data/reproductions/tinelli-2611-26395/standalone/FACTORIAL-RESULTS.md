# aSCED path allocation results

The complete grid has 370 audited measurements, 1027 paired contrasts and 1,024 matched shots per circuit and rate. Every path can use 32 BP sweeps. The primary tables count both detector failures and wrong logical predictions as block failures.

## Matched comparisons at the high-rate anchors

Each table entry gives block failures out of 1,024. Every ensemble uses row weight four. The parenthesized labels give the affine depth and number of augmented graphs.

| Circuit and rate | Family | Single path | K 16 (2, 4) | K 16 (4, 1) | K 64 (2, 16) | K 64 (4, 4) | K 64 (6, 1) | K 256 (2, 64) | K 256 (4, 16) | K 256 (6, 4) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Surface d5 · 0.004 | BP | 97 | 44 | 32 | 6 | 11 | 15 | 5 | 8 | 6 |
| Surface d5 · 0.004 | OBP | 78 | 34 | 26 | 5 | 12 | 16 | 7 | 8 | 7 |
| Color d5 · 0.004 | BP | 136 | 102 | 95 | 31 | 42 | 62 | 15 | 18 | 24 |
| Color d5 · 0.004 | OBP | 133 | 89 | 92 | 22 | 40 | 59 | 12 | 11 | 25 |
| BB72 · 0.002 | BP | 69 | 41 | 31 | 2 | 9 | 15 | 0 | 1 | 2 |
| BB72 · 0.002 | OBP | 119 | 92 | 72 | 17 | 24 | 52 | 2 | 3 | 12 |

## Allocating the same paths to different numbers of graphs

These counts cover the six high-rate circuit and family pairs for each comparison. A positive difference in the paired table means the deeper affine arm had more block failures.

| Total paths | Comparison | More batches had fewer | Same count | Deeper batches had fewer |
|---:|---|---:|---:|---:|
| 16 | Δ 2 vs 4 | 1 | 0 | 5 |
| 64 | Δ 2 vs 4 | 6 | 0 | 0 |
| 64 | Δ 2 vs 6 | 6 | 0 | 0 |
| 256 | Δ 2 vs 4 | 5 | 0 | 1 |
| 256 | Δ 2 vs 6 | 5 | 1 | 0 |

92 of 370 rows observed at least ten wrong logical predictions. The full table gives separate counts for detector mismatch and logical error on every row. The downward triangles in the figures show pointwise 95% upper limits for zero observed block failures.

![Failure curves by circuit rate](factorial-curves.png)

![Comparison by path count at the three high-rate anchors](factorial-anchor-paths.png)

[Full outcome table](factorial-results.csv) · [Paired differences and work](factorial-pairs.csv) · [Audit receipt](factorial-final.json)
