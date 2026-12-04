---
status: in_progress
---

# BB72 K=256 block-failure resolution

Figure 3 reports block failures for the BB72 K=256 curve. The published counts at physical rates 0.0003, 0.0005, 0.001 and 0.002 were 30, 19, 13 and 25. The existing continuation jobs at the three rates below 50 block failures were prioritized within the allocated CPU limit.

The first prefix at 0.0003 contains 50 block failures in 13,171,310 conditional draws, including 4,176,473 new draws. Independent replay passed for its stopping block. The complete prefix audit is Slurm job `63263060`. The other three prefixes are below 50. The live local status table is `/work/mg551/nbdem-width50-261203/bb72-block50/BB72-K256-PROGRESS.md`.

Slurm controller `63263117` dispatches independent audits and publishes the four points through GitHub after their audit receipts match. Static checks and a mobile Chromium run passed on a local fixture for both the four-point release and its handoff to the full 50-logical-error comparison. That campaign continues under supervisor `63247883`.
