#!/usr/bin/env bash
set -euo pipefail

root=$1
baseline=$2
mode=$3
export PYTHONPATH="$root/frozen"
export NUMBA_NUM_THREADS="$SLURM_CPUS_PER_TASK"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python="$SLURM_SUBMIT_DIR/.venv/bin/python"
driver="$root/frozen/asced_damping.py"
args=("$mode" --root "$root" --baseline "$baseline" --workers "$SLURM_CPUS_PER_TASK")

if [[ $mode == collect ]]; then
    "$python" "$driver" "${args[@]}" --audit > "$root/comparison.csv.tmp"
    mv "$root/comparison.csv.tmp" "$root/comparison.csv"
else
    args+=(--code "$4")
    if [[ -n ${SLURM_ARRAY_TASK_ID:-} ]]; then
        args+=(--index "$SLURM_ARRAY_TASK_ID")
    fi
    exec "$python" "$driver" "${args[@]}"
fi
