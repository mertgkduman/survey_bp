#!/bin/bash
set -euo pipefail
root="$1"
frozen="$root/frozen"
export PYTHONPATH="$frozen/src:$frozen/data/reproductions/tinelli-2611-26395"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
exec /hpc/group/pfisterlab/mg551/storage/survey_bp/.venv/bin/python "$root/assess-order.py" "$root"
