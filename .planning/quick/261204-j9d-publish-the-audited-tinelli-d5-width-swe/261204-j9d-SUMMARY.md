# Audited Tinelli color and surface release

The public workbench now shows 80 audited measurements through K=256 for color d=5 and surface d=5. All eight widths reached at least 50 logical errors at every rate. All 320 independent audit lane hashes matched. Chromium verified the 80 points on the live GitHub Pages site and the downloaded CSV matched the catalog checksum. [GitHub release](https://github.com/mertgkduman/survey_bp/commit/841b2dd884e16de3573ae36d15d33b5652ad805f)

At the BB72 checkpoint, K=256 had 50, 33, 17 and 33 block failures at physical rates 0.0003, 0.0005, 0.001 and 0.002. The 0.0003 prefix had passed 12 of 32 audit lanes. Earlier interrupted workers left missing blocks at the two highest rates. Resuming workers now choose the earliest available block. The blocked-first and abandoned-first cases passed the focused restart check. The decoder and block seeds use the same frozen controls. [Restart fix](https://github.com/mertgkduman/survey_bp/commit/d8300d11)

Slurm job `63263117` still handles the four BB72 audits and their GitHub release. Supervisor `63247883` still handles the 50-logical-error campaign.
