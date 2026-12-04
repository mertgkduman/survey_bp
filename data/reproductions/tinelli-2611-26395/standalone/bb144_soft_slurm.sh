#!/bin/bash
set -euo pipefail

pilot="$1"
shift
mode="$1"
shift
# The frozen runtime file is written during capsule preparation.
source "$pilot/runtime.sh"
study="$pilot/source/bb144_soft_study.py"
launcher="$pilot/source/bb144_soft_slurm.sh"
root="$pilot/run"
export PYTHONPATH="$parent/frozen/src:$parent/frozen/data/reproductions/tinelli-2611-26395/standalone"
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1 OMP_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1

if [[ "$mode" == worker ]]; then
    exec "$python" "$study" run "$root" "$1" "$SLURM_ARRAY_TASK_ID" "${@:2}"
fi

if [[ "$mode" == collect ]]; then
    exec "$python" "$study" collect "$root" "$@"
fi

# Give shell options and script arguments their own positions when submitting.
submit_task() {
    local name="$1" mode="$2" options_count="$3" output
    shift 3
    local -a options=()
    while (( options_count > 0 )); do
        options+=("$1")
        shift
        options_count=$((options_count - 1))
    done
    output=$(sbatch --parsable --account=pfisterlab --partition=scavenger \
        --cpus-per-task=1 --mem=8G --time=02:00:00 --job-name="bb144-soft-$name" \
        --output="$pilot/logs/%x-%A_%a.log" "${options[@]}" \
        "$launcher" "$pilot" "$mode" "$@")
    printf '%s\t%s\t%s\n' "$name" "$mode" "${output%%;*}" >> "$pilot/jobs.tsv"
    printf '%s\n' "${output%%;*}"
}

if [[ "$mode" == launch ]]; then
    mkdir -p "$pilot/logs"
    if [[ -s "$pilot/jobs.tsv" ]]; then
        echo "This capsule has already recorded submitted jobs" >&2
        exit 1
    fi
    screen_size=$("$python" "$study" count "$root" screen)
    read -r selection_size first_stop first_size < <("$python" - "$root/plan.json" <<'PY'
import json
import sys
from pathlib import Path

plan = json.loads(Path(sys.argv[1]).read_text())
cases = len(plan["cases"])
stop = plan["confirmation_looks"][0]
print(cases * 4 * plan["selection_blocks"], stop, cases * 4 * stop)
PY
    )
    screen=$(submit_task screen worker 1 --array="0-$((screen_size - 1))%20" screen)
    screen_collect=$(submit_task screen-report collect 1 --dependency="afterok:$screen" screen)
    selection=$(submit_task selection worker 2 --dependency="afterok:$screen_collect" \
        --array="0-$((selection_size - 1))%20" selection)
    selection_collect=$(submit_task select-report collect 1 --dependency="afterok:$selection" selection)
    confirmation=$(submit_task confirmation worker 2 --dependency="afterok:$selection_collect" \
        --array="0-$((first_size - 1))%32" confirmation --stop "$first_stop")
    final=$(submit_task confirm-report wave 1 --dependency="afterok:$confirmation" "$first_stop" "$first_stop")
    printf 'First confirmation collector %s\n' "$final"
    exit 0
fi

if [[ "$mode" == wave ]]; then
    stop_low="$1"
    stop_high="$2"
    exec 9>"$pilot/look-$stop_low-$stop_high.lock"
    flock -x 9
    done_marker="$pilot/look-$stop_low-$stop_high.dispatched"
    if [[ -f "$done_marker" ]]; then
        exit 0
    fi
    "$python" "$study" collect "$root" confirmation --stops "$stop_low" "$stop_high"
    mapfile -t next < <("$python" - "$root/confirmation.json" <<'PY'
from pathlib import Path
import json
import sys

data = json.loads(Path(sys.argv[1]).read_text())
for case, (start, stop) in data["next"].items():
    print(case, start, stop)
PY
    )
    next_low="$stop_low"
    next_high="$stop_high"
    dependencies=()
    for entry in "${next[@]}"; do
        read -r case start stop <<< "$entry"
        if [[ "$case" == 2 ]]; then
            next_low="$stop"
        else
            next_high="$stop"
        fi
        name="extension-$case-$stop"
        previous=$(awk -v name="$name" '$1==name && $2=="worker" {print $3}' "$pilot/jobs.tsv")
        if [[ -n "$previous" ]]; then
            dependencies+=("$previous")
        else
            cells=$((4 * (stop - start)))
            dependencies+=("$(submit_task "$name" worker 1 --array="0-$((cells - 1))%24" \
                confirmation --cases "$case" --start "$start" --stop "$stop")")
        fi
    done
    if (( ${#dependencies[@]} == 0 )); then
        printf '%s\n' "Confirmation reached its final planned look for both rates" > "$pilot/FINISHED"
    else
        name="extend-report-$next_low-$next_high"
        previous=$(awk -v name="$name" '$1==name && $2=="wave" {print $3}' "$pilot/jobs.tsv")
        if [[ -z "$previous" ]]; then
            after=$(IFS=:; printf '%s' "${dependencies[*]}")
            submit_task "$name" wave 1 --dependency="afterok:$after" "$next_low" "$next_high"
        fi
    fi
    touch "$done_marker"
    exit 0
fi

echo "unknown soft-BB144 launcher mode $mode" >&2
exit 2
