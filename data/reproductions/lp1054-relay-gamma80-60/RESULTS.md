# LP1054 uniform80/disordered60 gamma tuning

12/12 background/rate workers fully audited; 50 distinct fresh policies.

User-confirmed one80-sweep uniform-memory leg plus one60-sweep disordered-memory leg,140 maximum per CSS component. Code-capacity adaptation of Relay Eq4, not circuit-paper reproduction. Both logical components count. Numerical backgrounds are fixed source NMS or parent training-only selected BP settings; no parent fresh outcome enters selection. Independent noise/memory streams and four disjoint stage seeds. All selected and ablation confirmations remain separate. This140 budget differs from prior32/128 studies. New latency excludes provenance hashing and is not directly comparable to older instrumented timings.

The first leg uses one scalar gamma for all variables, with80 sweeps maximum. If needed, one further60-sweep leg uses a quenched independent gamma per variable. Each leg stops at syndrome convergence; S=1. Gamma changes the prior-memory equation, not the separately fixed V2C damping coefficient. Zero-width intervals are exact fixed-gamma ablations.

Fresh roles: selected full gamma, first phase only, disordered phase only, zero-memory80/60 reset and continuous BP140. Roles sharing the same exact policy reuse one cohort; no duplicate shot counts. Tuning uses three separate training stages; none is pooled into fresh confirmation. Work includes both components and every attempted segment. New latency excludes external hashes and cannot be directly ranked against old provenance-instrumented times.

| Background | p | Roles | gamma0 | Gamma interval | Block LER | 95% CI | Shots | Mean sweeps | Mean edges | Mean µs |
| --- | ---: | --- | ---: | --- | ---: | --- | ---: | ---: | ---: | ---: |
| prior_tuned_numerics | 0.02 | continuous_bp140 | None | continuous BP | 1.27105e-05 | [7.76392e-06,1.88565e-05] | 1573503 | 4.127 | 30701.9 | 246.95 |
| prior_tuned_numerics | 0.02 | gamma_selected,disordered_phase_only | 0.0 | [0.375,0.5] | 1.35983e-05 | [8.30619e-06,2.01735e-05] | 1470777 | 4.127 | 30702.9 | 342.01 |
| prior_tuned_numerics | 0.02 | uniform_phase_only,reset_zero_gamma | 0.0 | [0.0,0.0] | 1.35983e-05 | [8.30619e-06,2.01735e-05] | 1470777 | 4.127 | 30702.9 | 346.50 |
| source_numerics | 0.02 | continuous_bp140 | None | continuous BP | 7.27566e-05 | [4.44422e-05,0.000107936] | 274889 | 4.276 | 31814.2 | 250.68 |
| source_numerics | 0.02 | disordered_phase_only | 0.0 | [-0.125,0.125] | 8.87457e-05 | [5.4209e-05,0.000131656] | 225363 | 4.276 | 31812.0 | 336.85 |
| source_numerics | 0.02 | gamma_selected | 0.4375 | [-0.125,0.125] | 2.62017e-05 | [1.60048e-05,3.88711e-05] | 763309 | 4.163 | 30971.7 | 331.16 |
| source_numerics | 0.02 | reset_zero_gamma | 0.0 | [0.0,0.0] | 0.000252089 | [0.000153989,0.000373965] | 79337 | 4.287 | 31893.3 | 335.63 |
| source_numerics | 0.02 | uniform_phase_only | 0.4375 | [0.0,0.0] | 1.83365e-05 | [1.12005e-05,2.72029e-05] | 1090720 | 4.162 | 30965.6 | 330.31 |
| prior_tuned_numerics | 0.04 | continuous_bp140 | None | continuous BP | 0.000653637 | [0.000399303,0.000969562] | 30598 | 7.053 | 52474.2 | 385.48 |
| prior_tuned_numerics | 0.04 | gamma_selected,disordered_phase_only | 0.0 | [-0.5,0.125] | 0.000572377 | [0.000349657,0.00084904] | 34942 | 7.061 | 52531.0 | 508.67 |
| prior_tuned_numerics | 0.04 | uniform_phase_only,reset_zero_gamma | 0.0 | [0.0,0.0] | 0.000655244 | [0.000400284,0.000971944] | 30523 | 7.049 | 52446.1 | 509.65 |
| source_numerics | 0.04 | continuous_bp140 | None | continuous BP | 0.00209798 | [0.00128195,0.00311102] | 9533 | 8.691 | 64663.1 | 443.08 |
| source_numerics | 0.04 | disordered_phase_only | 0.0 | [-0.125,0.125] | 0.00200763 | [0.00122673,0.00297711] | 9962 | 8.724 | 64909.9 | 580.72 |
| source_numerics | 0.04 | gamma_selected | 0.125 | [-0.125,0.125] | 0.00101399 | [0.00061948,0.00150397] | 19724 | 7.531 | 56033.5 | 512.32 |
| source_numerics | 0.04 | reset_zero_gamma | 0.0 | [0.0,0.0] | 0.00328677 | [0.00200877,0.00487259] | 6085 | 8.689 | 64649.1 | 574.37 |
| source_numerics | 0.04 | uniform_phase_only | 0.125 | [0.0,0.0] | 0.000837837 | [0.000511845,0.00124274] | 23871 | 7.529 | 56013.3 | 511.95 |
| prior_tuned_numerics | 0.06 | continuous_bp140 | None | continuous BP | 0.0192123 | [0.0117739,0.0283832] | 1041 | 14.748 | 109727.5 | 650.90 |
| prior_tuned_numerics | 0.06 | gamma_selected,disordered_phase_only | 0.0 | [-0.375,0.5] | 0.0178412 | [0.0109311,0.0263655] | 1121 | 14.724 | 109549.2 | 762.45 |
| prior_tuned_numerics | 0.06 | uniform_phase_only,reset_zero_gamma | 0.0 | [0.0,0.0] | 0.0192123 | [0.0117739,0.0283832] | 1041 | 14.748 | 109727.5 | 781.76 |
| source_numerics | 0.06 | continuous_bp140 | None | continuous BP | 0.0430108 | [0.0264669,0.063209] | 465 | 21.123 | 157152.0 | 1112.44 |
| source_numerics | 0.06 | gamma_selected,disordered_phase_only | 0.0 | [0.0,0.375] | 0.0252207 | [0.015472,0.0372105] | 793 | 20.096 | 149513.0 | 1283.54 |
| source_numerics | 0.06 | uniform_phase_only,reset_zero_gamma | 0.0 | [0.0,0.0] | 0.0430108 | [0.0264669,0.063209] | 465 | 21.123 | 157152.0 | 1337.17 |
| prior_tuned_numerics | 0.08 | continuous_bp140 | None | continuous BP | 0.113636 | [0.0708102,0.164348] | 176 | 42.693 | 317637.3 | 2308.16 |
| prior_tuned_numerics | 0.08 | disordered_phase_only | 0.0 | [-0.125,0.125] | 0.108696 | [0.0676708,0.157382] | 184 | 42.870 | 318949.6 | 2855.68 |
| prior_tuned_numerics | 0.08 | gamma_selected | 0.0625 | [-0.125,0.125] | 0.121951 | [0.0761066,0.176034] | 164 | 47.957 | 356802.4 | 3204.18 |
| prior_tuned_numerics | 0.08 | reset_zero_gamma | 0.0 | [0.0,0.0] | 0.113636 | [0.0708102,0.164348] | 176 | 42.693 | 317637.3 | 2808.47 |
| prior_tuned_numerics | 0.08 | uniform_phase_only | 0.0625 | [0.0,0.0] | 0.097561 | [0.0606167,0.141623] | 205 | 48.810 | 363144.6 | 3188.45 |
| source_numerics | 0.08 | continuous_bp140 | None | continuous BP | 0.224719 | [0.142995,0.316453] | 89 | 60.753 | 452000.9 | 3023.86 |
| source_numerics | 0.08 | disordered_phase_only | 0.0 | [-0.125,0.25] | 0.204082 | [0.129342,0.288861] | 98 | 66.378 | 493849.0 | 4095.13 |
| source_numerics | 0.08 | gamma_selected | 0.125 | [-0.125,0.25] | 0.190476 | [0.120404,0.270502] | 105 | 56.143 | 417702.9 | 3571.09 |
| source_numerics | 0.08 | reset_zero_gamma | 0.0 | [0.0,0.0] | 0.243902 | [0.155791,0.34182] | 82 | 60.756 | 452025.4 | 3752.63 |
| source_numerics | 0.08 | uniform_phase_only | 0.125 | [0.0,0.0] | 0.194175 | [0.122829,0.275506] | 103 | 55.573 | 413461.7 | 3539.64 |
| prior_tuned_numerics | 0.1 | continuous_bp140 | None | continuous BP | 0.666667 | [0.47188,0.820616] | 30 | 161.467 | 1201312.0 | 7031.07 |
| prior_tuned_numerics | 0.1 | gamma_selected,disordered_phase_only | 0.0 | [0.0,0.375] | 0.666667 | [0.47188,0.820616] | 30 | 162.400 | 1208256.0 | 7752.18 |
| prior_tuned_numerics | 0.1 | uniform_phase_only,reset_zero_gamma | 0.0 | [0.0,0.0] | 0.666667 | [0.47188,0.820616] | 30 | 162.400 | 1208256.0 | 7811.34 |
| source_numerics | 0.1 | continuous_bp140 | None | continuous BP | 0.769231 | [0.563525,0.906436] | 26 | 189.000 | 1406160.0 | 7637.68 |
| source_numerics | 0.1 | disordered_phase_only | 0.0 | [-0.125,0.125] | 0.769231 | [0.563525,0.906436] | 26 | 189.000 | 1406160.0 | 8586.99 |
| source_numerics | 0.1 | gamma_selected | 0.125 | [-0.125,0.125] | 0.833333 | [0.626158,0.950492] | 24 | 187.417 | 1394380.0 | 8591.82 |
| source_numerics | 0.1 | reset_zero_gamma | 0.0 | [0.0,0.0] | 0.769231 | [0.563525,0.906436] | 26 | 189.000 | 1406160.0 | 8577.56 |
| source_numerics | 0.1 | uniform_phase_only | 0.125 | [0.0,0.0] | 0.8 | [0.592963,0.928681] | 25 | 185.720 | 1381756.8 | 8511.37 |
| prior_tuned_numerics | 0.12 | continuous_bp140 | None | continuous BP | 1 | [0.831567,1] | 20 | 268.450 | 1997268.0 | 13279.35 |
| prior_tuned_numerics | 0.12 | disordered_phase_only | 0.0 | [-0.125,0.125] | 1 | [0.831567,1] | 20 | 268.450 | 1997268.0 | 14174.87 |
| prior_tuned_numerics | 0.12 | gamma_selected | 0.125 | [-0.125,0.125] | 1 | [0.831567,1] | 20 | 271.900 | 2022936.0 | 14045.27 |
| prior_tuned_numerics | 0.12 | reset_zero_gamma | 0.0 | [0.0,0.0] | 1 | [0.831567,1] | 20 | 268.450 | 1997268.0 | 14179.27 |
| prior_tuned_numerics | 0.12 | uniform_phase_only | 0.125 | [0.0,0.0] | 1 | [0.831567,1] | 20 | 272.400 | 2026656.0 | 14083.83 |
| source_numerics | 0.12 | continuous_bp140 | None | continuous BP | 1 | [0.831567,1] | 20 | 276.600 | 2057904.0 | 12604.56 |
| source_numerics | 0.12 | disordered_phase_only | 0.0 | [-0.24,0.66] | 1 | [0.831567,1] | 20 | 276.600 | 2057904.0 | 13674.33 |
| source_numerics | 0.12 | gamma_selected | 0.0625 | [-0.24,0.66] | 1 | [0.831567,1] | 20 | 269.550 | 2005452.0 | 13237.40 |
| source_numerics | 0.12 | reset_zero_gamma | 0.0 | [0.0,0.0] | 1 | [0.831567,1] | 20 | 276.600 | 2057904.0 | 13740.73 |
| source_numerics | 0.12 | uniform_phase_only | 0.0625 | [0.0,0.0] | 1 | [0.831567,1] | 20 | 269.550 | 2005452.0 | 13349.48 |
