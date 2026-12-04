#!/bin/bash
set -euo pipefail
root="$1"
python="$2"
driver="$3"
lane="$SLURM_ARRAY_TASK_ID"
lanes=380
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
child=
checkpoint() {
    if [[ -n "$child" ]]; then
        kill -TERM "$child" 2>/dev/null || true
        wait "$child" || true
    fi
    scontrol requeue "${SLURM_ARRAY_JOB_ID}_${SLURM_ARRAY_TASK_ID}"
    exit 0
}
trap checkpoint USR1
for step in 0 1 2 3 4; do
    case_id=$(( (lane + step) % 5 ))
    "$python" "$driver" "$root" worker "$case_id" "$lane" "$lanes" &
    child=$!
    wait "$child"
    child=
done
