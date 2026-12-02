#!/bin/bash
set -eu -o pipefail
width_root="$1"
interpreter="$2"
export PYTHONPATH="$width_root/frozen/src"
export PYTHONDONTWRITEBYTECODE=1
export NUMBA_CACHE_DIR="${SLURM_TMPDIR:-${TMPDIR:-/tmp}}/nbdem-width-$UID"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
study="$width_root/frozen/data/reproductions/tinelli-2611-26395/standalone"
: "${SLURM_ARRAY_TASK_ID:?expected a Slurm array task id}"
exec "$interpreter" "$study/width.py" work "$width_root" "$SLURM_ARRAY_TASK_ID"
