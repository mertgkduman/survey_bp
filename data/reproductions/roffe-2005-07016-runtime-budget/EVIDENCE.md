# Audit and tuning evidence

This study contains 218 point workers, 1,464 fresh confirmation measurements and 163,668 tuning measurements. The repository includes the lossless files `verified.json.gz` and `tuning-results.csv.gz`. Their uncompressed SHA-256 hashes are in [evidence-archives.json](evidence-archives.json).

The frozen analysis reads uncompressed files. From this study directory in a working copy, materialize them before running the analysis.

```sh
gzip -dc verified.json.gz > verified.json
gzip -dc tuning-results.csv.gz > tuning-results.csv
```

The [confirmation table](iteration-results.csv) and [formatted results](RESULTS.md) cover every confirmed setting and cap. Calibration and confirmation runtime ratios can differ.

Harvard Dataverse holds the per-point event chunks under release `roffe-2005-07016-runtime-budget-harvard-r1`, campaign `roffe-2005-07016-runtime-budget`. The catalog builder uses the checked-in normalized results. [Archive access and restore instructions](../../../docs/research-evidence-storage.md)
