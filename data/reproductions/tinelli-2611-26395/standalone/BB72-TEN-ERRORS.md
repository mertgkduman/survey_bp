# Tuned BB72 aSCED at the ten-logical-error target

The rates use the same tuned settings, affine bank and 32-sweep cap as the earlier width sweep. Each rate uses a common paired prefix across all eight widths. The event counts refer to representative multiple-fault draws. The rate estimates add the exact zero- and one-fault contribution.

| Noise | Representative draws | New draws | Logical errors at K = 1, 4, 8, 16, 32, 64, 128, 256 | Status |
|---:|---:|---:|---|---|
| 0.0003 | 8,994,837 | 8,962,069 | 445, 584, 381, 339, 124, 38, 14, 10 | audited |
| 0.0005 | 2,893,356 | 2,860,588 | 495, 447, 427, 401, 107, 32, 10, 10 | audited |
| 0.001 | 795,176 | 754,216 | 3950, 2702, 2394, 2206, 87, 31, 17, 10 | audited |
| 0.002 | 65,536 | 0 | 584, 464, 439, 372, 72, 36, 25, 15 | audited |

Pointwise bounds in the CSV combine separate confidence sequences for the original and fresh samples.

[Rates, bounds and counts](bb72-ten-errors.csv)

## Logical error probability

| Noise | Tuned BP (K = 1) | K = 4 | K = 8 | K = 16 | K = 32 | K = 64 | K = 128 | K = 256 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.0003 | 1.63e-05 | 2.14e-05 | 1.39e-05 | 1.24e-05 | 4.54e-06 | 1.39e-06 | 5.12e-07 | 3.66e-07 |
| 0.0005 | 9.99e-05 | 9.02e-05 | 8.61e-05 | 8.09e-05 | 2.16e-05 | 6.46e-06 | 2.02e-06 | 2.02e-06 |
| 0.001 | 0.00453 | 0.00311 | 0.00276 | 0.00254 | 9.88e-05 | 3.52e-05 | 1.93e-05 | 1.14e-05 |
| 0.002 | 0.00889 | 0.00706 | 0.00668 | 0.00566 | 0.00109 | 0.000547 | 0.00038 | 0.000228 |

[Repairs, new failures and paired difference bounds](bb72-ten-paired.csv)

![Logical and block errors by width](bb72-ten-errors.png)

[Replay protocol](BB72-TEN-ERRORS-PROTOCOL.md) · [Audit receipt](bb72-ten-receipt.json) · [Verified archive and checksums](bb72-ten-archive.json)
