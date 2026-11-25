# Matched circuit decoder runtimes

1. Bind the final first-wave and recovery recipes for BB144 at 0.003 and BB70 at 0.002. Use frozen reference settings for PriorTilt, Relay-BP and Beam Search.
2. Time each decoder on the same 256 fresh unfiltered detector shots and 16 archived BP40 stalls per basis on an H200. Repeat on one CPU thread. Use shorter prefixes for the BB144 CPU comparison after profiling the full batch. All five arms share an allocation and identical inputs within each comparison. Retain three warm readings, candidates and work. Independently score detector validity and logical predictions outside the timed calls.
3. Compare the timing and work with the full accuracy campaigns. Identify what the circuit variants enumerate and relate them to the existing soft versus exhaustive code-capacity results.
