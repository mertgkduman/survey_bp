---
status: in_progress
---

# Workbench labels and precision

Commit `ce9ad080` adds the source-supported surface and color circuit distances, RelayBP and BeamSearch parameters, and point-specific PriorTilt phase settings. A browser test verified the visible distances, RelayBP settings and keyboard-accessible PriorTilt schedules. The workbench tests passed 69 tests and 44 subtests.

Previously audited Tinelli confirmation results narrow some Figure 3 intervals. For surface mixed BP+OSD at p=0.0005, the interval width fell from about 2.26e-4 to 3.38e-5. The separate ten-error resolution campaign 63153231 is still running and is managed by quick task 261202-jy0. Its version-specific provenance and independent audits must complete before final extension results are accepted. Some new fresh cohorts currently have wider intervals than the earlier holdout, so preserve their distinct identities and report that limitation.
