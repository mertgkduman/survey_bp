#!/bin/bash
set -euo pipefail
source /etc/profile.d/modules.sh
module load CUDA/12.8
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export NUMBA_NUM_THREADS="${SLURM_CPUS_PER_TASK:-4}"
export NUMBA_CACHE_DIR="${SLURM_TMPDIR:-/tmp}/asced-cuda-${SLURM_JOB_ID}"
export PYTHONDONTWRITEBYTECODE=1
baseline=/hpc/group/pfisterlab/mg551/storage/asced-2605-06547-261119
export PYTHONPATH="$baseline/frozen"
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv
.venv/bin/python "${ASCED_REPLAY_DRIVER:-.planning/spikes/064-asced-cuda/replay.py}" --baseline "$baseline" \
    --output "$1" --point "$SLURM_ARRAY_TASK_ID" "${@:2}"
