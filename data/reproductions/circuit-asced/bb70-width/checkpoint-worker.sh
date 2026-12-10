#!/usr/bin/env bash
set -euo pipefail
root="$1"
checkpoint="$2"
python="$3"
mode="$4"
shift 4

code="$checkpoint/source"
frozen="$root/frozen"
driver="$frozen/data/reproductions/circuit-asced/bb70-width"
export PYTHONPATH="$frozen/src:$driver"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
export NUMBA_CACHE_DIR="${SLURM_TMPDIR:-${TMPDIR:-/tmp}}/bb70-ten-numba-$UID-${SLURM_JOB_ID:-manual}"
mkdir -p "$NUMBA_CACHE_DIR"
(cd "$frozen" && sha256sum --quiet -c "$root/source.sha256")
cd "$code"
sha256sum --quiet -c source.sha256

case "$mode" in
  monitor) exec "$python" checkpoint.py "$root" "$checkpoint" "$@" ;;
  audit) exec "$python" bb70_audit.py audit "$root" "$1" "$SLURM_ARRAY_TASK_ID" --checkpoint "$checkpoint" ;;
  *) exit 2 ;;
esac
