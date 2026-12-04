# BB144 mixed-alphabet detector decoding

The comparison uses the released 12-round BB144 Z-memory circuits at physical noise rates 0.001, 0.002, 0.003, 0.004 and 0.005. The mixed detector model has 936 detectors, 12 logical observables, 6,840 binary fault groups and 936 four-state fault groups at each rate. The unit of logical error probability is one 12-round memory shot.

All arms use the same mixed detector model and the canonical scalar-message kernel. The controls are default sum-product BP and independently tuned BP. The aSCED arms run the tuned kernel at nested widths \(K=4,8,16,32,64,128,256\). Each path has a cap of 32 sweeps. Each affine graph has two weight-four rows, with one coordinate per categorical group and independent rows modulo the joint detector and logical rowspace. Eligibility and logical errors use the original detector and observable maps. Candidate likelihoods use the original categorical priors. All arms are standalone.

Each noise rate uses separate screening, training, selection and confirmation seeds. Selection ranks policies by wrong logical observations, then block failures, then directed-message count on the independent selection shots. A block failure is either a detector mismatch or a wrong logical observation. The independent physical qualification compares Stim fault replays and parity moments with the mixed model. The decoder qualification checks the nested path outcomes against the full canonical search.

Confirmation uses fresh independent Stim shots shared by all arms at a given rate. Each rate retains the first chronological common prefix in which every arm has at least ten wrong logical observations. Outcomes, terminal candidates and per-path work are sealed before advancing the prefix. The audit regenerates shot inputs, checks original parity projections and selected paths, and reproduces the exact stopping shot.

[Live BB144 results and counts](</work/mg551/bb144-mixed-261203/BB144-MIXED-PROGRESS.md>)
