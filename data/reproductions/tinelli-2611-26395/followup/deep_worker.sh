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
    run)
        read -r case_index slot lanes < <(sed -n "$((SLURM_ARRAY_TASK_ID + 1))p" "$root/slots.tsv")
        exec "$python_exe" "$study/deep.py" "$root" "$case_index" "$slot" "$lanes"
        ;;
    audit)
        exec "$python_exe" "$study/deep_audit.py" "$root" "$SLURM_ARRAY_TASK_ID" --workers "${SLURM_CPUS_PER_TASK:-1}"
        ;;
    report)
        exec "$python_exe" "$study/deep_report.py" "$root"
        ;;
esac
exit 2
