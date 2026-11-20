# OBP4-aSCED damping campaign launched

The control is the existing canonical reproduction at `d = 0.1`. The
screen compares seven damping coefficients in each code's largest published
overcomplete ensemble. The control and the two best challengers carry
forward to fresh matched samples. The selected coefficient minimizes
logical failures, with all-path BP sweeps as the first tie-breaker.

The 20-CPU screen arrays are 62237235 for GB46, 62237240 for Toric128 and
62237245 for GB126. Confirmation arrays 62237239, 62237244 and 62237249
cover 8, 10 and 8 rates respectively. Collector 62237250 depends on all
three confirmation arrays and the original reproduction collector
62171606. The [dispatch receipt](dispatch.tsv) includes the full dependency
chain. The run root is
`/hpc/group/pfisterlab/mg551/storage/asced-spa-damping-261120`.

Verified the old damping, matched graph digests, and checked all available
archived shot fields for eight shots on each code. The GB46 pilot exercised
all selection stages, the sweep tie-break, reuse of the incumbent and a
damped confirmation with sample pairing. All 36 canonical regression tests
passed. The live report resolved all 26 rates. At launch 11 candidates
had written checkpoints using 220 CPUs. The first 256 live physical draws
matched across two candidates per active code, and the checkpoint audit
confirmed the recorded failure counts and sweep totals. The production
candidate ranking and confirmation results are pending.
