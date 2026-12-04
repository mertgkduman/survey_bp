# Tune BB144 mixed-alphabet aSCED

1. Pin the existing BB144 Z-memory circuit, detector error model, tuning record, and affine bank. Start at physical rates 0.003 and 0.005.
2. Screen BP controls on the actual aSCED ensemble. Compare affine row weight, depth, and overlap in the detector graph at the same path and sweep caps. Independently check affine rank modulo the detector and logical row spaces.
3. Use separate deterministic seeds for development, selection, and confirmation. Keep a frozen baseline, a control-only arm, a row-only arm, and a jointly tuned arm on paired, fresh confirmation shots. Measure logical shot failures, logical bit failures, syndrome consistency, and all-path directed messages.
4. Check the baseline against its original implementation, qualify fresh terminal predictions independently, and retain manifests, ledgers, and paired counts. Treat estimates below ten failures as preliminary.
