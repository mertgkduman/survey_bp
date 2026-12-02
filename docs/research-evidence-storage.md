# Access the archived evidence and reproduce a study

Harvard Dataverse holds 29 archive releases with 322 files totaling 396.1 GB. This repository contains their pinned catalog, simulation code, configurations and audited summaries. [Harvard Dataverse dataset](https://dataverse.harvard.edu/dataset.xhtml?persistentId=doi:10.7910/DVN/PORHKZ&version=DRAFT)

## Fetch and restore from Harvard Dataverse

The deposit is a **private draft**. Sign in with a Harvard Dataverse account that has access to the draft. For the commands below, store that account’s API token in a file readable only by you (mode 600) and set `token` to its path. The examples use `~/.config/survey-bp/harvard-dataverse.token`. Once the files are public, the same commands can run without `--token-file`.

The downloader verifies the release index, each downloaded part, the reassembled archive and its manifest against a pinned catalog. The catalog is also available as Dataverse file **14497277**. It identifies the Git revision for the audited summaries, `0221ba3afd7035e8e50ab041b9b4d7df30d02ce7`. A separate receipt records the ID, size, SHA-256 and verification time of each deposited file. [Release catalog](evidence/harvard-release-catalog.json) · [Download receipts](evidence/harvard-readback.jsonl)

To restore the Tinelli follow-up in a clean checkout, use Python 3.11+, GNU tar and `zstd`. Choose a scratch directory with room for both the compressed and extracted files.

```sh
python scripts/evidence_dataverse.py --list-releases
token="$HOME/.config/survey-bp/harvard-dataverse.token"
release=tinelli-2611-26395-followup-261129
objects="/work/$USER/survey-bp-readback/$release"
restore="/work/$USER/survey-bp-readback/restored-$release"
mkdir -p "$(dirname "$restore")"
python scripts/evidence_dataverse.py --release "$release" "$objects" --token-file "$token"
python scripts/evidence_storage.py verify "$objects/manifest.json" "$objects"
python scripts/evidence_storage.py restore "$objects/manifest.json" "$objects" "$release" "$restore"
```

This example uses the same ID for its release and campaign. **Other releases can contain several campaign IDs.** Inspect `manifest.json` after fetching it to see the
`archives` entries, their `campaign`, `object`, and `restore_root`. An existing
transport index can still be supplied as `python scripts/evidence_dataverse.py
INDEX DESTINATION`. This form trusts the supplied index. Repeat `--object PATH` to fetch named objects. The downloader rechecks existing objects before reusing them. Full `verify` requires every manifest object. The `restore` command checks each selected archive's checksum and extracts it into a fresh directory. The per-file inventories are available for a separate member-level audit.

To inspect a release first, fetch only its manifest.

```sh
python scripts/evidence_dataverse.py --release "$release" "$objects" \
  --object manifest.json --token-file "$token"
python -m json.tool "$objects/manifest.json"
```

For a single campaign in a combined release, use `--campaign` to fetch its manifest and every shard required for restore. Inventories and original audit receipts can be downloaded separately by object name.

```sh
campaign=priortilt-2611-13373
release=completed-261126-r2
objects="/work/$USER/survey-bp-readback/$release"
python scripts/evidence_dataverse.py --release "$release" "$objects" --campaign "$campaign" --token-file "$token"
python scripts/evidence_storage.py restore "$objects/manifest.json" "$objects" \
  "$campaign" "/work/$USER/survey-bp-readback/restored-$campaign"
```

`completed-261126-r2` contains 12 PriorTilt and 16
Roffe bundles. Their paths are **relative to** `data/reproductions/<campaign>/results`,
so the restore tool places them there. The `manifests/*.jsonl`, `receipts/*`,
`archive-index.json`, and `migration-receipt.json` preserve the earlier
per-file checks and can be fetched separately using `--object`. The
`roffe-frontier-r1` release is a combined release with metadata and four toric
shards. Its manifest lists the campaign names. The Tinelli grid additionally
contains `members.jsonl`, and the supplemental release has `source-paths.txt`. Fetch these when inspecting their original inventories.

Ordinary single-bundle
releases use `repository` as the restore root. For the circuit aSCED, paper-policy companion and Tinelli diagnostic releases, the stored paths start at the original scratch campaign directories. Restore these into a fresh scratch directory and supply the restored path to the study driver. The additional and supplemental releases contain records from multiple studies.

For releases ending in `-harvard-r1`, the campaign ID is the release name without that suffix. The campaign ID for `tinelli-2611-26395-grid-v1` is `tinelli-2611-26395`. The frozen study READMEs describe the original on-cluster runs. Their completed raw outputs now live in the draft. [PriorTilt archive note](../data/reproductions/priortilt-2611-13373/ARCHIVE.md) · [Roffe fast OSD archive note](../data/reproductions/roffe-2005-07016-osd-fast/ARCHIVE.md)

## Reproduce a simulation

The catalog provides the exact release names. These families map to the tracked
study directories below. Each study README describes its scientific scope, configuration, commands and audits. Check its dependencies, compute budget, seeds and cluster paths before starting a run. Exact historical run plans and small inputs used by later stages are indexed by release and original path. [Historical simulation inputs](evidence/historical-plans/README.md)

| Release family | Code, configurations and audited results |
| --- | --- |
| `tinelli-2611-26395-*`, `tinelli-diagnostic-history-*` | [Tinelli grid](../data/reproductions/tinelli-2611-26395/README.md) and [follow-up](../data/reproductions/tinelli-2611-26395/followup/README.md) cover `run.py`, `qualification-grid.json`, `confirmation.py`, `followup/` and `report.py` |
| `asced-*` | [Circuit aSCED](../data/reproductions/circuit-asced/README.md) and [affine-weight study](../data/reproductions/circuit-asced/affine-weight-study/README.md) cover `campaign.py`, `soft_circuit_study.py`, `affine_weight_study.py` and the `*-config.json` inputs |
| `priortilt-2611-13373-*` | [PriorTilt](../data/reproductions/priortilt-2611-13373/README.md), [canonical BP](../data/reproductions/priortilt-2611-13373-bp/README.md), [XYZ](../data/reproductions/priortilt-2611-13373-xyz/README.md) and [advanced tuning](../data/reproductions/priortilt-2611-13373-advanced-tuning/README.md) contain `run.py`, plans and worker scripts |
| `roffe-2005-07016-*`, `roffe-frontier-r1` | [Roffe search](../data/reproductions/roffe-2005-07016-search/README.md), [frontier](../data/reproductions/roffe-2005-07016-search-frontier/README.md), [damping](../data/reproductions/roffe-2005-07016-damping/README.md), [runtime budgets](../data/reproductions/roffe-2005-07016-runtime-budget/README.md) and [fast OSD](../data/reproductions/roffe-2005-07016-osd-fast/README.md) |
| `mackay-0304161-*` | [MacKay inferred budget](../data/reproductions/mackay-0304161-inferred-budget/README.md), [paper rates](../data/reproductions/mackay-0304161-paper-rates/README.md), and [damping T100](../data/reproductions/mackay-0304161-damping-t100/README.md) include study `run.py` and plan/design JSON |
| `yao-2312-10950-*` | [Yao non-OSD](../data/reproductions/yao-2312-10950-non-osd/README.md), [BPGD completion](../data/reproductions/yao-2312-10950-bpgd-completion/README.md), and [BP4 tuning](../data/reproductions/yao-2312-10950-bp4-tuning-p006/README.md) |
| `panteleev-2012-04068-*`, `lp1054-relay-gamma80-60-*` | [Lifted product](../data/reproductions/panteleev-2012-04068-lifted-product/README.md) and [Relay gamma](../data/reproductions/lp1054-relay-gamma80-60/README.md) |
| `paper-policy-companions-*` | [Paper policy companions](../data/reproductions/paper-policy-companions/README.md), with `campaign.py` and design/engine scripts |
| `phase4-memory-relay-*` | [Memory policy guide](phase4-memory-relay.md) and Phase 4 planning records under `.planning/phases/04-memory-policies-and-relay-bp/` |
| `completed-261126-r2` | PriorTilt and Roffe fast OSD results documented in [PriorTilt](../data/reproductions/priortilt-2611-13373/README.md), [Roffe fast OSD](../data/reproductions/roffe-2005-07016-osd-fast/README.md) |
| `additional-completed-data-*`, `supplemental-study-artifacts-*` | Inspect the manifest, restored paths and, for the latter, `source-paths.txt`. Map each path to its adjacent tracked README and code |

### Re-run an audit that reads intermediate files

A fresh checkout provides the audited comparison tables and frozen simulation settings. The Roffe search and runtime-budget collectors also read the generated records for each training trial. Restore `roffe-2005-07016-search-harvard-r1` or `roffe-2005-07016-runtime-budget-harvard-r1` into a scratch copy of the study layout before running the corresponding full audit. The LP1054 Relay and Panteleev lifted-product studies likewise keep their trial records in the releases listed above. The study links give each driver's expected paths. [Roffe search](../data/reproductions/roffe-2005-07016-search/README.md) · [Roffe runtime budget](../data/reproductions/roffe-2005-07016-runtime-budget/README.md)

### Check the restored Tinelli shots

After the Tinelli follow-up restore above, run the study's audit in the installed simulation environment. It writes its audit table into the scratch copy. Case 0 regenerates 4,096 BB72 shots at physical error rate 0.0003 and checks each saved decoder result against the circuit.

```sh
results="$restore/data/reproductions/tinelli-2611-26395/followup/results"
PYTHONPATH=src OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 .venv/bin/python \
  data/reproductions/tinelli-2611-26395/followup/audit.py tuned --root "$results" --cases 0
```

The archived case reproduces 50 failures for each of the two source BP configurations, 3 for tuned BP and 0 for each of the three OSD configurations. In the tracked table, select the six BB72 rows at 0.0003 for comparison. [Audited Tinelli table](../data/reproductions/tinelli-2611-26395/followup/tuned-audit.csv)

### Run a study driver

The [Roffe runtime-budget evidence note](../data/reproductions/roffe-2005-07016-runtime-budget/EVIDENCE.md) shows how to reconstruct its two uncompressed analysis inputs from the smaller checked-in copies.

The Roffe frontier study uses training selections from its parent study. Restore campaign `roffe-2005-07016-search` from release `roffe-2005-07016-search-harvard-r1` and place the results at their original paths in a disposable checkout. The frontier driver's `--freeze` option prepares the campaign plan and `--test-only` checks its Slurm submission. The same study README documents the full simulation and its audit. [Simulation environment](../README.md#installation) · [Roffe frontier run instructions](../data/reproductions/roffe-2005-07016-search-frontier/README.md)
