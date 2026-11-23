# Circuit aSCED tuning launch

The decoder uses the released undecomposed Stim DEMs. Its CPU path calls
the existing canonical masked min-sum segment. The H200 implementation
uses the same edge reduction order, tie rule and damping update. The plan
tests 59 recipes for each of four circuit groups. These cover affine fault
assignments, duplicate checks, XOR overcomplete checks, mixed redundancy,
and the plain BP40 control.

## Qualification

- Five regressions passed, including exhaustive checks of all fault
  vectors on a small DEM, independent affine coordinates, and the
  selected path's assignment, score and work accounting.
- Both H200 qualification arrays completed across all four groups.
  The production gate matched 96 CPU/CUDA shot-configuration pairs across
  the original and mixed working graphs. Candidate bits, outcomes, winners,
  path costs and work were equal.
- An isolated BB70 CPU pilot verified fresh Stim sampling, exact shot-cap
  stopping, independent audit of retained candidates and path ledgers, and
  the report join to PriorTilt, Relay-BP and Beam Search results.

## First coarse results

The first archived hard-syndrome slice contains BP40 nonconvergences.
The results below compare the best available aSCED screen with the plain
probe and the archived neutral reference decoders on the same shots.
Each best setting was selected on this slice. Held-out and unfiltered
results are pending.

| Circuit | X/Z shots combined | BP40 errors | Best aSCED errors | PriorTilt | Relay-BP | Beam Search |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BB144 XZ, p = 0.003 | 128 | 87 | 1 | 0 | 0 | 0 |
| BB70 XZ, p = 0.001 | 128 | 101 | 0 | 0 | 0 | 0 |
| GB102 XZ, p = 0.001 | 128 | 66 | 0 | 1 | 0 | 0 |
| BB144 XYZ, p = 0.003 | 32 | 29 | 0 | 0 | 0 | — |

The selected screen candidates used more BP edge updates than the
reference decoders on these hard shots. The BB144 XYZ leader uses 16
paths with 80 sweeps per path, 50% extra XOR checks, damping 0.35,
scaling 0.8 and offset 0.5. [Screen snapshot](coarse-snapshot.csv)

## Resources and continuation

The CPU array completed all **132 trials at 20 CPUs per task**. Its
peak allocation was 360 CPUs. At the snapshot, 61 of 104 H200 coarse
trials had produced results. The queue has no local concurrency cap.
Slurm can start more tasks as project resources free up.

The scheduled phases include 52 GPU refinement task slots, 16 GPU
held-out slots and 28 GPU confirmation jobs across the 14 physical rate
and circuit pairs. The selection and audit jobs depend on their inputs.
The fresh X and Z runs each target 20 observable errors or 100 million
shots. The collector will report logical error per syndrome cycle and BP
work against the released and local reference results.

The frozen run directory is `/work/mg551/asced-circuit-261123`.
[Slurm dispatch](dispatch.tsv) · [Queue snapshot](scheduler.psv) ·
[Method and metric details](../../../data/reproductions/circuit-asced/README.md)
