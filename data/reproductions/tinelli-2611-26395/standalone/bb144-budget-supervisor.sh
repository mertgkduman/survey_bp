#!/bin/bash
set -euo pipefail
root="$1"
python="$2"
code="$3"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
exec "$python" "$code/bb144-budget-supervisor.py" "$root" "$python" "$code" "${4:-0}"
