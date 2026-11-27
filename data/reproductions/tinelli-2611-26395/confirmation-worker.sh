#!/bin/bash
set -euo pipefail
campaign="$1"
frozen="$campaign/frozen"
python_exe="$2"
mode="$3"
export PYTHONPATH="$frozen/src"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export NUMBA_CACHE_DIR="$campaign/numba" PYTHONDONTWRITEBYTECODE=1
driver="$frozen/data/reproductions/tinelli-2611-26395/confirmation.py"
common=(--root "$campaign/grid" --producer "$campaign/bin/nonbinary-dem")
if [ "$mode" = audit ]; then
    exec "$python_exe" "$driver" audit "${common[@]}" --output "$campaign/grid-audited.csv"
fi
exec "$python_exe" "$driver" work "${common[@]}" --circuits "$campaign/circuits" --task "$SLURM_ARRAY_TASK_ID"
