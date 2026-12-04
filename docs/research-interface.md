# Research interface v2 and experiment packages

The v2 workbench in [`web/research/`](../web/research/index.html) views measured
results, compares code/circuit and decoder selections, and exports new experiments.
The workbench displays paper figures using static HTML, CSS and JavaScript. Catalog inspection, plots, CSV
downloads, and ZIP preparation happen in the browser. New simulations execute
locally after download.

## V2 workflow

The public workbench is served at `/web/research/`.
The sidebar opens on Getting started, followed by Available experiment results,
Experiment builder, version notes, and Policies. Getting started is usable before
the measured-results catalog loads. Opening Results or Builder loads the catalog.

**Campaign studies** in Results presents audited follow-ups from compact source
tables. Select a study to see its metric, stopping rule, measurements and report.
Share the address of the selected study or download its table as CSV. Multi-rate
comparisons have plots when the source defines compatible series. Single-rate
confirmations remain accessible as tables. Each interim study identifies the
snapshot it reports. The paper figure and custom plot controls remain available
on the same Results page.

Results use **Code/circuit** and **Decoder** selectors. Each saved decoder ID
includes its original experiment context; selecting only an algorithm name would
not identify prior, cap, precision, or sampling cohort. Add plot creates independent
selections, curves, tables, CSV exports, and configuration receipts. The measured
series use local experiment results. Selected paper figures also show the
paper's values as reference stars. After retirement, measurement validity and
evidence projection, a displayed curve must have measurements at **two or more
distinct error rates**. Repeated cohorts at the same rate count as one rate;
valid zero-failure upper bounds count as measurements. Circuit setting indices
and decoder-prior sweeps alone do not establish an error-rate curve. Incompatible
channels, kernels, sampling roles and evaluators remain separate.

This single active view supplies plots, curve selectors, availability, tables,
exports and saved decoder choices. Codes and registered circuits without a
remaining curve are absent from public selectors, including the builder.
Custom parity-check matrices and custom Stim inputs remain available, even
when the active result view is empty. Refreshes reconcile removed selections
and clear stale registered-input bytes. New-experiment BP/Q-BP baseline presets
remain available; they do not claim measured performance.

Click a paper title above the results to open its separately named figures
(for example, Yao Figs. 2–8 or Roffe Fig. 3). **Custom plots** restores your
independent plot selections. Each figure has **Paper reproductions** and
**Additional curves** checkboxes below its curve list. Reproduction curves
start on and additional comparisons start off. Each checkbox switches its
whole group; a partly selected group shows a mixed state. Individual curve
controls still work, and ranges, tables and exports follow visible curves.

Stars mark paper-reported points and use the color of the paired local curve.
They appear on failure-rate plots and follow the curve visibility controls and
axis scaling. Hover or focus a star to read its source metric and ordinate.
Yao and PriorTilt points come from the authors' numerical data. Roffe and
MacKay points are approximate vector-figure extractions. The MacKay markers
show classical block error for the length-274 Construction U code paired
with the local comparison using the inferred iteration cap.

The catalog build reads the archived source files and records their checksums.
Matches are scoped to the figure, code, channel and eligible local decoder
arm. Settings downloads include the plotted references under
`paper_references`. Result tables and CSV exports use local measurements.

Figure membership and reproduction settings are declared in
`research/catalog/paper-figures.json`, indexed by `sources.json`. Rules name
retained dataset and decoder-arm identities, with source-figure scope where
needed; titles alone never establish a reproduction. The same eligibility
projection runs separately on each scoped group, so an unrelated imported
point cannot make a reproduction qualify. New imported comparisons remain
additional unless explicitly reviewed into the registry. Settings downloads
include the paper, figure, caveat and scoped original evidence.

“Paper reproductions” identifies runs of the plotted decoder configurations,
with canonical numerical adaptations still stated in each figure note. It does
not imply bitwise author identity. MacKay's unstated iteration cap and different
source metric prevent an exact configuration claim; its local curves remain
additional. The original lifted-product paper supplies Example 4 but no LER
figure, so that view is labelled as a controlled comparison rather than given
an invented figure number. Groups with no qualified reproduction are disabled;
the additional curves can still be selected.

Importance estimates keep their declared
estimator and raw proposal-count semantics. Work/runtime units are not silently
normalized across incompatible methods or machines.

Decoder and saved-specification names show recorded parameters, for example
`Q-BP, SP, d = 0.1, T = 1000`. Q-BP is the four-Pauli kernel historically
named BP4 in implementation identities; Q-BPGD adds guided decimation to this
kernel. Display names do not rename saved implementation identifiers. Parameter
keys explain coefficients, priors, numerical resolution, and controller budgets.

Use **Add a decoder / curve** to add curves. Focusing lists curves that are not
already displayed on that plot. Hidden curves can be restored through the picker
or Show curves. When all are displayed, the picker explains that no choices remain.
Typing filters by the beginning of the name. Arrow keys and Enter select, and
Escape dismisses. The builder offers the same interaction as **Search for a
decoder**, including undamped BP and Q-BP baselines. Click a plotted curve or
use its keyboard control to hide it; Show curves restores it. Hover/focus its
name for a faint preview. Only visible curves enter tables, details, CSV exports,
and configuration receipts.

Depolarizing physical probability is always `p`, with X, Y, Z each `p/3`.
Pure depolarizing plots retain this axis. Mixed X-only/depolarizing plots use
`p_bit_flip = 2 p_depolarizing / 3`: only depolarizing x coordinates change;
X-only coordinates and all retained observations stay unchanged. This matches
component flip probabilities without identifying the two noise channels.
Zero-failure points appear as unconnected upper confidence bounds with error
bars to zero (below the logarithmic plot). No rate is invented for an unavailable
confidence bound.

A curve is a view of evidence, not a new experiment identity. Exact reused
cohorts count once. Independent fixed-IID seed cohorts may pool only when the
recorded estimator, code, channel, decoder settings, evaluator, and numerical
identity agree. Unknown overlap, adaptive/importance samples, and tuning/pilot
versus confirmation roles remain distinct evidence. Run details and receipts
retain original members, seeds, specifications, and evidence paths.

The active interface excludes retired globally clipped code-capacity float64 v1
curves and superseded Q8 Q-BP state-clipping curves. Historical run identities are retained. Corrected scalar-edge Q8 min-sum, binary OMS,
study-specific caps, and the pinned circuit adapter retain their execution
support. The three retained circuit CPU profiles each measure only p=0.005,
so they are hidden under the multi-rate display rule. They remain local
mechanism/performance evidence in the retained catalog, with no paper-curve
reproduction claim. The internal three-qubit fixture is excluded from public
choices, including when an imported catalog references its registered aliases.

The builder composes supported numerical policies with guided decimation.
Q-BPGD uses the actual persistent-message kernel between rounds; SP/MS,
damping, precision, and coefficient settings are explicit canonical adaptations.
Compatibility validation rejects unsupported families and frozen historical
combinations. Other qualified study interventions keep their registered workflows.
An expandable kernel guide shows update equations, damping location, numerical
safeguards, correction decisions, and the selected resolution. BP and Q-BP
baseline presets use undamped float64 v2 sum-product with T = 100.

Selecting a code loads its exact matrix representation. Registered matrices
are read-only; selecting Custom retains a copy that can be edited as a new input.
Circuit selection loads its Stim input. A circuit rate sweep declares a source
noise probability and replaces matching noisy-gate probability arguments only,
including measurement error probabilities and nested REPEAT bodies. Coordinates,
targets, and nonmatching probability values are unchanged. The package includes
one Stim input per rate; Python repeats semantic Stim and DEM validation before
sampling. Custom circuits must declare the source noise value explicitly.

Sampling limits are **per rate point**. Choose uniform budgets or complete
`sampling.per_point` objects with nullable `shots`, `stop_failures`,
`stop_type_i`, and `stop_type_ii`. Empty fields mean no limit; every point needs
at least one enabled condition. `sampling.stop_mode = "any"` stops at the first
limit reached. With `"all"`, shots is a target, and execution may continue beyond
it until every enabled target is met. Failure-only sampling has no implicit shot
cap. The interface exports `budgets.max_shots = null`; numeric total ceilings
remain supported for historical specifications.

For code capacity, Type I is syndrome-inconsistent correction; Type II is a
syndrome-consistent logical failure. Stabilizer-equivalent corrections succeed.
For circuits these targets partition **observable failures**: Type I has no
detector fit; Type II has detector fit. Detector nonconvergence alone remains a
separate count and does not become an observable failure. Adaptive sampling
records denominators and stopping reasons but reports no fixed-N confidence
interval (`unavailable_optional_stopping`). Old specifications keep their
first-target stopping behavior and remain importable.

### Request experiment results

For a new study idea, describe the scientific question and supply a configuration
or describe the code, decoder and rates. Include any stopping target or requested
metrics. The public issue provides a thread for feasibility review, scheduling
updates and a link to the resulting evidence. Submitting an issue requires a
GitHub account. [Request an experiment](https://github.com/mertgkduman/survey_bp/issues/new?template=experiment-request.yml)

After **Validate configuration** succeeds, **Request experiment results** becomes
available beside **Download experiment package**. For small configurations,
**Open request on GitHub** prefills the issue with the complete specification and
its SHA-256 checksum. Review the draft and select **Submit new issue**. For a
configuration too long for a URL, the workbench supplies a copyable block to paste
in the form. A configuration that exceeds the issue body limit can be attached
as JSON. The requester signs into GitHub with their own account.

Terminal users can open the same public issue queue with the GitHub CLI.
This example points to an exact revision and sets a bounded CPU budget.

```sh
gh auth login
gh issue create -R mertgkduman/survey_bp \
  --title "[Example experiment] BB72 at two noise rates" \
  --body "Please run research/examples/code-capacity.json at commit 02314291f04f1b3db23ba7ca2ed96e7d4cec88aa. Report convergence and logical failures for eight shots per rate, seed 7."
```

Any builder edit, reset, input refresh or failed validation invalidates the
prepared request. Preparing a request does not submit a job or create results.

### Upload results

A completed portable run emits derived `catalog-entry.json` alongside its
manifest-bound evidence. Browser import reconstructs catalog records from the
bound files and ignores the derived entry, so edits to that convenience JSON
cannot change a displayed result. In Getting started, select these output files together:

- `result-manifest.json` (`catalog-entry.json` is optional and ignored);
- `requested-spec.json`, `effective-spec.json`, `run-manifest.json`, `status.json`;
- `events.jsonl`, `summary.json`, and `summary.csv`.

The browser verifies hashes and summary/ledger counts before adding a local
catalog overlay. The same eligibility projection runs after import and reload:
a one-rate result is retained but does not add a curve or public input choice.
Entries survive reload in browser storage. A naked catalog
entry, partial run, modified bytes, or conflicting identity is rejected. Browser
uploads are limited to 100 MB and browser-storage quota; use the CLI for larger
runs. Browser-local import does not write to the repository or a remote server.

For persistent repository registration:

```bash
# Run in the installed repository environment; supply the existing result folder.
bp-registry-research import-results /path/to/experiment/results
bp-registry-research build
```

This validates the completed output, writes a normalized JSON under
`research/imported/`, and registers its path in `research/catalog/sources.json`.
Raw data remains in the original output folder with hashes and storage instructions.
Review/commit the new index and generated catalog to share it; raw ledgers are
never presented as Git downloads merely because they exist locally.

Policies are defined in `research/catalog/policies.json`; equations are rendered
with vendored KaTeX and do not require a CDN. Named recent methods include primary
paper links and explicit builder/study/circuit qualification. The version notes
describe paper overlays, local result imports, campaign views and supported kernels.

## Open a local preview

From the repository root:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[performance,circuit,analysis]'
.venv/bin/python -m bp_registry.research.cli serve --port 8765
```

Open **http://127.0.0.1:8765/web/research/**. The command rebuilds the static
catalog before serving. The generated catalog deliberately preserves all
retained evidence; `ResearchCurves.active` applies v2 display eligibility after
browser overlays merge. Rebuilding preserves the source records.
`--no-build` serves the checked-in snapshot. The preview
serves tracked repository assets and the interface; it disables directory
listings and private configuration paths. When running on a remote HPC host,
forward port 8765 over the SSH connection to open it on your computer.

The installed command is `bp-registry-research`. The interface can also be
hosted as static files at its repository-relative location, with its referenced
repository assets. No server API, CDN, account integration, or deployment is
required. Serve it over HTTP; browser file-URL restrictions can prevent JSON
loading when double-clicking `index.html`.

## Browse a registered result

Select a paper or local study, then an experiment, dataset, code, and decoder.
In v2, the initial result is the local A5 vanilla Q-BP v2 curve. V1 retains the paper/experiment/dataset browsing path described below. Select a decoder to see
its frozen file and arm-specific effective settings. **Export exact
specification** downloads that source file byte for byte, including its original
JSON/TOML format. **Download effective configuration receipt** additionally binds the selected arm and any runner overrides to the source checksum; a shared source file alone may describe several arms. Configuration receipts, analysis scripts, summaries, and raw
ledgers are linked when registered and actually accessible.

The presentation parameter study is an unpublished local study. External
papers have separate records. Their registered scope distinguishes measured
adaptations, source transcriptions, and mapped/blocked work. A result directory
or matching numerical point does not confer source-faithful status.

Tables preserve sample counts, Type I/II outcomes where available, uncertainty,
work units, and timing boundaries. Type I is an inconsistent syndrome; Type II
is a consistent syndrome with a nontrivial logical residual. Exact and
stabilizer-equivalent recoveries succeed. Circuit results instead concern
observable prediction errors. Weighted importance estimates retain their
estimator, raw proposal counts, weighted uncertainty, and denominator semantics;
their rate is not reconstructed by dividing raw failures by raw draws.

Source curves are dashed. A triangle denotes a bound; it is not plotted as an
observed nonzero rate. Unknown source denominators and unavailable uncertainty
remain missing. Work plots require a common work unit. Timing values keep their
reported scope; they do not establish an across-machine speed comparison.

## Create a new experiment

The decoder builder shows an algorithm derived from the current experiment
configuration. Hovering or focusing a control highlights its associated steps.
Hovering a step highlights the associated controls. The builder labels the
decimation budget “BP iterations per round,” following Yao et al. A flooding
iteration is one full check update followed by one full variable update.
Existing experiment specifications use `sweeps_per_round` for binary BPGD and
`iterations_per_round` for Q-BPGD. [Yao et al., Algorithms 1 and 3](https://arxiv.org/abs/2312.10950v2)

The visual builder exposes compiled plain binary CSS BP, joint Pauli Q-BP, and
the existing v2 Q-BPGD path, with explicit physical probabilities, decoder prior,
sampling seed, rate sweep, and computational caps. Selecting a frozen
specification creates a **new** request with a parent reference; its historical
result remains attached to the original experiment. Unsupported study-specific
procedures keep their original entry points instead of being substituted by a
plain decoder.

The compiled custom route supports flooding, sum-product/min-sum, the actual
float64 v1/v2 profiles, and supported numerical overlays. Overlays reuse
`BpFloodingPolicy` and `ResolutionPolicy`: float16/32/64, signed fixed
8/16/32-bit resolution, rounding scope, scale, old-message damping weight,
normalized/offset min-sum coefficients, hard decisions, and explicit coefficient
rounding. They model values at declared boundaries with float64 intermediates;
they do not promise bit-packed storage or native low-precision arithmetic.
The implicit Q-BP min-sum policy is recorded when selected. Q-BPGD supports
its persistent v2 path and compatible SP/MS numerical overlays. The shared
contract rejects unsupported schedules and policies.

Physical depolarizing noise samples I/X/Y/Z with probabilities
`(1-p,p/3,p/3,p/3)`. Binary decoders use separate `2*p0/3` component priors;
BP4 uses the joint depolarizing prior specified by `p0`. For X-only sampling,
binary uses Bernoulli `p0`; BP4's explicit depolarizing decoder prior remains a
separate inference choice. Following the same scalar p does not make those
different prior models equivalent. Explicit physical Pauli probability tables
are available through custom JSON. Decoder priors and physical sampling are
recorded separately.

`sampling.shots` applies to each point; the optional `sampling.per_point` objects
override its uniform limits. Legacy numeric `budgets.max_shots` bounds the total,
while new UI exports leave it null. Binary iteration caps apply to each X/Z
component and reported sweeps are summed. Q-BP counts joint sweeps. Q-BPGD
rounds times sweeps per round must fit the total sweep cap. Stim skipped prefix
samples consume a declared legacy circuit ceiling. Start with small budgets
for validation. The retained study-specific campaign runners remain the route
for their prespecified large campaigns.

## Custom CSS input

Choose **Custom CSS matrices** and supply this JSON format (also usable in a
complete custom experiment):

```json
{
  "hx": [[1, 1, 0]],
  "hz": [[0, 0, 1]],
  "lx": [[1, 0, 0]],
  "lz": [[1, 1, 0]]
}
```

Matrices are binary integers. Both X and Z check families must be nonempty and contain no identity-only rows. For a zero-logical-qubit code, omit the logical pair. Checks have the same nonzero width and satisfy
`hx * hz.T = 0` over GF(2). Supply both logical matrices or neither. Supplied
logical rows must have shape `(k,n)`, commute with the opposite checks, and have
the declared identity pairing. Python uses the existing `CssCode.validate`
contract, and independently evaluates recovery even when logical matrices are
omitted. BP4 also validates graph checks and isolated qubits. Pauli persistence
uses **I=0, X=1, Y=2, Z=3**; X-check rows precede Z-check rows.

The browser consumes the Python-generated field sets, enums, defaults, and
policy constraints, performs structural/algebraic checks, and repeats validation
locally before sampling. Stim parsing, detector-model extraction, and the full
kernel boundary remain authoritative Python checks.

## Circuit experiments

Choose a pinned circuit or import `.stim` text. Its noise is embedded in that
input. For the binary DEM family, the package invokes Stim sampling and the
Sinter custom-decoder interface using `CanonicalBpSinterDecoder`; it stores detector data, observable
truth/predictions, detector fit, observable failure, and work for each retained
shot. `decompose_errors=False`, the independent-mechanism DEM, little-endian
observable conventions, float64 v1, flooding, and the tie policy are explicit.

The binary adapter supports plain SPA and min-sum. Damping, alternative precision,
Relay, Beam, and other interventions are rejected for this circuit route.
Declared circuit-noise sweeps replace matching source probabilities. See the
[circuit contract](circuit-kernel.md) for its scope and source-fidelity limits.

## Run a package or use the terminal

Each browser/terminal ZIP contains `experiment.json`, `decoder.json`, `run.py`,
`analyse.py`, installation requirements, instructions, a hash manifest, and
embedded custom code/circuit inputs. Registered built-in constructions may
resolve through the explicitly selected repository. Python exports materialize
registered inputs into portable data. Browser exports embed available matrix
JSON and Stim text and otherwise retain a registered constructor identifier.
The local run materializes it and records its actual identity.

```bash
bp-registry-research validate research/examples/code-capacity.json
bp-registry-research export research/examples/code-capacity.json --output /tmp/example.zip
# Extract the ZIP into a new directory, then use the installed environment:
/path/to/survey_bp/.venv/bin/python run.py --repo /path/to/survey_bp --validate-only
OMP_NUM_THREADS=1 /path/to/survey_bp/.venv/bin/python run.py \
  --repo /path/to/survey_bp --output ./results/run-001
/path/to/survey_bp/.venv/bin/python analyse.py ./results/run-001
```

`research/examples/circuit.json` is a bounded project-owned Stim/Sinter fixture.
The `--repo` option accepts a checkout from any directory, including paths with
spaces. Existing outputs and ZIP files are rejected. Edited package bytes fail
the package manifest: import/edit the specification and export a new package.

Runs retain requested/effective settings, input and implementation identities,
package versions, event ledgers, aggregate JSON/CSV, and result hashes. Changing
configuration or implementation changes the content-derived experiment ID.
Partial failures retain evidence and are not converted into ordinary decoder
failures. New fixed-N intervals use a named 95% Wilson procedure; they do not
inherit a source study's different statistical stopping rule. Decode timings
include lazy JIT compilation when not warmed and state their measurement scope.

For an original registered study, Results also offers **Download original
registered workflow**. Its ZIP contains the frozen study/decoder files and a
wrapper around `ensure_study`, with their original hashes. Use `--validate-only`
to check it without starting a campaign. The terminal equivalent is:

```bash
bp-registry-research export-registered fair-beam-relay-css-v2 --output /tmp/original.zip
```

The original `bp-registry` / `ensure_study` interface is unchanged. It remains
the verified-cache and registered CSS-policy/campaign route. These new portable
compiled experiments have their own versioned contract; source-specific frozen
files are not relabeled as inputs accepted by another runner.

## Add a paper or dataset

`research/catalog/inputs.json` supplies shared code IDs, noise-model definitions, aliases, execution
artifacts/constructors, and circuit paths for both Python and HTML. Add a CSS
artifact or a Stim record there to expose a reusable input. New constructor
algorithms need a resolver in `contracts.py`; the interface itself needs no edit.
Source circuit exports preserve the pinned upstream commit and license files.
The current builder imports vanilla SPA decoder files exactly; more complex
frozen procedures use their original registered/source-specific runner. An edited
configuration always becomes a separate experiment.

The catalog has stable paper, decoder, code, circuit, experiment, dataset, and
series IDs. `research/catalog/sources.json` indexes legacy study adapters without
moving original evidence. `catalog.schema.json` documents the normalized format;
`catalog_model.validate_catalog` checks relationships and unique series.

1. Add the paper metadata to the source registry or a normalized extension.
2. Keep reusable decoder/code definitions distinct from the experiment's sample
   and budget settings. Assign new IDs when scientific settings change.
3. Have the analysis produce normalized JSON with `schema` equal to
   `research-catalog-extension-v1`. It can contain `papers`, `decoders`, `codes`,
   `circuits`, `channels`, `experiments`, `datasets`, and `result_series` arrays in the same
   format as the generated catalog. A series references one dataset, code, and
   decoder and contains its measured `points`.
4. Register that JSON path in `sources.json`'s optional `normalized_catalogs`
   array. Rebuild with `bp-registry-research build`. No interface edit is needed.

Points use `x`, `y`, `n`, `failures`, `ci_low`, `ci_high`, `status`, `mean_work`,
`work_unit`, `mean_seconds`, and estimator-specific `metadata`. Unknown values
are null. Identify confidence level/method, denominator, runtime boundary, and
any importance weighting in metadata. Preserve separate pilot/evaluation
cohorts. Assets declare a path, label, and kind; download availability/checksums
are derived from actual tracked bytes. Untracked large data stays local with
storage instructions and a checksum, rather than a speculative URL. An asset
outside Git can declare `storage_path`, `storage_instructions`, and an optional
`sha256`. The catalog labels that checksum unverified and supplies no download
URL; it does not scan a large external archive during a build.

Existing formats have read-only adapters in `catalog.py`. A new format can use a
small adapter or emit the normalized format directly. Presentation transcriptions,
canonical adaptations, and source-faithful reproductions retain separate labels.

## Verify the interface

```bash
PYTHONPATH=src:. OMP_NUM_THREADS=1 .venv/bin/python -m pytest -q tests/research
```

Install Playwright and Chromium to exercise the public interface end to end.
Start the local preview, then run the browser checks from the repository root.

```bash
python -m pip install playwright
python -m playwright install chromium
PYTHONPATH=src:. OMP_NUM_THREADS=1 python tests/research/browser_v2.py \
  --url http://127.0.0.1:8765/web/research/ --output /tmp/new-interface-verification
```

That check exercises real retained data, selector changes, exact-file export,
custom input rejection, browser ZIP generation, tiny binary/BP4/custom and registered circuit runs, original-workflow hash validation,
analysis, overwrite refusal, keyboard focus, and desktop/mobile layout. It
creates local verification artifacts and does not launch a paper campaign.

### Grouped mixed-alphabet circuit BP

In the circuit builder, select **BP, grouped mixed-alphabet detector model**
for flooded sum-product BP on 2-, 4-, 8-, and 16-state fault groups. This
uses the same checked split/merge/regroup producer and kernel as the Tinelli
study; it is a new canonical adaptation, not a claim to reproduce a paper's
curve. The producer supports the Clifford, Pauli noise, reset, measurement,
detector, and observable operations described in the
[Tinelli reproduction](../data/reproductions/tinelli-2611-26395/README.md).
Other operations fail during model construction. Study-only circuit names
without distributable circuit text are omitted from the builder; upload a
supported `.stim` file to run a new configuration. A runnable example is
[`research/examples/mixed-circuit.json`](../research/examples/mixed-circuit.json).

Choose belief propagation or an affine-subcode ensemble (aSCED), and choose
sum-product or normalized/offset min-sum. Damping applies to variable-to-check
messages. The grouped min-sum update uses `max(0, α × minimum − β)`.
The aSCED ensemble constructs one overcomplete graph, exhausts the
two or four assignments to one or two affine rows, and selects the
detector-consistent candidate with the lowest categorical prior cost. Its
iteration cap is divided across the paths. The ledger records every path's
work. Affine rows require enough independent fault coordinates in the input
model; construction reports an error if the requested weight cannot be met.

Install `.[circuit]` and a C++20 compiler available as `c++`. The package runner
builds the tracked producer in a temporary directory and records the compiler,
source and executable hashes, circuit and grouped-model hashes, kernel settings,
seed, and per-shot detector, observable and candidate evidence. The primary circuit failure is an incorrect observable. Type I counts an
observable failure without detector fit; Type II counts an observable failure
with detector fit. The ledger and summary separately retain detector
inconsistencies and composite block failures (detector inconsistency or
observable failure), matching the Tinelli BP criterion. Shot and
failure stopping limits apply independently per rate point. The compiler build
and graph setup are excluded from the per-shot decode time. The static site
prepares downloads and requests; local execution occurs only through the
exported package or CLI.
