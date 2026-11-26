# Circuit-level aSCED

This controlled adaptation decodes the released PriorTilt XZ circuits for
BB144, BB70 and GB102 and the released BB144 XYZ pair. Stim produces the
undecomposed detector error model. There is one Bernoulli variable per
error instruction, including hyperedges, with each original probability
and observable effect preserved. [PriorTilt source paper](https://arxiv.org/html/2611.13373v1)

A neutral 40-sweep min-sum probe supplies a candidate and posteriors.
On nonconvergence the ensemble enumerates assignments to fault
coordinates selected from an echelon form of the original detector
matrix. Free coordinates ensure that each assignment defines a
nonempty affine subcode for every feasible input syndrome. The
residual rule first considers coordinates incident to unsatisfied
checks and then sorts by absolute posterior. A posterior-only rule
also participates in the screen. Assignment order is least-significant
bit first.

Working parity rows retain all original rows. Duplicate rows repeat a
check and its observed target. XOR rows sum two original parity equations
and their observed target. The mixed family uses both operations. The
screen varies redundancy, ensemble path count, per-path sweep cap,
damping, scaling, offset and candidate score. Minimum original-prior cost
or minimum Hamming weight selects the first eligible candidate at a tie.
The initial probe is the fallback when every path fails. This transfers
the affine and overcomplete construction to binary DEM fault variables.
[aSCED code-capacity paper](https://arxiv.org/pdf/2605.06547v2)

The [paper policy campaign](../paper-policy-companions/README.md) compares
the compatible BP policies at the same circuit and noise points, including
the separate BB144 XYZ memory pair.

CPU paths call the canonical masked min-sum segment. CUDA accumulates each
variable's incoming messages in the same declared edge order and uses
separate rounded operations for the damping blend. The hardware gate
compares selected bits, path order, work and solver outcomes against the
CPU on archived inputs from all four groups. An independent parser of the
original Stim DEM verifies detector and observable parities. The ledger
retains nonconvergence, observable failure, selected fault bits, path
work, assignments and costs.

The archived BP40 nonconvergence cohort has three disjoint slices for
coarse tuning, refinement and held-out selection. The plain BP40 control
appears in every slice. Within the ensemble alternatives, the fewest
observable errors wins and directed edge updates break ties. The chosen
recipe is fixed per code and DEM mode. Confirmation uses fresh Stim
samples at all 14 released code/mode/rate points. Each memory basis
targets 20 observable errors or 100 million shots and checkpoints the
exact ordered prefix. The result is the sum of the two basis error
rates divided by the circuit's syndrome cycles. The report compares
it with the existing PriorTilt, Relay-BP, and Beam Search references.
The released XYZ table supplies PriorTilt and Relay-BP-5 references.
These are comparable circuit rates with independent samples.

Production evidence lives on the shared `/work` filesystem. Each basis
worker writes hash-bound chunks and a terminal summary. A separate CPU
audit reruns the original-DEM outcome and work checks over the retained
chunks. The Slurm arrays have no local concurrency throttle, so the
scheduler queues requests beyond the simultaneous account allocation.

The convergence follow-up adds unpinned retries on the original and
working graphs. A rank-aware splitter rule permits any fault coordinate
whose unit vector is independent modulo the original detector rows and
the other coordinates in its group. The follow-up verifies its source
chunks, takes disjoint tuning slices from audited first-wave BP40 failures
at BB144 XZ p = 0.003 and BB70 XZ p = 0.002, and expands leg lengths
and widths. Confirmation uses a separate Stim seed.

```sh
bash data/reproductions/circuit-asced/launch.sh /work/mg551/asced-circuit-261123
root=/work/mg551/asced-circuit-261123
PYTHONPATH="$root/frozen" .venv/bin/python "$root/frozen/campaign.py" collect "$root"
bash data/reproductions/circuit-asced/launch.sh /work/mg551/asced-circuit-recovery-261123 "$root"
```

The binary soft-aSCED follow-up uses one affine assignment per graph
and compares zero targets with four auxiliary-bit scoring policies.
[Methods, matched timing, and holdout results](SOFT-ASCED.md)

The BB70 recovery weight study tunes uniform affine weights first, then
varies the weights and their frequencies across groups at the same
enumeration budget. [Paired affine weight study](affine-weight-study/README.md)
