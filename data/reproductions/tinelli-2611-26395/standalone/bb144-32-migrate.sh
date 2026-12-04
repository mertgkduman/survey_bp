#!/bin/bash
set -euo pipefail
root="$1"
python="$2"
code="$3"
old_array="$4"
old_supervisor="$5"
if [[ -f "$root/cases/00/complete.json" ]]; then
    exit 0
fi
"$python" - "$root" <<'PY'
from pathlib import Path
import sys
from bb144_32_extended import verify
from bb144_mixed import read
root = Path(sys.argv[1])
pilot = read(root / "extended" / "pilot-audit.json")
if pilot["status"] != "passed" or pilot["variant_sha256"] != verify(root, 0):
    raise ValueError("the migrated production worker lacks an independently checked pilot")
PY
"$code/bb144-32-supervisor.sh" "$root" "$python" "$code"
scancel --state=PENDING "$old_supervisor"
scancel "$old_array"
