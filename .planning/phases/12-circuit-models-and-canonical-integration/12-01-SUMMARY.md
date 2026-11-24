---
phase: 12-circuit-models-and-canonical-integration
plan: 01
subsystem: circuit decoding
requirements: [CIR-02, CIR-03]
---

# Four-state circuit aSCED

The controller reuses the canonical BP4 flooding sweep on binary detector checks and quaternary group states. Each group is either an original Bernoulli fault or a disjoint triple of full detector/observable signatures (a,b,a\oplus b). Summing the original independent probabilities over all assignments giving the same two XOR coordinates preserves the joint distribution of detectors and observables. A stored maximum-likelihood local witness lifts each state to the original fault vector. Scoring can use the grouped state mass, the lifted original likelihood, or aggregated mass over distinct valid states with the same logical prediction. The mass of the finite candidate list is only an approximation to its logical class probability.

Groups of independent free coordinates define affine paths. The default chooses coordinates independent modulo the joint detector/observable row space, which guarantees an equal cardinality partition for every feasible fixed detector/observable pair. Single pinned coordinates are substituted out of each graph and the conditional priors and parity targets shift with their assignment. Multi-coordinate splitters add parity factors and separately require the assigned virtual check values. Duplicate/XOR checks keep the same feasible set. Every retained candidate is independently checked on the original DEM. The per-path receipt identifies its pins, virtual bits, work, validity, lifted candidate hash and accepted logical prediction.

The original code-capacity experiment used sparse stabilizer-derived splitters, code-specific overcomplete matrices and sum-product updates. The circuit controller uses virtual unit splitters and min-sum updates. The regrouping retains the declared independent DEM distribution, with group membership chosen from full signatures. Fault-location marginals omitted by DEM extraction are unavailable to this procedure. [Wursthorn et al.](https://arxiv.org/html/2605.06547v2) · [Tinelli et al.](https://arxiv.org/html/2611.26395v1) · [Maan et al.](https://arxiv.org/html/2510.14060v2)

## Verification

Exhaustive fixtures check XOR masses, highest-likelihood witness costs, detector/observable distribution preservation, overcomplete constraints, complete affine assignment coverage, deterministic offsets, original-candidate scoring, and work totals. The CPU solver and the batch CUDA solver use the same check order and hard decision rule. Hardware numerical comparisons are separately bound to their inputs and devices. The broader circuit integration phase remains open.

Code and sources are linked from [the experiment report](../../../data/reproductions/circuit-asced/BP4-RESULTS.md).
