#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 2 ]]; then
  printf 'Usage: %s NEW_ABSOLUTE_RUN_DIRECTORY ABSOLUTE_PYTHON\n' "$0" >&2
  exit 2
fi
root="$1"
python="$2"
[[ "$root" = /* && "$python" = /* && -x "$python" ]]
repo=$(git rev-parse --show-toplevel)
commit=$(git -C "$repo" rev-parse HEAD)
study=data/reproductions/circuit-asced/bb70-width
references=data/reproductions/priortilt-2611-13373
mapfile -t circuits < <(git -C "$repo" ls-tree -r --name-only "$commit" "$references/circuits" |
  rg 'BB\[\[70,6,9\]\].*syndrome_rounds=9.stim$')
[[ "${#circuits[@]}" -eq 8 ]]
mkdir "$root"
mkdir -p "$root/frozen" "$root/logs"
git -C "$repo" archive "$commit" src "$study" data/reproductions/tinelli-2611-26395 \
  "$references/comparison.csv" "${circuits[@]}" | tar -xf - -C "$root/frozen"
printf '%s\n' "$commit" > "$root/source-commit.txt"
export PYTHONPATH="$root/frozen/src"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export PYTHONDONTWRITEBYTECODE=1 NUMBA_CACHE_DIR="$root/numba"
(
  cd "$root/frozen"
  rg --files --hidden -0 | sort -z | xargs -0 sha256sum > "$root/source.sha256"
  "$python" "$study/bb70_campaign.py" init "$root" "$root/frozen"
  "$python" "$study/supervise.py" "$root" "$python" --dispatch-only
)
supervisor=$(sbatch --parsable --account=pfisterlab --partition=common,scavenger --cpus-per-task=1 \
  --mem=4G --time=7-00:00:00 --job-name=bb70-width-supervise \
  --output="$root/logs/supervisor-%j.log" "$root/frozen/$study/worker.sh" "$root" "$python" supervise)
printf '%s\n' "$supervisor" > "$root/supervisor-job.txt"
printf 'BB70 campaign %s, Slurm supervisor %s\n' "$root" "$supervisor"
