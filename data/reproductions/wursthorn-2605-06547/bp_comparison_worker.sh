#!/usr/bin/env bash
set -euo pipefail

root=$1
source_dir=$2
mode=$3
export PYTHONPATH="$root/frozen"
export NUMBA_NUM_THREADS="$SLURM_CPUS_PER_TASK"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python="$SLURM_SUBMIT_DIR/.venv/bin/python"
driver="$root/frozen/bp_comparison.py"

if [[ $mode == collect ]]; then
    "$python" "$driver" collect --root "$root" --audit > "$root/comparison.csv.tmp"
    mv "$root/comparison.csv.tmp" "$root/comparison.csv"
else
    exec "$python" "$driver" "$mode" --root "$root" --source "$source_dir" --index "$SLURM_ARRAY_TASK_ID"
fi
