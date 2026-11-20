#!/usr/bin/env bash
set -euo pipefail

usage="Usage: $0 NEW_RUN_ROOT BASELINE_ROOT [ACTIVE_BASELINE_COLLECTOR_JOB]"
(( $# == 2 || $# == 3 )) || { printf '%s\n' "$usage" >&2; exit 2; }
root=$(realpath -m "$1")
baseline=$(realpath -e "$2")
here=$(dirname "$(realpath "$0")")
cd "$(git -C "$here" rev-parse --show-toplevel)"

# An existing run root and dispatch record are retained on interruption.
mkdir "$root"
mkdir "$root/frozen" "$root/logs"
cp -a src/bp_registry "$root/frozen/"
cp "$here"/{asced_damping.py,asced_damping_worker.sh,run.py,report.py,grid.json} "$root/frozen/"
export PYTHONPATH="$root/frozen"
python=".venv/bin/python"
"$python" "$root/frozen/asced_damping.py" plan --root "$root" --baseline "$baseline"

printf 'stage\tcode\tjob_id\tcpus_per_task\tarray\tdependency\n' > "$root/dispatch.tsv"
worker="$root/frozen/asced_damping_worker.sh"
submit() {
    local stage=$1 code=$2 cpus=$3 time=$4 array=$5 dependency=$6 job
    local options=(--parsable --account=pfisterlab --partition=common,scavenger
                   --nodes=1 --ntasks=1 --cpus-per-task="$cpus" --mem=3G --time="$time"
                   --requeue --job-name="asced-d-$stage-$code")
    if [[ -n $array ]]; then
        options+=(--array="$array" --output="$root/logs/%A_%a.log")
    else
        options+=(--output="$root/logs/%j.log")
    fi
    if [[ -n $dependency ]]; then
        options+=(--dependency="$dependency" --kill-on-invalid-dep=yes)
    fi
    job=$(sbatch "${options[@]}" "$worker" "$root" "$baseline" "$stage" "$code") || return
    job=${job%%;*}
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$stage" "$code" "$job" "$cpus" "$array" "$dependency" >> "$root/dispatch.tsv"
    printf '%s\n' "$job"
}

confirm=()
for code in gb46 toric128 gb126; do
    screen=$(submit screen "$code" 20 2-00:00:00 0-6 '')
    shortlist=$(submit shortlist "$code" 1 02:00:00 '' "afterok:$screen")
    validate=$(submit validate "$code" 20 2-00:00:00 0-2 "afterok:$shortlist")
    select=$(submit select "$code" 1 02:00:00 '' "afterok:$validate")
    count=$("$python" -c 'import json, sys; print(len(json.load(open(sys.argv[1]))["codes"][sys.argv[2]]["points"]))' "$root/plan.json" "$code")
    point=$(submit point "$code" 20 5-00:00:00 "0-$((count-1))" "afterok:$select")
    confirm+=("$point")
done
if [[ -n ${3:-} ]]; then
    confirm+=("$3")
fi
dependencies=$(IFS=:; printf '%s' "${confirm[*]}")
submit collect all 1 12:00:00 '' "afterany:$dependencies"
cat "$root/dispatch.tsv"
