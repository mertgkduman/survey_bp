#!/bin/bash
set -euo pipefail
root="$1"
python_exe="$2"
cd "$root"
exec 9>"$root/dispatch.lock"
flock -x 9
sha256sum --quiet -c inputs.sha256
worker="$root/frozen/data/reproductions/tinelli-2611-26395/followup/deep_worker.sh"
touch jobs.tsv
submit() {
    local mode="$1" hours="$2" dependency="$3" cpus="$4" memory="$5" id
    shift 5
    local options=(--parsable -A pfisterlab -p common,scavenger --chdir "$root" --time="$hours"
                   --job-name "nbdem-deep-$mode" --output "$root/logs/$mode-%A_%a.log"
                   --cpus-per-task="$cpus" --mem="$memory" --requeue)
    id=$(awk -v mode="$mode" '$1==mode {print $2}' jobs.tsv)
    if [ -z "$id" ]; then
        if [ -n "$dependency" ]; then
            options+=("--dependency=afterok:$dependency")
        fi
        id=$(sbatch "${options[@]}" "$@" "$worker" "$root" "$mode" "$python_exe")
        id=$(cut -d';' -f1 <<< "$id")
        printf '%s\t%s\n' "$mode" "$id" >> jobs.tsv
    fi
    printf '%s\n' "$id"
}
slots=$(wc -l < slots.tsv)
workers=$(submit run 2-00:00:00 '' 1 3G --array="0-$((slots - 1))%$slots")
audit=$(submit audit 2-00:00:00 "$workers" 12 6G --array=0-13)
submit report 00:30:00 "$audit" 1 3G >/dev/null
cat jobs.tsv
