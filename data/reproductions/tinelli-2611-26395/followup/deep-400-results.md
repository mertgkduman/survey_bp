# Mixed DEM BP and aSCED at 400 aggregate sweeps

The final common denominator ends at the first shot on which all eight arms have at least ten wrong logical observations.
A logical error counts whenever the emitted observation is wrong. Detector nonconvergence and its overlap with logical errors are recorded separately.
With OSD, the original detector model receives one OSD-CS7 call when the decoder has no admissible path.

## Without OSD

Each decoder cell gives logical errors / detector nonconvergence / mean CPU milliseconds per shot.

| Circuit | p | Paired shots | Status | Untuned BP | Tuned BP | aSCED 2×200 | aSCED 4×100 |
|---|---:|---:|---|---:|---:|---:|---:|
| bb72 | 0.0003 | 35,185,806 | complete | 50,103 / 201,928 / 12.319 | 347 / 27,638 / 2.948 | 218 / 43,785 / 238.771 | 216 / 39,679 / 356.805 |
| bb72 | 0.0005 | 5,378,274 | complete | 21,114 / 61,938 / 20.981 | 332 / 11,599 / 4.721 | 272 / 40,059 / 284.232 | 236 / 38,692 / 428.170 |
| bb72 | 0.001 | 223,875 | complete | 4,283 / 10,399 / 54.856 | 27 / 1,108 / 16.502 | 1,773 / 4,698 / 301.767 | 1,762 / 4,577 / 535.384 |
| bb72 | 0.002 | 22,206 | complete | 1,473 / 3,411 / 133.538 | 24 / 572 / 38.684 | 612 / 1,287 / 299.469 | 492 / 1,213 / 533.416 |
| color | 0.00025 | 147,446 | complete | 1,594 / 2,135 / 1.473 | 32 / 87 / 0.104 | 24 / 45 / 3.488 | 16 / 33 / 5.479 |
| color | 0.0005 | 112,539 | complete | 2,699 / 3,600 / 3.172 | 107 / 299 / 0.426 | 87 / 220 / 13.469 | 80 / 192 / 15.381 |
| color | 0.001 | 11,050 | complete | 575 / 814 / 6.741 | 26 / 77 / 0.604 | 19 / 51 / 14.474 | 19 / 41 / 16.824 |
| color | 0.002 | 1,967 | complete | 201 / 324 / 14.553 | 40 / 68 / 2.542 | 29 / 54 / 20.162 | 28 / 43 / 26.907 |
| color | 0.004 | 388 | complete | 75 / 143 / 32.590 | 23 / 48 / 8.362 | 26 / 44 / 26.056 | 22 / 36 / 35.834 |
| surface | 0.00025 | 2,735,480 | complete | 218 / 6,311 / 0.254 | 185 / 1,005 / 0.079 | 125 / 587 / 6.630 | 116 / 461 / 6.986 |
| surface | 0.0005 | 629,240 | complete | 272 / 3,511 / 0.507 | 193 / 811 / 0.157 | 141 / 568 / 12.067 | 125 / 442 / 13.264 |
| surface | 0.001 | 80,001 | complete | 130 / 1,064 / 1.098 | 93 / 351 / 0.349 | 84 / 233 / 18.710 | 74 / 169 / 22.019 |
| surface | 0.002 | 13,726 | complete | 90 / 572 / 3.008 | 84 / 292 / 1.165 | 63 / 183 / 24.504 | 58 / 138 / 29.429 |
| surface | 0.004 | 1,393 | complete | 47 / 203 / 9.373 | 37 / 108 / 4.020 | 27 / 71 / 28.261 | 22 / 46 / 36.207 |

## With OSD-CS7

Each decoder cell gives logical errors / detector nonconvergence / mean CPU milliseconds per shot.

| Circuit | p | Paired shots | Status | Untuned BP | Tuned BP | aSCED 2×200 | aSCED 4×100 |
|---|---:|---:|---|---:|---:|---:|---:|
| bb72 | 0.0003 | 35,185,806 | complete | 15 / 0 / 12.634 | 10 / 0 / 2.990 | 23 / 0 / 238.838 | 25 / 0 / 356.866 |
| bb72 | 0.0005 | 5,378,274 | complete | 10 / 0 / 21.585 | 10 / 0 / 4.832 | 15 / 0 / 284.616 | 15 / 0 / 428.539 |
| bb72 | 0.001 | 223,875 | complete | 12 / 0 / 57.371 | 10 / 0 / 16.768 | 13 / 0 / 302.903 | 15 / 0 / 536.492 |
| bb72 | 0.002 | 22,206 | complete | 23 / 0 / 141.492 | 10 / 0 / 40.021 | 18 / 0 / 302.433 | 15 / 0 / 536.215 |
| color | 0.00025 | 147,446 | complete | 11 / 0 / 1.503 | 10 / 0 / 0.105 | 10 / 0 / 3.489 | 11 / 0 / 5.479 |
| color | 0.0005 | 112,539 | complete | 33 / 0 / 3.238 | 10 / 0 / 0.431 | 20 / 0 / 13.473 | 22 / 0 / 15.385 |
| color | 0.001 | 11,050 | complete | 19 / 0 / 6.887 | 10 / 0 / 0.618 | 10 / 0 / 14.483 | 10 / 0 / 16.832 |
| color | 0.002 | 1,967 | complete | 11 / 0 / 14.892 | 10 / 0 / 2.613 | 11 / 0 / 20.220 | 10 / 0 / 26.953 |
| color | 0.004 | 388 | complete | 16 / 0 / 33.353 | 10 / 0 / 8.615 | 13 / 0 / 26.293 | 13 / 0 / 36.031 |
| surface | 0.00025 | 2,735,480 | complete | 10 / 0 / 0.258 | 10 / 0 / 0.080 | 15 / 0 / 6.631 | 20 / 0 / 6.986 |
| surface | 0.0005 | 629,240 | complete | 10 / 0 / 0.517 | 12 / 0 / 0.159 | 14 / 0 / 12.069 | 30 / 0 / 13.265 |
| surface | 0.001 | 80,001 | complete | 10 / 0 / 1.121 | 10 / 0 / 0.357 | 21 / 0 / 18.715 | 27 / 0 / 22.023 |
| surface | 0.002 | 13,726 | complete | 11 / 0 / 3.075 | 10 / 0 / 1.198 | 17 / 0 / 24.526 | 16 / 0 / 29.446 |
| surface | 0.004 | 1,393 | complete | 10 / 0 / 9.611 | 15 / 0 / 4.149 | 10 / 0 / 28.348 | 13 / 0 / 36.265 |

The companion CSV includes rates, confidence sequences, directed updates, per-iteration BP duration, OSD candidate counts, and component and total CPU duration.
BP timing includes any terminal posterior extraction for the paired OSD route.

[Machine-readable audit](deep-400-final.csv)
