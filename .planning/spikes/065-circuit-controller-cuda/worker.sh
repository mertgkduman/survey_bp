#!/bin/bash
set -eo pipefail
source /etc/profile.d/modules.sh
module load CUDA/12.8
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=4
export NUMBA_CACHE_DIR="${SLURM_TMPDIR:-/tmp}/circuit-controller-${SLURM_JOB_ID}"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD/src"
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv
taskset -pc $$
.venv/bin/python "${CONTROLLER_REPLAY_DRIVER:-$1/frozen/benchmark.py}" --output "$1/$2" --method "$SLURM_ARRAY_TASK_ID" "${@:3}"
