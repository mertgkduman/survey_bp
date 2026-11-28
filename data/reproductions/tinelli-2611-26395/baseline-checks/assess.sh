#!/bin/bash
set -euo pipefail
campaign="$1"
study="$2"
ledger="$study/frozen-assessment"
python3 "$study/assess.py" --paper "$ledger/paper-figure-3.csv" --initial "$ledger/grid-v1-audited.csv" \
  --initial-pairs "$ledger/grid-v1-paired-osd.csv" --confirmation "$campaign/grid-audited.csv" \
  --confirmation-pairs "$campaign/paired-osd.csv" --plan "$ledger/confirmation-plan.csv" --output "$campaign/source-assessment"
