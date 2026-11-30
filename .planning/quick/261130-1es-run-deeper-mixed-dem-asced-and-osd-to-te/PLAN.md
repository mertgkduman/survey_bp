# Compare deep mixed DEM BP and aSCED to an observable-error target

- Bind the 14 source circuits, frozen tuned controls, and four decoder families
  to a distinct Stim stream. Give each family a 400-sweep aggregate ceiling
  with one BP path, two 200-sweep affine paths, or four 100-sweep affine paths.
- Record the plain result and a matched OSD-CS7 fallback. Invoke OSD once on
  the original detector problem if the decoder admits no path, using the
  terminal posterior of assignment zero for aSCED.
- Stop each point at the first common paired prefix with at least 10 wrong
  logical observations in every arm. Count wrong observations independently
  of convergence and retain their intersection, original detector mismatches,
  and controller nonconvergence. Report anytime uncertainty and executed work.
- Qualify the runner and independent ledger audit on all three circuit
  families. Dispatch resumable Slurm workers and audit all final prefixes.
