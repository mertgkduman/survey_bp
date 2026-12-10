#!/usr/bin/env bash
set -euo pipefail

study=data/reproductions/tinelli-2611-26395
driver="$study/standalone/bb72_dem_replay.py"
if [[ "${1:-}" == worker ]]; then
  root="$2"
  python="$3"
  mode="$4"
  source_dir="${BB72_DEM_SOURCE:-$root/frozen}"
  source_manifest="${BB72_DEM_SOURCE_SHA:-$root/source.sha256}"
  export PYTHONPATH="$source_dir/src"
  export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
  export PYTHONDONTWRITEBYTECODE=1
  export NUMBA_CACHE_DIR="${SLURM_TMPDIR:-${TMPDIR:-/tmp}}/bb72-dem-numba-$UID-${SLURM_JOB_ID:-manual}"
  mkdir -p "$NUMBA_CACHE_DIR"
  cd "$source_dir"
  sha256sum --quiet -c "$source_manifest"
  case "$mode" in
    supervise) exec "$python" "$driver" "$mode" "$root" "$python" ;;
    prepare|work) exec "$python" "$driver" "$mode" "$root" "$5" ;;
    exact|audit) exec "$python" "$driver" "$mode" "$root" "$5" "$SLURM_ARRAY_TASK_ID" ;;
    *) exit 2 ;;
  esac
fi

if [[ $# -ne 3 ]]; then
  printf 'Usage: %s NEW_ABSOLUTE_RUN_DIRECTORY AUDITED_WIDTH50_DIRECTORY ABSOLUTE_PYTHON\n' "$0" >&2
  exit 2
fi
root="$1"
reference="$2"
python="$3"
[[ "$root" = /* && "$reference" = /* && "$python" = /* && -x "$python" ]]
repo=$(git rev-parse --show-toplevel)
commit=$(git -C "$repo" rev-parse HEAD)
mkdir "$root"
mkdir -p "$root/frozen" "$root/logs" "$root/bin"
mapfile -t inputs < <(git -C "$repo" ls-tree -r --name-only "$commit" "$study" |
  rg '\.(py|cc)$|/bb72_dem_replay\.sh$')
git -C "$repo" archive "$commit" src data/reproductions/circuit-asced/bb70-width "${inputs[@]}" |
  tar -xf - -C "$root/frozen"
cp "$reference/bin/likelihood-432.so" "$root/bin/likelihood.so"
"$python" - "$root" "$reference" "$commit" <<'PY'
import json
from pathlib import Path
import sys

root, reference, commit = sys.argv[1:]
Path(root, "run.json").write_text(json.dumps({"reference": str(Path(reference).resolve(strict=True)),
                                            "commit": commit}) + "\n")
PY
(
  cd "$root/frozen"
  rg --files --hidden -0 | sort -z | xargs -0 sha256sum > "$root/source.sha256"
)
job=$(sbatch --parsable --account=pfisterlab --partition=common,scavenger --cpus-per-task=1 \
  --mem=4G --time=7-00:00:00 --job-name=bb72-dem-supervisor --output="$root/logs/supervisor-%j.log" \
  "$root/frozen/$study/standalone/bb72_dem_replay.sh" worker "$root" "$python" supervise)
printf '%s\n' "$job" > "$root/supervisor-job.txt"
printf 'BB72 paired DEM campaign at %s, Slurm supervisor %s\n' "$root" "$job"
