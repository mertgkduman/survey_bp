#!/bin/bash
set -euo pipefail
root="$1"
py="$2"
study="$root/frozen/data/reproductions/tinelli-2611-26395/followup"
export PYTHONPATH="$root/frozen/src" PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export NUMBA_CACHE_DIR="${SLURM_TMPDIR:-${TMPDIR:-/tmp}}/nbdem-resolution-$UID"
mode="${3:-plan}"
case "$mode" in
    slice)
        read -r stage point first stop < <(sed -n "$((SLURM_ARRAY_TASK_ID + 1))p" "$root/audit-slices.tsv")
        exec "$py" "$study/resolution.py" slice "$root" "$stage" "$point" --first "$first" --stop "$stop"
        ;;
    merge)
        while read -r stage point _; do
            "$py" "$study/resolution.py" merge "$root" "$stage" "$point"
        done < "$root/audit.tsv"
        mkdir -p "$root/final/followup"
        cp "$study"/{tuned,asced}-audit.csv "$root/final/followup/"
        exec "$py" "$study/resolution_results.py" "$root" "$root/final"
        ;;
    plan) ;;
    *) exit 2 ;;
esac
"$py" - "$root" <<'PY'
import json,sys
from pathlib import Path
root=Path(sys.argv[1])
with (root/'audit-slices.tsv').open('w') as f:
 for row in (root/'audit.tsv').read_text().splitlines():
  stage, case, *_ = row.split()
  point, = root.glob(f'{int(case):02d}-*')
  end = json.loads((point/stage/'complete.json').read_text())['blocks']
  for lo in range(0,end,256):
   print(stage,case,lo,min(lo+256,end),sep='\t',file=f)
PY
task_count=$(wc -l < "$root/audit-slices.tsv")
audit_ids=()
for ((offset=0; offset<task_count; offset+=1000)); do
    limit=$((offset+999))
    if ((limit >= task_count)); then limit=$((task_count-1)); fi
    id=$(sbatch --parsable -A pfisterlab -p common,scavenger --array="$offset-$limit%36" \
      --cpus-per-task=1 --mem=3G --time=02:00:00 --job-name=nbdem-resolution-slice \
      --output="$root/logs/slice-%a.log" "$study/resolution-finish.sh" "$root" "$py" slice)
    audit_ids+=("${id%%;*}")
done
printf -v deps ':%s' "${audit_ids[@]}"
report=$(sbatch --parsable -A pfisterlab -p common,scavenger --dependency="afterok${deps}" \
    --cpus-per-task=1 --mem=3G --time=00:45:00 --job-name=nbdem-resolution-report \
    --output="$root/logs/final.log" "$study/resolution-finish.sh" "$root" "$py" merge)
printf 'slice-audits\t%s\nfinal-report\t%s\n' "${audit_ids[*]}" "$report" >> "$root/jobs.tsv"
