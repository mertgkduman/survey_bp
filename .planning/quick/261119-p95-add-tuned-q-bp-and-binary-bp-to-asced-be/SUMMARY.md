# Standalone BP comparisons on the aSCED grids

Submitted 78 confirmation points for regular binary BP, tuned binary BP
and tuned joint Q-BP. The design covers GB46, Toric128 and GB126 with the
same depolarizing rates and stopping rules as the aSCED campaign. The
ordinary BP caps are 25, 25 and 200 sweeps. For binary BP the cap applies
to each CSS component and work counts both components.

Each of the six tuning tasks uses 20 CPUs. The screen covers 50
sum-product and min-sum policies on 8,192 shared anchor shots. The best
six and neutral SPA compete on 16,384 held-out shots. Selection minimizes
sweeps within the prespecified near-best failure-count tolerance. All
confirmation points use 16 CPUs and fresh shared draws across arms.

The regular array is 62172650, tuning is 62172651, confirmations are
62172652–62172657 and collector 62172658. Regular BP and tuning were
eligible and waiting at the 400-CPU association limit. Each confirmation
array waits on its corresponding tuning task. The collector will rehash
completed evidence and write the comparison CSV.

The pilot exercised every code and arm, both kernels, all tuning stages
and collection. Independently checked original-code syndromes and outcomes
on all 1,440 confirmation pilot shots. Verified matched confirmation
sampling, disjoint tuning phases, 78 production point identities and
accepted Slurm dependencies. Ten canonical BP4 and aSCED tests passed.
