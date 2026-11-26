# GB126 finite-bias refinement complete

The paired screen evaluated 14 arms on 37,377 independent weight-stratified shots each and selected finite log odds 10 at p=.03. The independent unfiltered holdout used 262,144 common shots, with 60 failures under log odds 10, 61 under 6.5, and 58 under hard zero. The paired LER differences remain unresolved. The same-GPU p=.03 replay used 31.6% less exact-pruned wall time under log odds 10.

At p=.06, the 282 archived shots reproduced all corrections, including 88 finite-bias winners with nonzero affine assignments. Hard zero capped on every one of the 88 winning graphs. The 1,024 fresh shots showed the same pattern on 341 winning graphs. Finite log odds 14 reduced full-scan work by 78.5% and exact-pruned wall time by 11.0% on the fresh batch. Shared converged paths took 4.079 versus 4.082 mean sweeps, so the main savings came from avoiding caps.

All Slurm tasks completed with exit code 0. The audit checked code and ledger digests, independently recomputed original syndrome and logical outcomes, reproduced archived candidates and examined prefixes, and verified path counts, physical selection and pruning certificates. The aSCED virtual-bit, compiled BP4, ensemble and overcomplete regression suite passed 22 tests.

The shared scratch evidence is in `/work/mg551/asced-gb126-refine-261126`. The frozen input manifest SHA-256 is `77870dcfc8cb37197e3671e0204047d2010ce270a84e25f848323ff22f408ab3`. The later p=.03 replay driver SHA-256 is `6b618ca082ae4133e2ca6bb90b8d06df8177416a625588ec85f87cc666d0e665`. The final tables, reports, and Slurm IDs are under [GB126 bias refinement](../../../data/reproductions/wursthorn-2605-06547/gb126-bias-refinement/README.md).
