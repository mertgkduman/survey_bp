# Color and surface d=5 width sweeps

The color and surface Z-memory comparisons cover five physical error rates each. At every rate the tuned mixed-alphabet BP baseline and all seven aSCED widths through K=256 use the same physical draws and a cap of 32 sweeps per path. Every plotted point reached at least 50 wrong logical predictions. [Audited rates and counts](width50-d5-audited.csv) · [Independent audit receipt](width50-d5-audited.json)

Counts refer to shots conditioned on at least two physical faults. Rate estimates and means include the exact zero- and one-fault contributions. The pointwise 95% confidence sequences account for stopping the sample after the error target is reached. Figure 3 shows block failure, which includes either a detector mismatch or a wrong logical prediction. The logical-error view reports wrong logical predictions on all outputs.

The [sampling and stopping driver](width50.py) and [independent auditor](width50_audit.py) use the frozen [tuning choices](../followup/selection.csv) and the [affine graph banks](FACTORIAL.md). The receipt binds 32 audit lanes per rate to the exported table.
