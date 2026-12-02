# Tinelli circuit reproduction and resolution

The retained 400-sweep final audit covers all 14 circuit and rate pairs and all eight arms. The two lowest BB72 rates required 35,185,806 and 5,378,274 paired shots. The completed result includes only the first qualifying shot prefix. [Final report](../../../data/reproductions/tinelli-2611-26395/followup/deep-400-results.md)

The workbench publication in `359d8607` displays three panels each for Figure 3, tuned BP, aSCED, and the completed 400-sweep study. It uses the larger Figure 3 confirmation where available. The catalog records wrong logical predictions separately from the plotted block failures. Tests verified the four cards preserve all 308 local rows and the 54 published reference points.

A native LDPC paired replay matched the surface binary BP discrepancy exactly on 262,144 shots. An alternate OSD posterior convention brings the two affected color intervals into overlap with the published intervals. [Resolution report](../../../data/reproductions/tinelli-2611-26395/RESOLUTION.md)

Ten-error extensions run in `/work/mg551/nbdem-resolution-261202`. Worker arrays 63153231, 63154917 and 63155519 preserve per-block receipts. The independent original cohort replay 63155470 passed for both follow-ups at all 14 rates. The provenance audit checked all four worker revisions and compared both decoder paths on 783 distinct syndromes. The pooled 100-sweep curves preserve 4,096 original shots per point and add the audited fresh shots.

The audited Figure 3 mixed BP+OSD point at BB72 0.0005 reached ten wrong logical predictions after 3,900,416 total shots. Audit plan 63155961 waits for the remaining arrays, independently checks the exact stopping blocks and schedules a workbench refresh after all audits pass. A point remains marked Sampling until its current audited count reaches ten. The run records the final deploy commit and live catalog check after publication.

The last Figure 3 mixed BP+OSD point at BB72 0.0003 reached ten logical errors on 10,688,512 shots. All 56 source and all 56 aSCED points are now audited at the requested resolution. The two lowest BB72 tuned BP cohorts continue sampling with the final audit and workbench publication queued.
