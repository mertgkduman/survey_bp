---
status: complete
---

# BB72 K=256 block-failure resolution

Figure 3 reports block failures for the BB72 K=256 curve. The published counts at physical rates 0.0003, 0.0005, 0.001 and 0.002 were 30, 19, 13 and 25. The existing continuation jobs at the three rates below 50 block failures were prioritized within the allocated CPU limit.

The first prefix at 0.0003 contains 50 block failures in 13,171,310 conditional draws, including 4,176,473 new draws. Independent replay passed for its stopping block in Slurm job `63263060`. Each of the other three prefixes also reached 50 block failures and passed audit. [Campaign progress](/work/mg551/nbdem-width50-261203/bb72-block50/BB72-K256-PROGRESS.md)

Slurm controller `63263117` published the four audited points in `da69ce60`. Mobile Chromium confirmed the live Figure 3 rows and the checksum of the downloaded CSV. The [logical-error campaign recovery](../261207-imk-recover-the-last-tinelli-bb72-logical-er/261207-imk-SUMMARY.md) records the broader comparison.
