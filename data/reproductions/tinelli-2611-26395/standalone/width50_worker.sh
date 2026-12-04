#!/bin/bash
set -euo pipefail
root="$1"
python="$2"
mode="$3"
case_id="$4"
study="$root/frozen/data/reproductions/tinelli-2611-26395"
driver="$study/standalone"
export PYTHONPATH="$root/frozen/src:$driver:$study/followup:$study"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMBA_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export NUMBA_CACHE_DIR="${SLURM_TMPDIR:-${TMPDIR:-/tmp}}/width50-numba-$UID"
lane="${SLURM_ARRAY_TASK_ID:-0}"
case "$mode" in
  qualify) exec "$python" "$driver/width50_audit.py" qualify "$root" "$case_id" ;;
  work) exec "$python" "$driver/width50.py" work "$root" "$case_id" "$lane" ;;
  audit) exec "$python" "$driver/width50_audit.py" audit "$root" "$case_id" "$lane" ;;
  *) exit 2 ;;
esac
