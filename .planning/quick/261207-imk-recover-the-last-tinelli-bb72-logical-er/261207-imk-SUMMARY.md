# BB72 block-failure release and logical-error recovery

All four BB72 K=256 points reached 50 block failures. The table and 128 independent audit lane hashes matched. Chromium verified the four live Figure 3 rows and the checksum of the downloadable table. Relative to the previous figure, the 95% interval widths changed by +17.9%, −23.7%, −12.9% and +7.2% in increasing physical error rate. [GitHub release](https://github.com/mertgkduman/survey_bp/commit/da69ce60a3aa84b750b89e7e4c64d1b78cdd0bd5)

The broader logical-error campaign has audited 104 of its 112 measurements. Its last rate, BB72 at p=0.001, reached 44 logical errors at K=256 in the sealed prefix before the controller ran out of work-array attempts. The controller now tracks consecutive arrays without checkpoint progress. Regression checks covered legacy histories with 24 arrays, a productive restart after earlier stalls and termination after consecutive stalls.

Recovery array `63433517` resumed at block 4019 with 64 workers. Supervisor `63433518` coordinates the remaining sampling and audit. The original GitHub release job `63248036` now depends on this supervisor. The original seeds, decoder settings, event ledgers and shot cap govern the continuation.
