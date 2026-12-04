#!/bin/bash
set -euo pipefail
root="$1"
py="$2"
mode="$3"
export PYTHONPATH="$root/frozen/src" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export NUMBA_CACHE_DIR="${SLURM_TMPDIR:-${TMPDIR:-/tmp}}/nbdem-factorial-$UID"
standalone="$root/frozen/data/reproductions/tinelli-2611-26395/standalone"
table="${FACTORIAL_TASKS:-$root/factorial-$mode.tsv}"
read -r -a tile < <(sed -n "$((SLURM_ARRAY_TASK_ID + 1))p" "$table")
if [[ "$mode" == work ]]; then
    exec "$py" "$standalone/factorial.py" "$root" work "${tile[@]}"
fi
exec "$py" "$standalone/factorial_audit.py" "$root" tile "${tile[@]}"
