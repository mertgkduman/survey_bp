# Tuned advanced BP confirmation

11/11 confirmation points audited.

The rows use unfiltered memory samples and the parent decoder budgets.

| Mode | Code | p | Method | Damping / scaling / offset | X errors / shots | Z errors / shots | LER/cycle [95%] |
|---|---|---:|---|---|---:|---:|---:|
| XZ | BB144 | 0.003 | priortilt | 0.25 / 1.0 / 0.0 | 20/52184 | 20/46587 | 6.7714e-05 [3.8391e-05, 0.00010607] |
| XZ | BB144 | 0.003 | relay | 0.15 / 0.9 / 0.5 | 20/25656 | 20/46587 | 0.00010074 [5.7117e-05, 0.00015779] |
| XZ | BB144 | 0.003 | beam | 0.35 / 0.9 / 0.0 | 20/21287 | 20/32552 | 0.0001295 [7.3424e-05, 0.00020283] |
| XZ | BB70 | 0.001 | priortilt | 0.35 / 1.0 / 0.5 | 20/11700363 | 20/1126990 | 2.1617e-06 [1.2255e-06, 3.3866e-06] |
| XZ | BB70 | 0.001 | relay | 0.35 / 1.0 / 0.0 | 20/3948307 | 20/1825891 | 1.7799e-06 [1.009e-06, 2.7884e-06] |
| XZ | BB70 | 0.001 | beam | 0.7 / 0.75 / 0.0 | 20/2036430 | 20/1516197 | 2.5569e-06 [1.4495e-06, 4.0057e-06] |
| XZ | GB102 | 0.001 | priortilt | 0.15 / 0.9 / 0.5 | 20/7677701 | 20/12198238 | 4.7161e-07 [2.6737e-07, 7.3884e-07] |
| XZ | GB102 | 0.001 | relay | 0.1 / 0.9 / 0.0 | 20/6417330 | 20/9793560 | 5.7319e-07 [3.2495e-07, 8.9797e-07] |
| XZ | GB102 | 0.001 | beam | 0.35 / 1.0 / 0.0 | 20/2441992 | 20/1147872 | 2.846e-06 [1.6134e-06, 4.4585e-06] |
| XYZ | BB144 | 0.003 | priortilt | 0.5 / 0.9 / 0.0 | 20/39859 | 20/43741 | 7.9917e-05 [4.531e-05, 0.00012518] |
| XYZ | BB144 | 0.003 | relay5 | 0.35 / 1.0 / 0.0 | 20/508417 | 20/408414 | 7.359e-06 [4.1719e-06, 1.1529e-05] |

The [CSV](comparison.csv) includes per-basis mean sweeps, directed edge updates and decoder time.
