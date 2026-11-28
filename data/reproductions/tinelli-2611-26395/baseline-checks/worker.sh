#!/bin/bash
set -euo pipefail
campaign="$1"
out="$2"
mode="$3"
frozen="$campaign/frozen"
export PYTHONPATH="$frozen/src:$frozen/data/reproductions/tinelli-2611-26395"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export NUMBA_CACHE_DIR="$out/numba" PYTHONDONTWRITEBYTECODE=1
python_exe=/hpc/group/pfisterlab/mg551/storage/survey_bp/.venv/bin/python
if [ "$mode" = work ]; then
    lane=$(sed -n "$((SLURM_ARRAY_TASK_ID + 1))p" "$out/lanes.txt")
    exec "$python_exe" "$out/sensitivity.py" work --campaign "$campaign" --output "$out" --lane "$lane"
fi
exec "$python_exe" "$out/sensitivity.py" collect --campaign "$campaign" --output "$out"
