#!/bin/bash
set -euo pipefail

run_dir="$1"
repository="$2"
python="$3"
relative=data/reproductions/tinelli-2611-26395/standalone
frozen="$run_dir/frozen/$relative"
release="${4:-logical}"
assemble_options=()
case "$release" in
    logical) table=width50-audited.csv; message='Publish the audited Tinelli width curves at 50 logical errors' ;;
    block)
        assemble_options+=(--block)
        table=bb72-block50.csv
        message='Publish all four BB72 K=256 points at 50 block failures'
        ;;
    *) exit 2 ;;
esac
remote_url=$(git -C "$repository" remote get-url --push origin)
if [[ "$remote_url" != git@github.com:mertgkduman/survey_bp.git ]]; then
    printf '%s\n' 'The Figure 3 release must use the survey_bp GitHub repository.' >&2
    exit 2
fi

main_tip() {
    git -C "$repository" ls-remote --exit-code "$remote_url" refs/heads/main | cut -f1
}

verify_pages() {
    local commit="$1" expected="$2"
    "$python" - "$commit" "$expected" "$release" <<'PY'
import json
import sys
from urllib.error import URLError
from urllib.request import urlopen

from_commit, table_sha, mode = sys.argv[1:]
url = "https://mertgkduman.github.io/survey_bp/web/research/catalog.json?width=" + from_commit
try:
    with urlopen(url, timeout=15) as response:
        catalog = json.load(response)
except (URLError, TimeoutError, ValueError):
    raise SystemExit(1)
figure = next(f for f in catalog["paper_figures"] if f["figure_id"] == "tinelli-figure-3")
dataset = "tinelli-width50" if mode == "logical" else "tinelli-bb72-block50"
visible = {rule["dataset_id"] for rule in figure["guest_rules"]}
if mode == "block" and "tinelli-width50" in visible:
    key_points = [p for series in catalog["result_series"] if series["dataset_id"] == "tinelli-width50"
                  and series["code_id"] == "tinelli-bb72-memory-z" and series["source_decoder_id"] == "k256"
                  for p in series["points"]]
    raise SystemExit(not (len(key_points) == 4 and all(p["failures"] >= 50 for p in key_points)))
series = [s for s in catalog["result_series"] if s["dataset_id"] == dataset]
record = next((d for d in catalog["datasets"] if d["dataset_id"] == dataset), {})
points = [p for s in series for p in s["points"]]
series_ok = (len(series), len(points)) == ((24, 112) if mode == "logical" else (1, 4))
asset_ok = any(a.get("sha256") == table_sha for a in record.get("assets", []))
raise SystemExit(not (series_ok and asset_ok and dataset in visible and all(p["failures"] >= 50 for p in points)))
PY
}

for attempt in 1 2 3; do
    if ! base=$(main_tip) || ! git -C "$repository" fetch --no-write-fetch-head origin "$base"; then
        sleep 15
        continue
    fi
    checkout=$(mktemp -d "$run_dir/release-XXXXXXXX")
    git -C "$repository" worktree add --quiet --detach "$checkout" "$base"
    (
        cd "$checkout"
        export PYTHONPATH="$checkout/src"
        "$python" "$frozen/width50_publish.py" "$run_dir" "$checkout" "$frozen" "${assemble_options[@]}"
        git add -- "$relative" research/catalog/{sources,paper-figures}.json web/research/catalog.json
        git diff --cached --check
        "$python" -m unittest discover -s tests/research -p test_workbench_release.py
        "$python" tests/research/browser_release.py
        if ! git diff --cached --quiet; then
            git commit -m "$message"
        fi
    )
    commit=$(git -C "$checkout" rev-parse HEAD)
    if git -C "$checkout" push "$remote_url" HEAD:refs/heads/main; then
        tip=$(main_tip)
        if [[ "$tip" != "$commit" ]]; then
            git -C "$checkout" fetch --no-write-fetch-head origin "$tip"
            git -C "$checkout" merge-base --is-ancestor "$commit" "$tip"
        fi
        printf '{"status":"pushed","commit":"%s"}\n' "$commit" > "$run_dir/width50-publication.tmp"
        mv "$run_dir/width50-publication.tmp" "$run_dir/width50-publication.json"
        expected=$(sha256sum "$run_dir/$table" | cut -d ' ' -f1)
        for check in $(seq 1 40); do
            if verify_pages "$commit" "$expected"; then
                printf '{"status":"verified_live","commit":"%s"}\n' "$commit" > "$run_dir/width50-publication.tmp"
                mv "$run_dir/width50-publication.tmp" "$run_dir/width50-publication.json"
                exit 0
            fi
            sleep 25
        done
        printf '%s\n' 'GitHub accepted the commit but Pages did not serve it during verification.' >&2
        exit 1
    fi
    sleep 15
done

exit 1
