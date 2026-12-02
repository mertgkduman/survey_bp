---
phase: 15
plan: 02
status: complete
completed: 2026-12-02
---

# Harvard Dataverse transfer and local cleanup

The project keeps its simulation code, configurations, audited summaries and access instructions in Git. The 29 archived releases are available on demand from Harvard Dataverse. The deposit is a private draft and requires an account with draft access. [Recovery and simulation guide](../../../docs/research-evidence-storage.md) · [Harvard Dataverse draft](https://dataverse.harvard.edu/dataset.xhtml?persistentId=doi:10.7910/DVN/PORHKZ&version=DRAFT)

## Deposit and recovery checks

All 322 deposited files have full-download SHA-256 receipts covering 396,104,669,855 bytes. The live draft listing matched their IDs, names and sizes. Each of the 29 transport indexes and original archive manifests matched the pinned catalog. A fresh authenticated download and restore of the Tinelli follow-up yielded 4,312 files. The existing audit regenerated 4,096 BB72 shots from the restored Tinelli evidence and reproduced the tracked table for all six arms across 14 count, work and timing fields. A fresh sparse checkout listed all releases and retained the two frozen cold-campaign READMEs with matching hashes. [File receipts](../../../docs/evidence/harvard-readback.jsonl) · [Storage checks](15-02-storage.json)

The catalog pins the published summary revision `0221ba3afd7035e8e50ab041b9b4d7df30d02ce7`. Study drivers exist there for 27 releases. Two releases collect material from several studies. The checkout also keeps 53 small historical plans, selections and qualification records, verified against the corresponding archive members. The three-qubit development fixture produced two final shots and passed preflight, reconciliation and stored-run verification. The archive-access and workbench regression suite passed 77 tests and 48 subtests when the inputs were committed. After the final bulk removal the same test selection passed 78 tests and 45 subtests on the updated checkout. The scientific check used the archived Tinelli case and the development fixture. [Historical inputs](../../../docs/evidence/historical-plans/README.md)

## Local removal

| Verified scope | Count | Storage accounted for |
| --- | ---: | ---: |
| Sealed copies, duplicated inventories, alternative PriorTilt shards, readback and compression trials, and the earlier PriorTilt/Roffe scratch mirrors | 1,239,409 paths | 701,471,688,192 bytes in measured allocated file blocks |
| Loose campaign paths across 32 source archive objects, including the supplementary checks | 11,574,311 confirmed unique paths | 201,199,429,534 logical bytes |

The allocated-file measurements across these scopes total at least 728,707,137,024 bytes. This includes separate block measurements for archived training trial metadata, empty lock files and compiled caches in the loose-file row. Directory removals are accounted for separately.

The two rows use different size measures. The allocation figure counts last links or complete hardlink groups. The loose-file total counts original paths and can count several hardlinks to the same data. The source journal lists 2,583 unconfirmed source paths absent on resumption. The separate BP lock receipt records 115 additional absent locks after an interrupted transaction. These unconfirmed removals are excluded from the confirmed total. The last physical check found zero remaining matching raw files of at least 1 MiB in the audited source sets. [Source accounting and exceptions](15-02-sources.json) · [Cold mirror checks](15-02-cold.json)

The former group archive now contains about 1.2 MiB of access and migration records. All 95 sealed object and restore-copy paths and all 17 alternate PriorTilt bundles were checked for absence. Active research, scientific inputs, audited summaries and historical files distributed through Git remain local. At the final measurement the working checkout used 10.7 GB, including its Git database, local environment and other work in progress. All 2,202 catalog evidence paths checked in the four training studies still resolved. After producing the portable receipts, 47 temporary comparison databases were removed.
