# Completed ledger archive migration

The prior raw result trees are sealed in 28 Zstandard tar shards. Each staged restoration checked the original SHA-256 file hashes and hardlinks before its verified loose files were retired. The 28 final group copies passed a second archive checksum check.

| Campaign | File paths verified | Before, allocated GiB | Group archives, allocated GiB | Allocated GiB reclaimed |
|---|---:|---:|---:|---:|
| PriorTilt Figure 1 | 982,260 | 162.67 | 78.66 | 84.01 |
| Roffe fast OSD | 217,758 | 215.27 | 174.85 | 40.42 |
| Total | 1,200,018 | 377.94 | 253.51 | 124.43 |

The apparent payload fell from 221.47 GiB to 215.48 GiB. This measures actual file lengths with hardlinks counted once and includes group archive manifests and receipts. The shared quota had about 4.18 GiB free at the start and 15.64 GiB at completion.

The archive index, read-only bundles and checksum-verifying restore helper are at `/hpc/group/pfisterlab/mg551/storage/survey-bp-cold-archives-261126`. The checkout's existing ignored `results` paths resolve to the private `/work` compatibility mirror. All 39 PriorTilt audit receipts and 218 Roffe summaries remain readable through those paths. Lab members can restore from the group archive after the scratch mirror expires.

Two large bundles used independent temporary copies on `/cwork` during transfer to stay within the group quota. The extracted mirror remains available and all 30 duplicate staging bundles were cleared after the final group checks. The Roffe external confirmation inputs are outside these archives.
