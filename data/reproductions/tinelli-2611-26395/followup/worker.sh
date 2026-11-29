#!/bin/bash
set -euo pipefail
root="$1"
mode="$2"
python_exe="$3"
study="$root/frozen/data/reproductions/tinelli-2611-26395/followup"
export PYTHONPATH="$root/frozen/src"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1 NUMBA_CACHE_DIR="$root/numba"
cd "$root"
sha256sum --quiet -c inputs.sha256
case "$mode" in
    train|tuned|asced)
        exec "$python_exe" "$study/campaign.py" "$mode" --task "$SLURM_ARRAY_TASK_ID" --root "$root"
        ;;
    tuned-audit|asced-audit)
        exec "$python_exe" "$study/audit.py" "${mode%-audit}" --root "$root"
        ;;
    report)
        exec "$python_exe" "$study/report.py" "$root"
        ;;
esac
exit 2
