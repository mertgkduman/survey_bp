# Access the archived evidence and reproduce a study

Harvard Dataverse holds 29 archive releases with 322 files totaling 396.1 GB. This repository contains their pinned catalog, simulation code, configurations and audited summaries. [Harvard Dataverse dataset](https://dataverse.harvard.edu/dataset.xhtml?persistentId=doi:10.7910/DVN/PORHKZ&version=DRAFT)

## Fetch and restore from Harvard Dataverse

The deposit is a **private draft**. Access requires a Dataverse account with permission to read the draft and a private API token. Set `token` to a mode-600 file
containing only that token. Never put it in the checkout or a command argument.
Once published, omit `--token-file` if the files are public.

The [checked-in catalog](evidence/harvard-release-catalog.json) covers all 29
releases and is pinned by the downloader to SHA-256
`402a6cca3ed79b465d3cbbe5d3b44dd2d256bf2ea4064c83b4a6ddc360d10b01`;
the identical deposited catalog is Dataverse file **14497277**. It records the
summary revision `0221ba3afd7035e8e50ab041b9b4d7df30d02ce7`, index IDs, index
hashes and original manifest hashes. The [download receipts](evidence/harvard-readback.jsonl) record the file ID, size, SHA-256 and verification time for every deposited file. The downloader fetches the selected index
by ID, checks it against this pin, checks each part and assembled object, and
checks the manifest against the catalog. It works in a clean full checkout;
Python 3.11+, GNU tar and `zstd` are needed for restore. Choose scratch with
space for both compressed objects and extracted files.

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

This example's campaign ID equals its release ID; **other releases can have
different campaign IDs**. Inspect `manifest.json` after fetching it to see the
`archives` entries, their `campaign`, `object`, and `restore_root`. An existing
transport index can still be supplied as `python scripts/evidence_dataverse.py
INDEX DESTINATION`; that legacy path trusts the supplied index. Repeated
`--object PATH` fetches only named original objects; an existing object is
rechecked before reuse. Full `verify` requires every manifest object. `restore`
checks each selected archive against the manifest and writes a fresh directory;
it does not validate each extracted file against the original inventory.

To inspect a release before downloading potentially hundreds of gigabytes:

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
python scripts/evidence_dataverse.py --release "$release" "$objects" \
  --object manifest.json --token-file "$token"
python scripts/evidence_dataverse.py --release "$release" "$objects" --campaign "$campaign" --token-file "$token"
python scripts/evidence_storage.py restore "$objects/manifest.json" "$objects" \
  "$campaign" "/work/$USER/survey-bp-readback/restored-$campaign"
```

`completed-261126-r2` is an adopted cold archive: its 12 PriorTilt and 16
Roffe bundles have paths **relative to** `data/reproductions/<campaign>/results`,
so the restore tool places them there. The `manifests/*.jsonl`, `receipts/*`,
`archive-index.json`, and `migration-receipt.json` preserve the earlier
per-file checks and can be fetched separately using `--object`. The
`roffe-frontier-r1` release is a combined release with metadata and four toric
shards; inspect its manifest for campaign names. The Tinelli grid additionally
contains `members.jsonl`, and the supplemental release has `source-paths.txt`;
fetch these when inspecting their original inventories. Ordinary single-bundle
releases use `repository` as restore root. Some are mixed inventories rather
than one scientific experiment, so inspect their manifest and archive listing
before choosing code to run. Historical archive paths in older study READMEs
may name cluster storage; use the catalog above for remote access.

## Reproduce a simulation

The catalog provides the exact release names. These families map to the tracked
study directories below, where README files describe the scientific scope,
frozen configuration, execution, audits and limitations. Restoring records
does not execute or resume a simulation. Check dependencies, compute budgets,
seeds and any cluster-specific paths before running a command.

| Release family | Code, configurations and audited results |
| --- | --- |
| `tinelli-2611-26395-*`, `tinelli-diagnostic-history-*` | [Tinelli](../data/reproductions/tinelli-2611-26395/README.md): `run.py`, `qualification-grid.json`, `confirmation.py`, `followup/` and `report.py` |
| `asced-*` | [Circuit aSCED](../data/reproductions/circuit-asced/README.md): `campaign.py`, `soft_circuit_study.py`, `affine_weight_study.py` and the `*-config.json` inputs |
| `priortilt-2611-13373-*` | [PriorTilt](../data/reproductions/priortilt-2611-13373/README.md), [canonical BP](../data/reproductions/priortilt-2611-13373-bp/README.md), [XYZ](../data/reproductions/priortilt-2611-13373-xyz/README.md) and [advanced tuning](../data/reproductions/priortilt-2611-13373-advanced-tuning/README.md) contain `run.py`, plans and worker scripts |
| `roffe-2005-07016-*`, `roffe-frontier-r1` | [Roffe search](../data/reproductions/roffe-2005-07016-search/README.md), [frontier](../data/reproductions/roffe-2005-07016-search-frontier/README.md), [damping](../data/reproductions/roffe-2005-07016-damping/README.md), [runtime budgets](../data/reproductions/roffe-2005-07016-runtime-budget/README.md) and [fast OSD](../data/reproductions/roffe-2005-07016-osd-fast/README.md) |
| `mackay-0304161-*` | [MacKay inferred budget](../data/reproductions/mackay-0304161-inferred-budget/README.md), [paper rates](../data/reproductions/mackay-0304161-paper-rates/README.md), and [damping T100](../data/reproductions/mackay-0304161-damping-t100/README.md): study `run.py` and plan/design JSON |
| `yao-2312-10950-*` | [Yao non-OSD](../data/reproductions/yao-2312-10950-non-osd/README.md), [BPGD completion](../data/reproductions/yao-2312-10950-bpgd-completion/README.md), and [BP4 tuning](../data/reproductions/yao-2312-10950-bp4-tuning-p006/README.md) |
| `panteleev-2012-04068-*`, `lp1054-relay-gamma80-60-*` | [Lifted product](../data/reproductions/panteleev-2012-04068-lifted-product/README.md) and [Relay gamma](../data/reproductions/lp1054-relay-gamma80-60/README.md) |
| `paper-policy-companions-*` | [Paper policy companions](../data/reproductions/paper-policy-companions/README.md), with `campaign.py` and design/engine scripts |
| `phase4-memory-relay-*` | [Memory policy guide](phase4-memory-relay.md) and Phase 4 planning records under `.planning/phases/04-memory-policies-and-relay-bp/` |
| `completed-261126-r2` | PriorTilt and Roffe fast OSD results described above; [PriorTilt](../data/reproductions/priortilt-2611-13373/README.md), [Roffe fast OSD](../data/reproductions/roffe-2005-07016-osd-fast/README.md) |
| `additional-completed-data-*`, `supplemental-study-artifacts-*` | Mixed material: inspect the manifest, restored paths and, for the latter, `source-paths.txt`; map each path to its adjacent tracked README and code |

### Run a study driver

The [Roffe runtime-budget evidence note](../data/reproductions/roffe-2005-07016-runtime-budget/EVIDENCE.md) shows how to reconstruct its two uncompressed analysis inputs from the smaller checked-in copies.

The Roffe frontier study uses training selections from its parent study. Restore campaign `roffe-2005-07016-search` from release `roffe-2005-07016-search-harvard-r1` and place the results at their original paths in a disposable checkout. The frontier driver's `--freeze` option prepares the campaign plan and `--test-only` checks its Slurm submission. The same study README documents the full simulation and its audit. [Simulation environment](../README.md#installation) · [Roffe frontier run instructions](../data/reproductions/roffe-2005-07016-search-frontier/README.md)
