#!/bin/bash
set -eu -o pipefail
study_root="$1"
stage="$2"
interpreter="$3"
cd "$study_root"
export PYTHONPATH="$study_root/frozen/src"
export PYTHONDONTWRITEBYTECODE=1
export NUMBA_CACHE_DIR="${SLURM_TMPDIR:-${TMPDIR:-/tmp}}/nbdem-standalone-$UID"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
study="$study_root/frozen/data/reproductions/tinelli-2611-26395/standalone"
if [[ -z "${SLURM_ARRAY_TASK_ID:-}" ]]; then
    echo 'expected Slurm array task id' >&2
    exit 1
fi
exec "$interpreter" "$study/dispatch.py" work "$study_root" "$stage" "$SLURM_ARRAY_TASK_ID"
