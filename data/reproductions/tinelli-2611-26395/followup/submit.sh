#!/bin/bash
set -euo pipefail
root="$1"
python_exe="$2"
cd "$root"
exec 9>"$root/dispatch.lock"
flock -x 9
sha256sum --quiet -c inputs.sha256
worker="$root/frozen/data/reproductions/tinelli-2611-26395/followup/worker.sh"
touch jobs.tsv
submit() {
    local mode="$1" dependency="$2" id
    shift 2
    local options=(--parsable -A pfisterlab -p common,scavenger --chdir "$root" --time=02:00:00
                   --job-name "nbdem-$mode" --output "$root/logs/$mode-%A_%a.log")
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
train=$(submit train '' --array=0-13%14 --cpus-per-task=4 --mem=6G --requeue)
tuned=$(submit tuned "$train" --array=0-55%56 --cpus-per-task=1 --mem=4G --requeue)
audit=$(submit tuned-audit "$tuned" --cpus-per-task=1 --mem=5G)
asced=$(submit asced "$audit" --array=0-55%56 --cpus-per-task=1 --mem=4G --requeue)
asced_audit=$(submit asced-audit "$asced" --cpus-per-task=1 --mem=5G)
submit report "$asced_audit" --cpus-per-task=1 --mem=2G >/dev/null
cat jobs.tsv
