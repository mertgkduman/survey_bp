#!/bin/bash
set -euo pipefail

checkpoint() {
    kill -TERM "$child" 2>/dev/null || true
    wait "$child" || true
    scontrol requeue "$SLURM_JOB_ID"
    exit 0
}

export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
"$@" &
child=$!
trap checkpoint USR1
wait "$child"
