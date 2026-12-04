---
status: in-progress
---

# Soft aSCED on the BB144 mixed detector model

Each affine row (A_i e) has an auxiliary bit (u_i) and an added check (A_i e\oplus u_i=0). A common prior log-odds (b=\log[P(u_i=0)/P(u_i=1)]) is used within each ensemble. The auxiliary bits remain active throughout BP. A graph contributes one trajectory. Candidate selection checks the original detectors and uses the original categorical likelihood. Directed-message counts include all auxiliary edges.

The two cases are twelve-round Z-memory at 0.003 and 0.005. Both screen 256 graphs at depths 2, 8, 32 and 64 with biases 0.5, 2, 4 and 8, plus a zero-bias depth-two control. The original tuned mixed BP kernel and 60-sweep per-path ceiling are shared. The 32-shot screen contains 16 ordinary and 16 high-sweep development shots. Four settings advance per rate to 128 independent unfiltered selection shots.

Confirmation uses shared fresh unfiltered shots for the selected soft setting, its hard-zero geometry control, exhaustive (K=256) and single-path tuned BP. It starts at 1,024 shots per rate. Insufficiently resolved rates proceed to 2,048, 4,096, 8,192 and 16,384 as needed. Each arm needs ten logical block failures. The report contains directed work, original-syndrome validity, logical block and bit outcomes, and pointwise uncertainty adjusted for the sequential looks.

The graph banks preserve the 64 original depth-two graph prefixes and pass the independent rank check at both rates. The optimized builder passed exact augmented-model, compiled-array and BP-output checks against the direct lifting construction on both BB144 models. Eight focused tests passed. A small actual-circuit fixture checked screen, selection, paired confirmation and the extension decision. A separate real 0.005 qualification ran all 256 trajectories at depth 64 and bias 2 and audited the retained physical candidate and the full work count.

The optimized frozen cohort uses the same bank and sample hashes as its unstarted predecessor. Its screening array and dependent jobs are submitted. The screen was held by the cluster CPU limit at handoff.

- [Frozen plan](/work/mg551/bb144-soft-261204.ASXZWz/run/plan.json)
- [Full-width qualification](/work/mg551/bb144-soft-261204.ASXZWz/qualification/p005-d64-b2.json)
- [Slurm job IDs](/work/mg551/bb144-soft-261204.ASXZWz/jobs.tsv)
