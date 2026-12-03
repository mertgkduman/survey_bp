# Tuned BB72 aSCED through 256 paths

The four BB72 noise rates retained the earlier rate-specific tuned BP parameters, one tuned control path, and seven nested aSCED widths through 256. Every path used the same 32-sweep cap. The two weight-four affine rows per graph used the validated shared bank. Every result uses standalone decoding.

The completed audit covered 5,425 shards and 274,464 randomized multiple-fault draws. The reported conditional IID mixture has 172,032 of those draws. The zero- and one-fault populations were enumerated exactly. The physical channel sampler passed 64 deterministic Stim replays and matched the grouped model on 572 parity moments at each rate. The accelerated path selection passed 28 original full-width replays, and 17 targeted decoder and audit tests passed.

At 0.002 the 256-path arm observed 15 IID logical errors, with estimated probability 0.000228 and a pointwise 95% interval from 0.0000611 to 0.000570. The three lower rates give upper limits at 256 paths. Selective replay of previous audited OSD failure shots supplies an independent logical-error lower bound at all four rates.

The targeted three-fault run audited 32,768 further draws. It observed one full-width logical error in the connected triple subset at 0.0003 and zero at 0.0005. The paired block-failure difference favored 256 paths at all four rates with pointwise 95% intervals below zero. Absolute lower-rate logical precision is still open.

[Measured BB72 curves and auditable counts](../../../data/reproductions/tinelli-2611-26395/standalone/BB72-WIDTH-RESULTS.md)
