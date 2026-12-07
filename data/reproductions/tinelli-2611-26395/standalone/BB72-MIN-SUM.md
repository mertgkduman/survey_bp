# BB72 min-sum repeat at p=0.0003 and p=0.0005

The BB72 Z-memory runs use the highest-ranked min-sum finalists from the original selection record. The [width sweep](WIDTH50-PROTOCOL.md) supplies the circuits, affine graph banks and 32-sweep cap. The baseline and seven aSCED widths through K=256 use the same settings at each rate.

| Physical p | Scale α | Offset β | Damping |
|---:|---:|---:|---:|
| 0.0003 | 1.113767 | 0.631034 | 0.696684 |
| 0.0005 | 0.945178 | 0.539880 | 0.649829 |

The repeat regenerates the sum-product run's fresh multiple-fault draws using the same sampler and block seeds. Both min-sum runs stop at the first prefix with 50 wrong logical predictions at every width, within the original shot budget. Qualification replays complete affine paths and enumerates the zero- and one-fault outcomes and work for min-sum. The independent audit verifies the detector and logical outcomes and executed sweeps on the retained prefix.

The paired comparison uses the common audited prefix of the fresh stream. It counts shots failed by each decoder alone and verifies that both ledgers contain the same physical draws. Block and logical rate estimates add the exact zero- and one-fault contributions. The difference is min-sum minus sum-product, with pointwise 95% confidence sequences for the paired differences. The published sum-product sweep also includes its earlier cohorts.

## Replay

Copy the frozen reference source tree into the new run directory and include the current `bb72_minsum.py` and `width50_supervise.py`. Use the reference Python environment. The [repeat driver](bb72_minsum.py) verifies the reference audit and both original selection records. The standard controller runs qualification, sampling and audit on cases 0 and 1. The comparison driver requires both completed audits.

```bash
study="$run/frozen/data/reproductions/tinelli-2611-26395"
driver="$study/standalone"
export PYTHONPATH="$run/frozen/src:$driver:$study/followup:$study"
"$python" "$driver/bb72_minsum.py" prepare "$run" "$sum_product_run" "$selection_run"
"$python" "$driver/width50_supervise.py" "$run" "$python" --case 0 --case 1
"$python" "$driver/bb72_minsum.py" compare "$run"
```

The production directory is `/work/mg551/nbdem-bb72-minsum-261207`. The main measurements are in `width50-audited.csv`, the common-shot comparison is in `bb72-minsum-paired.csv`, and the corresponding JSON receipts bind their contents.
