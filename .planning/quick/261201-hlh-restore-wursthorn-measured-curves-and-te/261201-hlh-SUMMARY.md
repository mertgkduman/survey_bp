# Wursthorn curves and standalone mixed-DEM aSCED

The workbench now imports 177 completed Wursthorn measurements across 22 series and presents Figures 2–5 with their published reference points. Figure 4 uses Type I failures divided by all observed failures. The uncertain attribution of the Figure 2 BP4 source curve is marked in the data.

The standalone experiment uses the original grouped circuit priors and original detector and observable maps. It compares BP, overcomplete BP, and their affine ensembles without postprocessing. A 256-shot screen selected among weights 2, 4 and 6 and 4 or 16 paths independently for each graph family and budget. A fresh 1,024-shot confirmation at each of the 14 Tinelli circuit/rate points measured original detector mismatches and logical prediction errors separately. At 32 sweeps per path, the selected 16-path OBP ensembles reduced wrong logical predictions from 28 to 19 on surface d5 and from 51 to 32 on color d5 at physical rate 0.004.

The prespecified larger-width extension retained the first 256 confirmation shots from each high-rate circuit. It compared nested 4, 16, 64 and 256-path ensembles, checked all 384 path segments and preserved paired outcomes. At 64 paths BP produced no logical or detector failures on the BB72 subset, compared with 15 block failures for single-path BP. The exact 95% upper bound for zero failures in 256 shots is 1.43%. The costs are reported alongside the failure counts. [Study and results](../../../data/reproductions/tinelli-2611-26395/standalone/RESULTS.md) · [Evidence archive](../../../data/reproductions/tinelli-2611-26395/standalone/archive.json)

The local release candidate passed 31 targeted research tests and a Chromium test covering all four figures and custom fraction plots. The simulation audits regenerated the matched samples, checked original and augmented parity and verified path work. The standalone regression suite passed 10 tests. Both group-filesystem evidence archives passed comparison with their source directories.

The study commits are `c71137ed`, `a871e202` and `18d17579`. The workbench release commit is `025c5131`.
