#!/usr/bin/env bash
set -euo pipefail

root=$1
mode=$2
backend=$3
if [[ $backend == cuda ]]; then
    source /etc/profile.d/modules.sh
    module load CUDA/12.8
    nvidia-smi --query-gpu=name,driver_version --format=csv
fi
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
export NUMBA_NUM_THREADS="$SLURM_CPUS_PER_TASK"
export NUMBA_CACHE_DIR="${SLURM_TMPDIR:-/tmp}/circuit-asced-${SLURM_JOB_ID}"
export PYTHONPATH="$root/frozen" PYTHONDONTWRITEBYTECODE=1
exec .venv/bin/python -u "$root/frozen/campaign.py" "$mode" "$root" \
    --backend "$backend" --index "${SLURM_ARRAY_TASK_ID:-0}"
