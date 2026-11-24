#!/usr/bin/env bash
set -euo pipefail

root=$(realpath -m "$1")
here=$(dirname "$(realpath "$0")")
cd "$(git -C "$here" rev-parse --show-toplevel)"
mkdir "$root"
mkdir "$root/frozen" "$root/logs"
cp -a src/bp_registry "$root/frozen/"
cp "$here"/{campaign.py,worker.sh} "$root/frozen/"
export PYTHONPATH="$root/frozen"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
freeze_args=()
if [[ -n ${2:-} ]]; then
    freeze_args=(--parent "$(realpath -e "$2")")
fi
read -r cpu gpu group point refine holdout < <(
    .venv/bin/python "$root/frozen/campaign.py" freeze "$root" --repo "$PWD" "${freeze_args[@]}" |
        .venv/bin/python -c 'import json,sys; d=json.load(sys.stdin); print(d["cpu"],d["cuda"],d["groups"],d["basis_points"],13*d["groups"],4*d["groups"])'
)

printf 'stage\tbackend\tjob_id\ttasks\tcpus_per_task\tgpus_per_task\tdependency\n' > "$root/dispatch.tsv"
submit() {
    local stage=$1 backend=$2 tasks=$3 time=$4 deps=$5 cpus=$6 job gpus=0
    local cmd=(--parsable --account=pfisterlab --nodes=1 --ntasks=1 --requeue
               --job-name="c-asced-$stage-$backend" --time="$time" --cpus-per-task="$cpus")
    if [[ $backend == cuda ]]; then
        cmd+=(--partition=gpu-common,scavenger-gpu,scavenger-h200 --gres=gpu:h200:1 --mem=12G)
        gpus=1
    else
        cmd+=(--partition=common,scavenger --mem=8G)
    fi
    if (( tasks > 1 )); then
        cmd+=(--array="0-$((tasks-1))" --output="$root/logs/%A_%a.log")
    else
        cmd+=(--output="$root/logs/%j.log")
    fi
    if [[ $deps != - ]]; then
        cmd+=(--dependency="$deps" --kill-on-invalid-dep=yes)
    fi
    job=$(sbatch "${cmd[@]}" "$root/frozen/worker.sh" "$root" "$stage" "$backend") || return
    job=${job%%;*}
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$stage" "$backend" "$job" "$tasks" "$cpus" "$gpus" "$deps" >> "$root/dispatch.tsv"
    printf '%s\n' "$job"
}

# Submit independent arrays without a per-array concurrency throttle.
cpu_grid=$(submit coarse cpu "$cpu" 2-00:00:00 - 20)
qualification=$(submit qualify cuda "$group" 00:45:00 - 4)
gpu_grid=$(submit coarse cuda "$gpu" 2-00:00:00 "afterok:$qualification" 4)
pick_refine=$(submit pick-refine cpu 1 02:00:00 "afterok:$cpu_grid:$gpu_grid" 1)
refined=$(submit refine cuda "$refine" 2-00:00:00 "afterok:$pick_refine" 4)
pick_holdout=$(submit pick-holdout cpu 1 02:00:00 "afterok:$refined" 1)
held_out=$(submit holdout cuda "$holdout" 2-00:00:00 "afterok:$pick_holdout" 4)
final=$(submit pick-final cpu 1 02:00:00 "afterok:$held_out" 1)
confirmation=$(submit confirm cuda "$point" 2-00:00:00 "afterok:$final" 4)
audits=$(submit audit cpu "$point" 2-00:00:00 "aftercorr:$confirmation" 4)
submit collect cpu 1 04:00:00 "afterany:$confirmation:$audits" 1
cat "$root/dispatch.tsv"
