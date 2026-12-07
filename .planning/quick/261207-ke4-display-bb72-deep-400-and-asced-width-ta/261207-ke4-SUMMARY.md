---
status: complete
---

# BB72 tables in the Tinelli workbench

The paper view shows two compact BB72 tables above the plots. The first contains all eight audited arms from the 400-sweep direct-Stim study. The second contains the eight standalone width arms with a 32-sweep cap per path. Each rate uses one matched width cohort. The audit with 50 logical failures per width supplies the rows at 0.0003, 0.0005 and 0.002. The earlier audited ten-error cohort supplies the row at 0.001.

The update preserves the previous public catalog records, including the detailed deep and width figures and the Figure 3 K = 256 block-failure curve. The new width dataset binds 24 rows to the original result digest and 96 lane audit digests. The broader published catalog contains a local presentation dataset whose source is unavailable in a clean public checkout, so the release added only the BB72 catalog records. The relevant catalog and curve suite passed 58 tests with that presentation input supplied locally. Chromium verified both tables and the original figure row counts on desktop and mobile. Both tables remain accessible when the plot curves are hidden, and all three source CSVs are linked.

- [Deep 400 source table](../../../data/reproductions/tinelli-2611-26395/followup/deep-400-final.csv)
- [50-error BB72 width results](../../../data/reproductions/tinelli-2611-26395/standalone/bb72-width50-audited.csv)
- [Earlier BB72 width results](../../../data/reproductions/tinelli-2611-26395/standalone/bb72-ten-errors.csv)
