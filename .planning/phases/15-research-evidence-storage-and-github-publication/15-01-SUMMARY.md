# Storage inventory and publication

GitHub main was verified at `3de264e5084804a2081f2b96c3205259029173af` after publishing code, six audited campaign summaries and the workbench archive links. The updated workbench loaded 462 measured curves in Chromium and linked the Roffe figure evidence to the group archive instructions. The catalog, projection and figure regression check passed 44 tests.

The current published Git tree is about 1.8 GiB of file contents, including historical tracked ledgers. A clean partial clone with sparse checkout used 280 MiB of working file contents and 77 MiB of packed objects. The test fetched an omitted audited summary on demand and compared its exact bytes with the current checkout.

The November 26 inventory measured 889.52 GiB allocated and about 443 GiB of apparent files across the old checkout. File accounting included hardlinks, prior layouts and infrastructure files. This inventory is a size baseline from before the first two campaign migrations. Archive capacity must be estimated from sealed object bytes.

| Queue | Campaign or scope | Measured state |
|---|---|---|
| Ready | PriorTilt Figure 1 and Roffe fast OSD | 28 verified archive shards, 28 original-path inventories and the original verification receipts. The 215.48 GiB payload is indexed for direct transfer from the group archive. |
| Ready | Roffe search frontier | Five verified bundles cover all 218 audited point directories and 220 campaign-level entries. The 57.24 GiB package covers 148,591 file paths. A separately restored point matched all 68 original file hashes. |
| Candidate | PriorTilt canonical BP | 28 audited points. Earlier footprint was 165.67 GiB allocated. |
| Candidate | Roffe joint runtime budget | Earlier footprint was 46.37 GiB allocated. Two existing gzip receipts already have byte-level provenance and can be used without repacking their uncompressed copies. |
| Candidate | MacKay T=100, advanced BP, and LP1054 | Each campaign requires its own frozen-source inventory and artifact checks before cutover. |

The CLI pack and restore check exercised regular files, symbolic links and hardlinks. Read-back verification rejected damaged archives and staging rejected tracked inputs. Slurm array 62791453 completed all five Roffe frontier source comparisons. Job 62794454 independently verified the largest shard through 76,781 members, and its archive SHA-256 matched the first comparison result.

The first 33 bundles total 272.72 GiB of transfer objects across the two manifests. The manifests and Globus batch lists are staged under `/work/mg551/survey-bp-evidence-publication-261127`. The first release `completed-261126-r2` has SHA-256 `ea8b9d89ed3e548086eeb2ec2b9c1da840ed9d91ffc1da4e5277f6f47cd0abf0`. The `roffe-frontier-r1` manifest has SHA-256 `b32fea52e7ebaa1b98f19125af25febffa2ccb5ebfd2d5d7d1ef80a4e84722e8`.

The remaining storage phase needs an authorized archive collection and Globus sign-in. The user is evaluating full-history public access versus DOI publication of the replay datasets and a lab archive for the full run history. Current raw sources remain available while that decision is open.
