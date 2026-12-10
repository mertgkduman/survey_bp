---
status: in-progress
---

# BB70 ten-error K=256 checkpoint controller

The reader registers the first shared physical-shot prefix with ten logical errors in both K=256 arms, keeping all eight widths of each DEM on that prefix. It imports the original frozen decoder and uses the existing independent scorer and exact-stratum receipts. The same production draws and final 50-error stopping rules remain in place.

A stopping fixture reached the target inside a partly retained block, with smaller widths below ten errors. The reducer verified the prefix, recorded both K=256 counts, and produced checkpoint output in a separate directory. The live monitor at `/work/mg551/bb70-width-261210/ten-k256` uses a hashed copy of the checkpoint code from commit `c245dff1`.

The checkpoint controller is active in tmux session `bb70-ten-k256-261210`. Its first live read found Z memory at physical noise 0.001 with ten full-width binary errors and six mixed-alphabet errors. Audits will be dispatched as both models meet the target.

[Experiment protocol](../../../data/reproductions/circuit-asced/bb70-width/README.md#ten-error-checkpoints-at-k256)
