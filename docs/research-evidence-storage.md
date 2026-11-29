# Research evidence storage

GitHub carries the decoder code, registered inputs, audited tables, provenance receipts and the HTML workbench. Detailed event ledgers, shared shot samples and restart checkpoints belong in versioned archive bundles. Keep active preparations and requested restores in scratch while they are in use. Once a result is published, observers can read its summary at the GitHub commit without downloading a ledger.

## Archive destination

The project-wide deposit is staged in the Harvard Dataverse draft with DOI `10.7910/DVN/PORHKZ`. The deposit preserves original evidence bytes, including exploratory runs and tuning records. Larger bundles are split into parts of at most 2.4 GB. The release's transport index lists each part in order with its file ID, byte length and SHA-256. The original release manifest records the archive's SHA-256 and restore root. [Harvard Dataverse draft](https://dataverse.harvard.edu/dataset.xhtml?persistentId=doi:10.7910/DVN/PORHKZ&version=DRAFT)

Duke Data Attic is available for lab storage. Duke documents a 2 TB faculty allocation and a 500 GB PhD allocation, with a faculty data steward for student-created attics. A lab-owned collection gives the project continuity and sufficient headroom. Data Attic does not provide backups. The Duke Research Data Repository offers DOI deposits with a no-cost limit of 300 GB per deposit. Larger submissions require consultation. [Data Attic](https://rescomp.pages.oit.duke.edu/rthelp/about/storage/dataattic/) · [Research Data Repository policy](https://research.repository.duke.edu/pages/?ln=en&page=policies)

Use the public deposit for the exact code revision, noise and circuit specifications, seeds, audited summaries, archived checksums and the detailed records needed to replay published figures. The lab archive can also retain exploratory runs and checkpoints. A public Globus download depends on the collection's sharing and HTTPS settings. Verify that access independently before listing it in a paper. [Duke Data Attic sharing](https://rescomp.pages.oit.duke.edu/rthelp/services/storage/dataattic/basics/) · [Globus HTTPS access](https://docs.globus.org/globus-connect-server/v5/https-access-collections/)

Harvard Dataverse documents free support up to 1 TB for non-Harvard researchers and a standard 2.5 GB limit for each deposited file. [Harvard Dataverse for researchers](https://support.dataverse.harvard.edu/researchers) · [Large data support](https://support.dataverse.harvard.edu/large-data-support)

## Prepare a release

Use Python 3.11 or newer, GNU tar and Zstandard. Run from a DCC compute allocation, using an absolute staging path outside the checkout. Select a completed campaign or immutable subtree. Name each release for the campaign and revision. Use separate releases for independently restorable subtrees of large campaigns.

```bash
stage="/work/$USER/survey-bp-evidence"
mkdir -p "$stage"
python scripts/evidence_storage.py inventory "$PWD" data/reproductions/example/results
python scripts/evidence_storage.py pack "$PWD" "$stage/example-r1" \
  --release example-r1 --campaign example data/reproductions/example/results
```

The inventory shows file lengths and allocated space separately and counts hardlinked payload once. The packer compares the archive with the original files and seals its SHA-256 manifest. The original files remain in place. Keep each `manifest.json` with the archive and record its SHA-256 next to the GitHub summary revision. `local-sources.json` is a machine-local transfer map.

Combine independently sealed shards with distinct release IDs for a single campaign transfer. The combined manifest refers to the original bundles in place.

```bash
python scripts/evidence_storage.py combine "$stage/campaign-r1" --release campaign-r1 \
  "$stage/campaign-shard-01/manifest.json" "$stage/campaign-shard-02/manifest.json"
```

The existing PriorTilt Figure 1 and Roffe fast OSD archives already have full restore receipts. Their bundles, per-file manifests and original audit receipts can be indexed in place.

```bash
python scripts/evidence_storage.py adopt-cold \
  /hpc/group/pfisterlab/mg551/storage/survey-bp-cold-archives-261126 \
  "$stage/completed-261126-r2" --release completed-261126-r2
```

## Fetch from Harvard Dataverse

Open the dataset and download the transport index for the release from its `evidence` folder. The downloader fetches files by Dataverse file ID, reassembles the original objects, and checks both the part and whole-object SHA-256. To fetch selected objects, repeat `--object` with their original paths from the index. To read from the draft, pass `--token-file` with a private Dataverse credential file. Published public files can be fetched without credentials.

```bash
release="completed-261126-r2"
objects="/work/$USER/survey-bp-readback/$release"
python scripts/evidence_dataverse.py "$release-transport.json" "$objects"
python scripts/evidence_storage.py verify "$objects/manifest.json" "$objects"
python scripts/evidence_storage.py restore "$objects/manifest.json" "$objects" \
  priortilt-2611-13373 "/work/$USER/survey-bp-readback/restored-priortilt"
```

## Transfer over Globus

Use the authorized source and destination collection IDs. The DCC collection uses Duke authentication, and the destination must allow the project's users to write and read. Supply the same versioned destination prefix for upload and download. [DCC Globus access](https://oit-rc.pages.oit.duke.edu/rcsupportdocs/storage/globus/) · [Globus CLI transfer](https://docs.globus.org/cli/reference/transfer/)

Install the CLI in a separate environment if the cluster has no `globus` command.

```bash
python -m venv "$stage/globus-env"
"$stage/globus-env/bin/python" -m pip install globus-cli
export PATH="$stage/globus-env/bin:$PATH"
```

```bash
globus login
release="$stage/completed-261126-r2"
archive_path="/survey-bp/evidence/completed-261126-r2"
python scripts/evidence_storage.py batch upload "$release/manifest.json" "$archive_path" \
  > "$release/upload.batch"
globus transfer "$dcc_collection" "$archive_collection" --batch "$release/upload.batch" \
  --verify-checksum --sync-level checksum --fail-on-quota-errors
```

Record the task ID and wait for completion. Use the original local manifest as the trust anchor for a read-back. The read-back directory may be deleted after verification.

```bash
globus task wait "$upload_task_id"
readback="$stage/readback-completed-261126-r2"
python scripts/evidence_storage.py batch download "$release/manifest.json" "$archive_path" \
  --destination "$readback" > "$release/download.batch"
globus transfer "$archive_collection" "$dcc_collection" --batch "$release/download.batch" \
  --verify-checksum --sync-level checksum --fail-on-quota-errors
globus task wait "$download_task_id"
python scripts/evidence_storage.py verify "$release/manifest.json" "$readback"
python scripts/evidence_storage.py restore "$release/manifest.json" "$readback" \
  priortilt-2611-13373 "$stage/restored-priortilt"
```

Record the verified collection and prefix, manifest SHA-256, GitHub summary commit and download task ID together. Before retiring a loose source, confirm that no job is writing there, compare the frozen source and archive coverage, and check that the corresponding summary is published. The verified manifests for the two earlier archives describe their original paths and hardlinks.

## Working checkout

A fresh sparse partial clone can keep code on disk while avoiding published result payloads and older ledger blobs. Use it as the prep checkout once the bulk sources have passed archive verification. The current Git history includes some historical ledgers. Their commits continue to preserve them and are fetched on demand.

```bash
git clone --filter=blob:none --no-checkout \
  git@github.com:mertgkduman/survey_bp.git survey-bp-prep
git -C survey-bp-prep sparse-checkout set --no-cone --stdin <<'PATTERNS'
/*
!/data/results/
!/data/reproductions/**/results/
!/data/reproductions/**/RESULTS.md
!/data/reproductions/**/comparison.csv
!/data/reproductions/**/results-table.csv
!/data/reproductions/**/verified.json
!/data/reproductions/**/verified.json.gz
!/web/research/
PATTERNS
git -C survey-bp-prep checkout main
```

Inspect a published file on GitHub or use `git show origin/main:path/to/summary.csv` from the prep checkout. Git may cache the fetched blob. To read a pinned text summary without adding a local Git object, open its GitHub raw URL. For HTML viewing, fetch the published `web/research` tree and its registered inputs, or use a full checkout of the published revision. Review and commit newly audited summaries explicitly. Keep temporary experiment output under ignored campaign output paths or external scratch.
