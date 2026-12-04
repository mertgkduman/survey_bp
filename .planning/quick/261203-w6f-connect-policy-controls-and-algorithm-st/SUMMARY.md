# Hover associations for the builder algorithm

Added delegated two-way pointer highlighting between controls and their corresponding execution steps, including memory policies, controllers, decimation, MBP4 and grouped DEM aSCED. Inactive toggles explain that their step is absent; focused controls retain keyboard highlighting. Re-rendered algorithm steps and dynamically created controls are handled without changing the exported configuration.

Verified in Chromium with the release smoke test and the policy-builder browser suite, including enabled and disabled memory policies, a controller, reverse highlights, and focus behavior.
