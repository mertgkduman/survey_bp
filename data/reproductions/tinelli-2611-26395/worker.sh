#!/bin/bash
set -euo pipefail
campaign="$1"
repo="$2"
python_exe="$3"
phase="$4"
export PYTHONPATH="$repo/src"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export NUMBA_CACHE_DIR="$campaign/numba"
export PYTHONDONTWRITEBYTECODE=1
code="$repo/data/reproductions/tinelli-2611-26395"
if [ "$phase" = "report" ]; then
    exec "$python_exe" "$code/report.py" --root "$campaign/grid" --producer "$campaign/bin/nonbinary-dem" --output "$campaign/grid-audited.csv"
fi
task="$SLURM_ARRAY_TASK_ID"
index=$((task % 14))
shard=$((task / 14))
exec "$python_exe" "$code/run.py" --index "$index" --shard "$shard" --blocks 256 --root "$campaign/grid" \
  --producer "$campaign/bin/nonbinary-dem" --circuits "$campaign/circuits" --seed 2611261
