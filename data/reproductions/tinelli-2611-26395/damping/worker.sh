#!/usr/bin/env bash
set -euo pipefail

run_root=$1
interpreter=$2
stage=$3
task_file=$4
shift 4
study="$run_root/frozen/data/reproductions/tinelli-2611-26395/damping"

export PYTHONPATH="$run_root/frozen/src"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export NUMBA_CACHE_DIR="/tmp/$USER/$(basename "$run_root")-numba"
mkdir -p "$NUMBA_CACHE_DIR"

row=$(sed -n "$((SLURM_ARRAY_TASK_ID + 1))p" "$task_file")
if [[ -z "$row" ]]; then
  echo "Missing task $SLURM_ARRAY_TASK_ID in $task_file" >&2
  exit 1
fi
IFS=$'\t' read -r case_id dem block shots deltas seed <<< "$row"
exec "$interpreter" "$study/run_block.py" \
  --root "$run_root" --stage "$stage" --case "$case_id" --dem "$dem" \
  --block "$block" --shots "$shots" --deltas "$deltas" --seed "$seed" "$@"
