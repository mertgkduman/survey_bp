# Plain, tuned and published aSCED study results

Snapshot from November 20 at 4:15 p.m. ET. The paper reproduction has
175/178 terminal points, including the hard-decision diagnostics. The
standalone BP comparison has 78/78 audited points. The three ensemble
damping selections are verified against their held-out shot ledgers.

## Block LER at matched physical error rates

Each paper cell contains the corresponding digitized curve ordinate.
The standalone binary and tuned methods are local comparisons on the
original stabilizer graphs. Plain BP4 is the original-graph quaternary
reference. Plain OBP4 uses overcomplete checks. K is the ensemble size.

| Method | GB46 local / paper at 0.06 | Toric128 local / paper at 0.075 | GB126 local / paper at 0.06 |
| --- | ---: | ---: | ---: |
| Regular binary BP | 0.23529 / — | 0.72202 / — | 0.36232 / — |
| Tuned binary BP | 0.20284 / — | 0.62112 / — | 0.22936 / — |
| Tuned joint Q-BP | 0.10291 / — | 0.13382 / — | 0.07306 / — |
| Plain BP4 | 0.11474 / 0.23109 | 0.23881 / 0.33052 | — |
| Plain OBP4 | 0.007887 / 0.010042 | 0.051962 / 0.049494 | 0.046441 / 0.078138 |
| BP4-aSCED K4, Δ2 | 0.10058 / 0.10565 | — | — |
| BP4-aSCED K16, Δ4 | 0.08200 / 0.08559 | — | — |
| BP4-aSCED K16, Δ2 | 0.06234 / 0.07053 | — | — |
| OBP4-aSCED K16, Δ4 | 0.007168 / 0.006561 | — | — |
| OBP4-aSCED K16, Δ2 | 0.003790 / 0.004368 | 0.015288 / — | 0.028401 / 0.028649 |
| OBP4-aSCED K64 | 0.003434 / 0.003519 | 0.009050 / 0.010074 | 0.022787 / 0.020680 |
| OBP4-aSCED K256 | — | 0.006919 / 0.007907 | 0.017394 / 0.016609 |
| MWPM | — | 0.039101 / 0.035047 | — |
| Correlated MWPM | — | 0.014098 / 0.014610 | — |
| BP+OSD-CS10 | — | — | 0.159681 / 0.159231 |

The Fig. 2 plain BP4 trace numerically matches the released Toric128
numbers at all five plotted vertices. The authors' released GB46 BP4
value at the anchor is 0.12782. Fig. 4 gives Type I failure fractions for
Toric128 K16. That curve's released LER at the anchor is 0.01646.
[Paper Figs. 2–5](https://arxiv.org/pdf/2605.06547v2) ·
[Reproduction notes](../../../data/reproductions/wursthorn-2605-06547/README.md)

## Results across the full rate grid

Tuned binary BP has lower LER and fewer mean directed edge updates than
regular binary BP at all 26 rates. The local 95% intervals are disjoint
at 18 rates. Tuned Q-BP has lower LER than tuned binary BP at all 26
rates, with disjoint local intervals at all 26 and fewer mean edge updates
at 21. All six standalone tuning selections use min-sum with damping
0.5. GB46 tuned binary BP uses offset 0.2 and GB46 tuned Q-BP uses
scale 0.8. Other tuned scales and offsets are 1 and 0.

| Code | Median tuned binary BP LER / regular BP LER | Median tuned Q-BP LER / tuned binary BP LER | Median largest ensemble LER / tuned Q-BP LER | Median largest ensemble BP edge updates / tuned Q-BP |
| --- | ---: | ---: | ---: | ---: |
| GB46 | 0.867 | 0.524 | 0.039 across 8 rates | 1,972× |
| Toric128 | 0.890 | 0.271 | 0.074 across 10 rates | 955× |
| GB126 | 0.722 | 0.343 | 0.386 across 6 rates | 1,051× |

Tuned Q-BP beats local plain BP4 at 7/8 GB46 and 10/10 Toric128 rates.
Local plain OBP4 beats tuned Q-BP at all 26 rates, with more BP edge
updates at every GB46 and Toric128 rate and at two GB126 rates. Tuned
Q-BP beats both local and published BP+OSD-CS10 estimates at all eight
GB126 rates. Its median LER is 0.476 times the local BP+OSD-CS10 LER.
Directed edge updates count BP work. Matching and OSD have separate work.

For Fig. 2, the three ordinary BP4-aSCED curves contain 15/24 digitized
ordinates within local 95% intervals. The three overcomplete ensembles
contain 14/24, including 6/8 for K64. For Fig. 3, these counts are
3/10 for plain BP4, 7/10 for plain OBP4, 7/10 for K64, 5/10 for K256,
7/10 for MWPM and 9/10 for correlated MWPM. K256 beats both matching
alternatives at all ten rates. At the Fig. 4 anchor, Type I fractions
among failures are 79.5%, 16%, 1.75%, and 0.25% for plain OBP4 and
K16, K64 and K256 respectively. For Fig. 5, the pointwise agreement
counts are 0/8 for plain OBP4, 6/8 for K16, 7/7 for K64, 5/6 for
K256 and 8/8 for BP+OSD-CS10. Each GB126 ensemble beats local
BP+OSD-CS10 at every completed shared rate. GB126 K64 and K256
are still sampling at three points across the two curves.

## Sum-product tuning inside the ensemble

| Code | Held-out failures on 16,384 matched shots | Selected damping and mean BP sweeps per shot |
| --- | --- | --- |
| GB46 K64 | 45 at 0.1, 48 at 0.35, 50 at 0.5 | 0.1, 531.79 sweeps |
| Toric128 K256 | 99 at 0.1 and 0.2, 102 at 0 | 0.1, 2,238.49 sweeps versus 2,329.73 at 0.2 |
| GB126 K256 | 280 at 0.2 and 0.35, 287 at 0.1 | 0.2, 39,092.61 sweeps versus 39,098.62 at 0.35 |

The GB126 selection avoided nine control failures and added two on the
held-out cohort. The selected GB46 and Toric128 coefficients match their
controls, so their 18 rate points reuse the original results. GB126 has
eight independent confirmation jobs running. The table above reports
the original GB126 LER and uses the held-out results to document selection.

The rate-level exports contain the independent work and statistical
receipts. [All matched rates](same-rate-comparison.csv) ·
[Paper and released data with local intervals](paper-comparison.csv) ·
[Agreement by curve](agreement-by-curve.csv) ·
[Standalone cases and settings](standalone-bp.csv) ·
[Damping held-out trials](damping-heldout.csv) ·
[Damping confirmation status](damping-confirmation.csv)
