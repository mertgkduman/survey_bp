# Figure 3 baseline checks

These diagnostics use complete color-code shards from the fixed confirmation
stream. Their scope is the published flooding sum-product and order-seven
OSD procedure. No tuning or aSCED results enter the source comparison.

- The branch audit recounts both decoders' logical outcomes grouped by their
  BP convergence flags.
- The equation oracle evaluates the source variable projections directly with
  extended-precision arithmetic. It compares the final hard decisions,
  convergence, and BP+OSD correction on 64 selected discordant shots.
- The native OSD check uses the pinned LDPC C++ bridge already qualified in
  the repository. It compares complete candidate lists under the same
  posterior order and scores those candidates independently.
- The cross-list check projects the binary OSD correction into mixed-state
  coordinates using the authors' merged-part assignments. It requires the
  detector and observable signatures to agree before comparing list
  membership and joint prior costs. The 128 audited examples are the first
  32 jointly unconverged disagreements in each direction at each rate.
- The sensitivity array compares a stable log-domain parity update and the
  posterior one check update earlier on the same 393,216 audited shots.
  These are fixed interpretation checks, with the original baseline
  preserved in their comparison table.
- The source assessment follows the final independent confirmation audit.
  It uses confirmation where planned and initial production elsewhere.
  It checks all source ordinates and lists separated confidence intervals
  and paired OSD differences without pooling the two runs.

The run paths, exact code identity, and scheduler IDs are listed in
[provenance.json](provenance.json). Slurm job 62796817 writes the final
pointwise assessment under the confirmation root's source-assessment
directory.
