# Research workbench release

Commit `2a042e8f` adds 11 campaign studies and 527 summary rows. The data compiler reads tracked source tables and publishes their SHA-256 checksums, reports, counts and stopping rules. The 400-sweep mixed-DEM campaign is explicitly interim. Single-rate confirmations appear as tables and comparable multi-rate series have plots.

The public interface loads measured data when Results or Builder is opened. Campaigns, policies and the main catalog have retry controls. Build output is staged, concurrent writers share a lock, identical files retain their timestamps, and ordinary replacement failures roll back. GitHub issue forms accept study proposals and checksum-bound builder requests.

The research suite, browser request and curve regressions, mobile project-prefix check, and compiler rollback and no-op checks passed locally. The browser request test exercises a draft without submitting an issue. The release workflow repeats the source-table comparison, local-asset checks, JavaScript syntax validation and mobile Chromium smoke test on GitHub.
