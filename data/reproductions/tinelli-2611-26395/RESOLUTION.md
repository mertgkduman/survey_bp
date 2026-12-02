# Figure 3 and follow-up resolution

Figure 3 plots block failure, the union of a wrong logical prediction and an output inconsistent with the detectors. After successful OSD the two counts coincide. The workbench preserves that ordinate when overlaying paper points. It also reports wrong logical predictions on every emitted output, including nonconverged BP. The ten-error target uses this latter count.

The source table uses the original 65,536-shot grid at the two rates outside the confirmation design and fresh confirmation at the other twelve rates. Three source inputs need additional sampling for five arms. The lowest surface rate includes both local OSD arms and has no corresponding paper points for them. The two lowest BB72 extensions run only mixed BP+OSD and append independent shots to the corresponding confirmation rows. Other arms keep their original estimates and denominators. The lowest surface extension runs all four arms on paired shots. [Source table](figure-3-best-audited.csv) · [Published Figure 3](https://arxiv.org/html/2611.26395v1#S5)

## Figure 3 discrepancies

The split–merge–regroup construction was checked against the authors' released export, including the order of the groups and bases, the priors and the resulting Tanner graphs. All 14 circuit/rate inputs agreed, and Table II is reproduced. The largest observed difference in a state probability was \(1.56\times10^{-15}\). [Model qualification](qualification-grid.json)

The independent confirmation left three of 54 local and published intervals disjoint. Two are the mixed BP+OSD color d5 points at \(p=0.001\) and \(p=0.002\). A matched replay on 524,288 and 262,144 shots moved the local rates from 0.001423 and 0.006210 to 0.000759 and 0.003658 when it took the posterior one check update earlier. The digitized paper rates were 0.001000 and 0.004725. The alternate convention produces overlap at both points while both paper point estimates remain above its local intervals. Stable log-domain boxplus preserved the recorded outcomes in the color sensitivity cohort. The retained Figure 3 curves keep the original 100-check convention. [Full source comparison](baseline-checks/final/source-point-assessment.csv) · [Posterior replay](baseline-checks/final/order-assessment.csv) · [Equation and native OSD diagnostics](baseline-checks/README.md)

The third nonoverlap is the surface d5 plain binary BP point at \(p=0.002\). The canonical estimate was 0.092674 on 262,144 confirmation shots and the digitized paper estimate was 0.084599. The native LDPC parallel sum-product replay matched all 24,294 canonical block failures on the same 262,144 shots, with zero paired disagreements. Both backends used the same binary DEM. The source gap remains after this check. [Paired native replay](baseline-checks/surface-native-bp.json)

## Follow-ups

The 100-sweep resolution holdouts preserve the frozen BP parameters, sweep budgets, and graph banks. The tuned BP and aSCED arms use distinct IID Stim streams. Within each stream and rate, the arms share a denominator that stops at the end of the first 256-shot block with at least ten wrong logical predictions in every arm. Reports keep block failure, detector mismatch, and controller failure separate. A deterministic cache reuses the decoder's path candidates and work counts for identical detector inputs. Logical truth stays specific to each shot. The extension therefore supplies observed errors and decoder work. The original runs supply uncached CPU timings. [Tuned BP](followup/tuned-resolved.csv) · [aSCED](followup/asced-resolved.csv) · [Original holdouts](followup/RESULTS.md)

The audited 400-sweep study reached its logical-error target at all 14 rates. It records exact stopping at the first qualifying shot. [400-sweep results](followup/deep-400-results.md)

## Evidence and replay

The 100-sweep and Figure 3 extensions use `/work/mg551/nbdem-resolution-261202`. This directory contains the frozen decoder source, seeds, input identities, Slurm task tables, verified block outputs and audit receipts. The Figure 3 replay freezes the 100-check kernel identified in the confirmation manifest. The tuned and affine routes use the implementation and controls identified in the original 100-sweep evidence. The final reducer regenerates each Stim block, checks the selected decoder output against the original detector and observable maps, verifies work and seals the completed cohort. Confidence sequences account for the observation-based stopping rule.

The active run records the main and supplemental worker arrays and the final audit in `jobs.tsv`. The audit partitions completed ledgers into contiguous ranges and verifies that their union contains the first qualifying stopping block. Its final tables are written to the run's `final/` directory. Each catalog refresh uses only completed audits and leaves the previous measurement visible where sampling is in progress.
