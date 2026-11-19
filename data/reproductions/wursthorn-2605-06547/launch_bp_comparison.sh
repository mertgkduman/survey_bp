#!/usr/bin/env bash
set -euo pipefail

root=$(realpath -m "$1")
source_dir=$(realpath "$2")
repo=$(git rev-parse --show-toplevel)
cd "$repo"
study=data/reproductions/wursthorn-2605-06547
if [[ -e "$root/dispatch.tsv" ]]; then
    printf 'Dispatch already exists at %s\n' "$root/dispatch.tsv" >&2
    exit 1
fi
mkdir -p "$root/frozen" "$root/logs"
cp -a src/bp_registry "$root/frozen/"
cp "$study"/{bp_comparison.py,run.py,baselines.py,report.py,grid.json,bp_comparison_worker.sh} "$root/frozen/"
PYTHONPATH="$root/frozen" OPENBLAS_NUM_THREADS=1 .venv/bin/python "$root/frozen/bp_comparison.py" plan --root "$root"

common=(--parsable --account=pfisterlab --partition=common,scavenger --nodes=1 --ntasks=1
        --time=2-00:00:00 --mem=3G --requeue --output="$root/logs/%A_%a.log")
submit() {
    local name=$1 mode=$2 cpus=$3 tasks=$4
    shift 4
    local opts=()
    if [[ $tasks != '-' ]]; then opts+=(--array="$tasks"); fi
    local id
    id=$(sbatch "${common[@]}" "${opts[@]}" --job-name="asced-bp-$name" --cpus-per-task="$cpus" "$@" \
        "$root/frozen/bp_comparison_worker.sh" "$root" "$source_dir" "$mode")
    id=${id%%;*}
    printf '%s\t%s\t%s\t%s\t%s\n' "$id" "$name" "$tasks" "$cpus" "${*:--}" >> "$root/dispatch.tsv"
    printf '%s\n' "$id"
}

plain=$(submit regular point 16 0-25)
training=$(submit tune tune 20 0-5)
dependency="afterany:$plain:$training"
groups=$(OPENBLAS_NUM_THREADS=1 .venv/bin/python - "$root/plan.json" <<'PY'
import json
import sys

plan = json.load(open(sys.argv[1]))
for group, p in enumerate(plan["groups"]):
    indices = [i for i, row in enumerate(plan["points"]) if row["selection_group"] == group]
    assert indices == list(range(indices[0], indices[-1]+1))
    print(group, f'{p["code"]}-{p["bp_family"]}', f"{indices[0]}-{indices[-1]}")
PY
)
while read -r group name indices; do
    job=$(submit "$name" point 16 "$indices" --dependency="afterok:${training}_${group}" --kill-on-invalid-dep=yes)
    dependency="$dependency:$job"
done <<< "$groups"
submit collect collect 1 - --dependency="$dependency" >/dev/null
cat "$root/dispatch.tsv"
