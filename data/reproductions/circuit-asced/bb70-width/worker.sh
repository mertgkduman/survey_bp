#!/usr/bin/env bash
set -euo pipefail

root="$1"
python="$2"
mode="$3"
case_id="${4:-}"
driver="$root/frozen/data/reproductions/circuit-asced/bb70-width"
export PYTHONPATH="$root/frozen/src"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
export NUMBA_CACHE_DIR="${SLURM_TMPDIR:-${TMPDIR:-/tmp}}/bb70-numba-$UID-${SLURM_JOB_ID:-manual}"
mkdir -p "$NUMBA_CACHE_DIR"
cd "$root/frozen"
sha256sum --quiet -c "$root/source.sha256"

case "$mode" in
  supervise) exec "$python" "$driver/supervise.py" "$root" "$python" ;;
  qualify) exec "$python" "$driver/bb70_audit.py" qualify "$root" "$case_id" ;;
  work) exec "$python" "$driver/bb70_campaign.py" work "$root" "$case_id" ;;
  exact|audit) exec "$python" "$driver/bb70_audit.py" "$mode" "$root" "$case_id" "$SLURM_ARRAY_TASK_ID" ;;
  *) exit 2 ;;
esac
