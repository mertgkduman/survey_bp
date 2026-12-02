#!/bin/bash
set -eu -o pipefail
root="$1"
python_exe="$2"
mode="$3"
export PYTHONPATH="$root/frozen/src" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export NUMBA_CACHE_DIR="${SLURM_TMPDIR:-${TMPDIR:-/tmp}}/nbdem-resolution-$UID"
read -r stage case lane lanes < <(sed -n "$((SLURM_ARRAY_TASK_ID + 1))p" "${RESOLUTION_TASKS:-$root/$mode.tsv}")
shift 3
exec "$python_exe" "$root/frozen/data/reproductions/tinelli-2611-26395/followup/resolution.py" \
   "$mode" "$root" "$stage" "$case" --lane "$lane" --lanes "$lanes" "$@"
