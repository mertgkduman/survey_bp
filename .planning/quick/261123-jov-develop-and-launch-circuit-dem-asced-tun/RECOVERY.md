# Fresh circuit results and convergence follow-up

The first-wave snapshot at 7:00 p.m. ET on November 23 contains 13
audited basis runs and six audited X/Z pairs. The selected aSCED
has a higher LER than each of the three reference decoders at all six
pairs. Across the four completed BB144 XZ rates, 135 of 160 wrong
observable predictions came from the invalid fallback after all
paths failed. The remaining 25 came from detector-valid list
candidates. [Audited initial pairs](initial-fresh-confirmations.csv)

At BB144 XZ p = 0.003, LER per cycle was 0.001021 for aSCED,
0.00005574 for PriorTilt, 0.00011865 for Relay-BP and 0.00013116 for
Beam Search. At BB70 XZ p = 0.002, the same values were 0.00013129,
0.00001164, 0.00002196 and 0.00003301.

The follow-up expands individual legs to 320 sweeps in the coarse
screen and adds unpinned original and redundant-graph retries.
The rank-aware variant picks independent fault-coordinate constraints
modulo the original detector row space. It can pin pivot coordinates,
including ones incident to the residual syndrome. Both variants preserve
the original detector and observable evaluation.

At each of the two rates, 640 audited first-wave BP40 nonconvergences
per basis were split into 160 coarse, 160 refinement and 320 held-out
shots. The 66 CPU trials and the two H200 equivalence tasks completed.
On the 320 combined coarse shots, the current leader reduces
observable errors from 10 to four on BB144 and from seven to four on
BB70 on the same archived shots. The leader uses 16 affine paths, two
unpinned retries, 120 sweeps per path, 50% extra XOR rows, damping
0.2, scaling 0.9 and offset 0.15. GPU alternatives, held-out selection
and the new fresh confirmations are still in the queue.
[Coarse recovery comparison](recovery-coarse.csv)

The first-wave and recovery frozen plans live in
`/work/mg551/asced-circuit-261123` and
`/work/mg551/asced-circuit-recovery-261123`. The latter uses an
independent confirmation seed and leaves the first-wave jobs and
outputs intact. [Recovery dispatch](recovery-dispatch.tsv)
