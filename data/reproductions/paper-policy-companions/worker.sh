#!/bin/bash
set -eo pipefail
root="$1"
lane="$2"
if [ "$lane" = gpu ] || [ "$lane" = probe-gpu ]; then
    source /etc/profile.d/modules.sh
    module load CUDA/12.8
    nvidia-smi --query-gpu=name,driver_version --format=csv
fi
export PYTHONPATH="$root/frozen/src"
export PAPER_COMPANION_REPO="$PWD"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1
export NUMBA_CACHE_DIR="${SLURM_TMPDIR:-/tmp}/paper-policy-${SLURM_JOB_ID:-$$}"
mkdir -p "$NUMBA_CACHE_DIR"
taskset -pc $$
if [ "$lane" = collect ]; then
    exec .venv/bin/python "$root/frozen/campaign.py" collect --root "$root"
elif [[ "$lane" == probe-* ]]; then
    exec .venv/bin/python "$root/frozen/campaign.py" probe --root "$root" --lane "${lane#probe-}" --case "$3" --policy "$4"
fi
exec .venv/bin/python "$root/frozen/campaign.py" run --root "$root" --lane "$lane" --index "$SLURM_ARRAY_TASK_ID"
