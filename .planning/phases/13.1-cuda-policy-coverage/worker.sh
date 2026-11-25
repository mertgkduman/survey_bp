#!/bin/bash
set -eo pipefail
source /etc/profile.d/modules.sh
module load CUDA/12.8
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=4
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD/src"
export NUMBA_CACHE_DIR="${SLURM_TMPDIR:-/tmp}/gpu-policy-${SLURM_JOB_ID}"
nvidia-smi --query-gpu=name,driver_version --format=csv
taskset -pc $$
.venv/bin/python "$1/benchmark.py" "$1" "$SLURM_ARRAY_TASK_ID"
