#!/bin/bash
set -euo pipefail

run_dir="$1"
repository="$2"
python="$3"
relative=data/reproductions/tinelli-2611-26395/standalone
frozen="$run_dir/frozen/$relative"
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
    "$python" - "$commit" "$expected" <<'PY'
import json
import sys
from urllib.error import URLError
from urllib.request import urlopen

from_commit, table_sha = sys.argv[1:]
url = "https://mertgkduman.github.io/survey_bp/web/research/catalog.json?width=" + from_commit
try:
    with urlopen(url, timeout=15) as response:
        catalog = json.load(response)
except (URLError, TimeoutError, ValueError):
    raise SystemExit(1)
series = [s for s in catalog["result_series"] if s["dataset_id"] == "tinelli-width50"]
dataset = next((d for d in catalog["datasets"] if d["dataset_id"] == "tinelli-width50"), {})
figure = next(f for f in catalog["paper_figures"] if f["figure_id"] == "tinelli-figure-3")
series_ok = len(series) == 24 and sum(len(s["points"]) for s in series) == 112
asset_ok = any(a.get("sha256") == table_sha for a in dataset.get("assets", []))
raise SystemExit(not (series_ok and asset_ok and "tinelli-width50" in figure.get("block_failure_datasets", [])))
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
        "$python" "$frozen/width50_publish.py" "$run_dir" "$checkout" "$frozen"
        git add -- "$relative" research/catalog/{sources,paper-figures}.json web/research/catalog.json
        git diff --cached --check
        "$python" -m unittest discover -s tests/research -p test_workbench_release.py
        "$python" tests/research/browser_release.py
        if ! git diff --cached --quiet; then
            git commit -m 'Publish the audited Tinelli width curves at 50 logical errors'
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
        expected=$(sha256sum "$run_dir/width50-audited.csv" | cut -d ' ' -f1)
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
