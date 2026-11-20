#!/bin/bash
set -euo pipefail

run_root="$1"
frozen="$run_root/$2"
groups="$run_root/$3"
shift 3
export ASCED_REPLAY_DRIVER="$frozen/replay.py"
group=$(sed -n "$((SLURM_ARRAY_TASK_ID + 1))p" "$groups")
test -n "$group"
echo "aSCED point group: $group"
for point in $group; do
    printf -v receipt '%03d.json' "$point"
    if [[ ! -s "$run_root/points/$receipt" ]]; then
        SLURM_ARRAY_TASK_ID="$point" bash "$frozen/worker.sh" "$run_root/points" "$@"
    fi
done
