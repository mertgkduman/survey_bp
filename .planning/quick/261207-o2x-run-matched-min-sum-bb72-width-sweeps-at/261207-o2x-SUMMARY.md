---
status: in_progress
---

# Matched BB72 min-sum repeat

The two runs use the highest-ranked min-sum setting from each original tuning record. Both replayed the first sealed sum-product batch byte for byte, passed full-width qualification, and enumerated their zero- and one-fault contribution. Independent production checks at both rates verified the first 512-shot min-sum ledgers and their matched physical draws. The protocol records the settings, audit method, and paired comparison denominator. [Repeat protocol](../../../data/reproductions/tinelli-2611-26395/standalone/BB72-MIN-SUM.md)

Supervisor `63446004` runs the two independent audits and the 50-logical-error stopping rule. Sampling arrays `63446068` and `63446067` began at p=0.0003 and p=0.0005 with 64 and 32 workers. Paired report `63446065` waits for both audits. The [campaign checkpoint](/work/mg551/nbdem-bb72-minsum-261207/WIDTH50-PROGRESS.md) tracks how many logical errors have been collected at each width.
