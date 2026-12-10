#!/usr/bin/env bash
set -euo pipefail

run_root=$1
interpreter=$2
stage=$3
task_file=$4
array_override=$5
log_label=$6
shift 6
study="$run_root/frozen/data/reproductions/tinelli-2611-26395/damping"

if [[ -n "$array_override" ]]; then
  array_range=$array_override
else
  count=$(wc -l < "$task_file")
  if (( count == 0 )); then
    echo "No $stage refinement tasks met the screening criterion."
    exit 0
  fi
  array_range="0-$((count - 1))%384"
fi
job=$(sbatch --parsable --account=pfisterlab --qos=normal \
  --partition=common,scavenger --job-name="tin-sp-$log_label" --array="$array_range" \
  --cpus-per-task=1 --mem=2G --time=00:25:00 --requeue \
  --output="$run_root/logs/%x-%A_%a.log" --error="$run_root/logs/%x-%A_%a.log" \
  "$study/worker.sh" "$run_root" "$interpreter" "$stage" "$task_file" "$@")
printf '%s\t%s\n' "$log_label" "$job" | tee -a "$run_root/jobs.tsv"
