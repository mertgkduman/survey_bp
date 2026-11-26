---
status: complete
---

# All-zero matched-K paper grid

Completed and audited all 28 rate points with exactly ten logical failures each. The all-zero overcomplete settings used 64 distinct GB46 graphs and 256 each for Toric128 and GB126. The H200 run retained 7,412,280 physical-error samples. The lowest-rate Toric128 point required 6,887,067 shots.

The independent audit checked each sample stream, original detector and logical scoring, selected zero-affine checks, and the earliest prefix ending at the tenth failure. GPU pruning matched full scans on calibration inputs. The paired CPU smoke test matched the full 140-shot GB46 endpoint.

[Results and reproducibility](../../../data/reproductions/wursthorn-2605-06547/ALL-ZERO.md)
