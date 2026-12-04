#!/bin/bash
set -euo pipefail
root="$1"
python="$2"
code="$3"
shift 3
controller="$code/bb144-32-supervisor.py"
if [[ "${1:-}" = /* ]]; then
    controller="$1"
    shift
fi
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$root/frozen/src:$code${PYTHONPATH:+:$PYTHONPATH}"
exec "$python" "$controller" "$root" "$python" "$code" "$@"
