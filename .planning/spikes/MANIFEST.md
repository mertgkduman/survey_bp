# Spike Manifest

## Ideas

### pfister-slide-bp-reproduction

Record the BP policies, settings, curves, and conclusions supplied in Dr. Pfister's presentation excerpt, then probe whether this project's fast decoders can reproduce the B1 and double-Gross code-capacity results on paired depolarizing errors.

**Requirements:**

- Keep presentation data distinct from newly simulated measurements.
- Place decoder-from-policy files, data, and plots under `from_dr_pfister_presentetations` (the requested spelling).
- Preserve the reported Q8, damping, stopping, work, and logical-failure meanings, with assumptions marked explicitly.
- Compare decoders on the same sampled errors and retain denominator and paired discordance counts.
- Compare uncapped and check-capped float64 BP4 on scaled, held-out same-error sweeps before choosing a canonical numerical default.
- Apply comparable numerical-policy ablations to binary BP and keep its outcome separate from BP4 selection.
- Preserve the frozen v1 canonical numerical profiles and their existing ledger semantics when adding a better-performing versioned default.

### canonical-kernel-audit

Audit the binary and quaternary canonical kernels before further HTML work, using independent mathematical oracles, pinned open-source implementations, policy composition probes, and execution-path consistency checks.

**Requirements:**

- Run spikes 008–011 in order, as explicitly approved by the user.
- Use exact small-graph inference and independently implemented recurrences; agreement between related backends alone is insufficient.
- Record repository revisions, settings, numerical tolerances, counterexamples, and intentional source-specific differences.
- Assess both correctness and extension contracts for BP-internal policies; retain incompatible combinations as explicit exclusions.
- Preserve frozen profile identities and existing evidence. This audit produces reproducible findings and a prioritized stabilization contract before any behavior migration.
- Reuse prior numerical evidence without treating curve proximity as an algebraic proof.

- Continue the approved four-part audit order on stabilized v3 as spikes 012–015, preserving prior evidence and testing new boundaries before a freeze decision.

- Fix V3-A01, V3-A02, then V3-A03 in that order as explicitly requested; preserve numerical execution and historical audit evidence.

- Continue post-fix verification in the approved mathematical, upstream, policy, execution order; target boundary and alternate-entry gaps as spikes 019–022 without changing production behavior.

- Fix B01 → B02 → B03, then qualify a separately versioned stable SPA policy; retain historical versions and evidence.

- Continue post-fix freeze assessment in the approved mathematical, upstream, policy and execution order; preserve production behavior and prior evidence while probing newly exposed boundaries.

- Fix C03 → C01 → C02 as approved; preserve historical evidence and source-scoped residual behavior, qualify finite-state failure handling and CPU throughput.

- Broaden the approved four-part audit to comprehension and completeness: explicit capability coverage, independent mathematical checks, upstream correspondence, and circuit/evidence boundaries before HTML. Preserve prior evidence and production behavior.

- Fix completeness findings D03 → D04 → D01 → D02 → D05 in the approved order; retain all historical evidence, explicit replay/version boundaries, and qualify CPU performance.

- Continue the approved four-part audit on b598ad1, targeting the new circuit-policy and CUDA paths as spikes 043–046. Reuse qualified unchanged mathematics, preserve historical receipts, and distinguish practical scientific risks from optional hardening. Release packaging remains outside scope.

- Audit the shared binary CPU/Sinter expansion at d031436 in the approved four-part order as 050–053. Preserve the existing/source-defined counterpart boundary and assess practically material defects before HTML.

### cited-bp-baselines

Identify highly cited QLDPC papers that actually evaluate a sum-product or min-sum BP baseline, and retain citation provenance and primary-paper evidence so they can guide the literature registry.

**Requirements:**

- Accept either sum-product or min-sum BP as requested by the user.
- Keep direct standalone-BP comparisons, BP-decoded code benchmarks, and BP-plus-postprocessing hybrids visibly distinct.
- Use a dated single-provider citation snapshot without summing duplicate editions; do not claim exhaustive global ranking from a bounded screen.
- Provide paper links, update family and evidence locations; do not run simulations or alter kernel/evidence qualification.

### efficient-canonical-bp-osd

Qualify an observable, efficient OSD-0/combination-sweep processor grounded in public source, attach it to the existing canonical BP terminal state, then run CS-10 and OSD-0 on the current four-code Roffe comparison.

**Requirements:**

- Use the canonical BP kernel and exact Roffe min-sum alpha schedule, source rate grids, X-only channel and T=n budgets; do not substitute a native BP composite.
- Inspect and pin public OSD source; optimize the repository implementation only after independent algebra, candidate enumeration, source correspondence and warm performance checks.
- Preserve the old failed Phase7 qualification as historical evidence. This new user-authorized source-derived implementation is a distinct version; do not assert the old admission gate passed.
- Expose original-coordinate candidate provenance, ranking/tie/scoring semantics, per-method work and independently checked syndromes. Decoder inputs cannot include hidden truth.
- Run OSD only on BP nonconvergence; retain converged BP outputs even when the evaluator later finds a logical failure. Keep BP sweeps/edge updates separate from elimination/search work and timing.
- Freeze and run both OSD-0 and CS-10 with original undamped BP so the processor is the changed setting, using20 logical failures or1e8 shots and one CPU per point. Preserve custom inputs, old measured/source data and frozen canonical files.
- The requested sequence (quality/efficiency, then simulation) supplies alignment for both spikes; execute inline without an additional approval gate. Use CLI/machine-readable experiments because this is algorithm qualification and benchmarking, then the existing workbench for results.

### priortilt-figure1

Reproduce Fig. 1 of PriorTilt (arXiv:2611.13373v1) using the source circuit artifacts and exact published rate/configuration grid, adding the prior-tilt policy to canonical BP and comparing it with source-configured Relay-BP and beam search.

**Requirements:**

- Review the milestone goals and preserve the canonical policy architecture, independent observable evaluation, source/canonical fidelity labels and per-shot evidence.
- First target is Fig. 1 only: BB144, BB70 and GB102 standard XZ circuit memory; preserve the sum of X/Z memory LERs per syndrome cycle.
- Use the source's exact circuit bytes, numerical contracts, rate grids, phase schedules and decoder budgets; no inherited 88,200 or two-leg LP budget.
- Run one processor per point, preserve raw results/manifests and prior campaign configurations, and retain all-path work and observable-failure semantics.
- Qualify PriorTilt using an independent mathematical oracle and source cross-checks before production, without replacing the canonical BP engine with a native wrapper.

### workbench-feedback-forecast

Infer likely user feedback on results presentation and related controls from earlier user-directed HTML revisions, the latest paper-figure update and newly published research. Distinguish direct historical requests, observed gaps and speculative preferences.

**Requirements:**

- The user selected all three checks and **feedback forecast only**; no HTML mock-up or production edits.
- Inspect recent-result discovery, paper comparisons/work/latency, and selectors/defaults/builder.
- Ground predictions in actual history, source and live-browser evidence; state confidence.
- Preserve already-requested multi-rate filtering, group toggles, duplicate exclusion, automatic axes, custom inputs and archived v1.
- Do not silently reverse earlier measured-only presentation rules or conflate paper references with local measurements.
- Forecasts are not approved implementation requirements.

### asced-cuda-replay

Replay the completed CPU aSCED paper grid on CUDA using its frozen observations, graphs and numerical profiles. Compare numerical output, practical GPU parallelism and end-to-end timing while retaining the original CPU evidence.

### circuit-controller-cuda

Measure matched CPU and CUDA timing for PriorTilt, Relay-BP, BeamSearch and a bounded BP-SF circuit adaptation. Distinguish batch throughput and batch-one latency and audit terminal corrections and work against the same saved detector inputs.

## Spikes

| # | Idea | Name | Type | Validates | Verdict | Tags |
|---|------|------|------|-----------|---------|------|
| 001 | pfister-slide-bp-reproduction | Slide evidence | standard | Given the supplied slides, when data and policies are transcribed, then every curve point and setting is attributable | VALIDATED | provenance, policies |
| 002 | pfister-slide-bp-reproduction | Policy kernel | standard | Given the existing fast decoders, when both code fixtures and slide knobs are applied, then numerical behavior is executable and qualified | PARTIAL | decoder, q8, codes |
| 003 | pfister-slide-bp-reproduction | Paired reproduction | standard | Given qualified code and policy variants, when shared errors are decoded, then measured LER and work can be compared with the slide | PARTIAL | simulation, statistics |
| 004 | pfister-slide-bp-reproduction | BP4 numerical scale-up | comparison | Given matched hold-out B1 and double-Gross errors, when capped and uncapped float64 BP4 variants decode a p sweep, then source proximity and work differences are measurable | VALIDATED | bp4, numerics, simulation |
| 005 | pfister-slide-bp-reproduction | Binary numerical scale-up | comparison | Given the same sampled errors, when binary SPA cap variants decode both CSS halves, then the effect on block LER and work is measurable | VALIDATED | binary, numerics, simulation |
| 006 | pfister-slide-bp-reproduction | Canonical numerical promotion | standard | Given held-out evidence and algebraic tests, when the best policy becomes a versioned canonical default, then new runs improve without changing frozen v1 replay | VALIDATED | canonical, compatibility |
| 007 | pfister-slide-bp-reproduction | Full v2 curve sweep | comparison | Given promoted v2 kernels, when every source probability is simulated on paired errors, then source proximity and uncertainty can be assessed point by point | IN_PROGRESS | canonical, reproduction, simulation |
| 008 | canonical-kernel-audit | Mathematical and numerical correctness | standard | Given small binary and Pauli graphs, when independently evaluated, then messages and decisions satisfy their declared mathematical contract | PARTIAL | mathematics, numerics |
| 009 | canonical-kernel-audit | Open-source cross-check | comparison | Given pinned upstream implementations and aligned settings, when matched inputs run, then agreement or discrepancies are explained | PARTIAL | upstream, provenance |
| 010 | canonical-kernel-audit | Policy extensibility | standard | Given supported policy compositions, when exercised, then order, state isolation, and compatibility are explicit | PARTIAL | policies, architecture |
| 011 | canonical-kernel-audit | Execution consistency | comparison | Given identical profiles and observations, when public, scalar, and compiled paths run, then behavior and evidence agree | PARTIAL | replay, accounting, backends |
| 012 | canonical-kernel-audit | V3 mathematical audit | standard | Given stabilized v3, when independently checked across priors, ties and numerical boundaries, then its declared mathematics holds | VALIDATED | mathematics, v3 |
| 013 | canonical-kernel-audit | V3 upstream audit | comparison | Given pinned upstream sources and explicit alignment, when current kernels run matched cases, then every discrepancy has evidence | VALIDATED | upstream, v3 |
| 014 | canonical-kernel-audit | V3 policy audit | standard | Given accepted compositions, when profile, lifecycle and numerical boundaries are varied, then execution matches the declared policy | PARTIAL | policies, admission |
| 015 | canonical-kernel-audit | V3 execution audit | comparison | Given the same contract and observation, when scalar, compiled, batch and public paths execute, then outputs and evidence remain consistent | PARTIAL | backends, work |
| 016 | canonical-kernel-audit | Scalar admission fix | standard | Given a min-sum profile without its update rule, when constructed, then scalar and compiled APIs reject ambiguity | VALIDATED | fixes, contracts |
| 017 | canonical-kernel-audit | Profile evidence fix | standard | Given a numerical profile, when admitted, then fixed semantic fields describe execution and supported knobs remain usable | VALIDATED | fixes, contracts |
| 018 | canonical-kernel-audit | Public summary fix | standard | Given replayable evidence, when result claims are altered, then verification rejects inconsistent summaries | VALIDATED | fixes, contracts |
| 019 | canonical-kernel-audit | Numerical envelope | standard | Given finite messages across scales and degrees, when independently evaluated, then error and adaptation boundaries are explicit | PARTIAL | boundary-audit |
| 020 | canonical-kernel-audit | Upstream numerical envelope | standard | Given aligned boundary inputs, when pinned native implementations run, then discrepancies and safeguards are explained | VALIDATED | boundary-audit |
| 021 | canonical-kernel-audit | Policy entry-point closure | standard | Given alternate constructors and composed updates, when admitted, then execution matches declared semantics | PARTIAL | boundary-audit |
| 022 | canonical-kernel-audit | CPU boundary and graph integrity | standard | Given qualified graphs and bounded observations, when execution is batched or state reused, then validity, work and graph identity agree | PARTIAL | boundary-audit |
| 023 | canonical-kernel-audit | Construction admission | standard | Given audited counterexamples, when corrected, then accepted construction paths enforce one contract | VALIDATED | fixes |
| 024 | canonical-kernel-audit | Local damping | standard | Given audited counterexamples, when corrected, then local schedule updates honor their active numerical profile | VALIDATED | fixes |
| 025 | canonical-kernel-audit | BP4 active cap | standard | Given audited counterexamples, when corrected, then compiled legacy BP4 honors the selected saturation | VALIDATED | fixes |
| 026 | canonical-kernel-audit | Stable SPA qualification | standard | Given audited counterexamples, when corrected, then a new stable log-domain policy agrees with independent exact inference | VALIDATED | fixes |
| 027 | canonical-kernel-audit | Stable SPA stress audit | standard | Given corrected kernels, when audited, then independent multi-check inference, mixed-scale messages and finite-state failure boundaries | PARTIAL | freeze-audit |
| 028 | canonical-kernel-audit | Stable upstream audit | standard | Given corrected kernels, when audited, then native and canonical comparisons use explicit mathematical and numerical alignment | VALIDATED | freeze-audit |
| 029 | canonical-kernel-audit | Schedule policy closure | standard | Given corrected kernels, when audited, then all advertised numerical controls remain active or are explicitly rejected across schedules | PARTIAL | freeze-audit |
| 030 | canonical-kernel-audit | Freeze execution audit | standard | Given corrected kernels, when audited, then construction, public reachability, CPU execution and evidence agree across supported policy boundaries | PARTIAL | freeze-audit |
| 031 | canonical-kernel-audit | prior-state-fix | standard | Given an admitted configuration, when executed, then normalized stored priors are finite before shortcuts | VALIDATED | fixes |
| 032 | canonical-kernel-audit | bp4-failure-fix | standard | Given an admitted configuration, when executed, then all BP4 scopes fail consistently on nonfinite state | VALIDATED | fixes |
| 033 | canonical-kernel-audit | residual-admission-fix | standard | Given an admitted configuration, when executed, then conventional residual scheduling rejects incompatible damping | VALIDATED | fixes |
| 034 | canonical-kernel-audit | Mathematical contract completeness | standard | Explicit contract coverage with executable evidence and exclusions | VALIDATED | completeness |
| 035 | canonical-kernel-audit | Upstream interface and algorithm comparison | standard | Explicit contract coverage with executable evidence and exclusions | VALIDATED | completeness |
| 036 | canonical-kernel-audit | Policy composition and capability coverage | standard | Explicit contract coverage with executable evidence and exclusions | PARTIAL | completeness |
| 037 | canonical-kernel-audit | Execution, circuit and evidence closure | standard | Explicit contract coverage with executable evidence and exclusions | PARTIAL | completeness |
| 038 | canonical-kernel-audit | D03 correction | standard | Fix and qualify the admitted contract boundary | VALIDATED | completeness, fixes |
| 039 | canonical-kernel-audit | D04 correction | standard | Fix and qualify the admitted contract boundary | VALIDATED | completeness, fixes |
| 040 | canonical-kernel-audit | D01 correction | standard | Fix and qualify the admitted contract boundary | VALIDATED | completeness, fixes |
| 041 | canonical-kernel-audit | D02 correction | standard | Fix and qualify the admitted contract boundary | VALIDATED | completeness, fixes |
| 042 | canonical-kernel-audit | D05 correction | standard | Fix and qualify the admitted contract boundary | VALIDATED | completeness, fixes |
| 043 | canonical-kernel-audit | Circuit and CUDA mathematical contracts | standard | Given admitted new paths, when checked against independent factor calculations, then messages, decisions and failure semantics agree | PARTIAL | mathematics, circuit, cuda |
| 044 | canonical-kernel-audit | New-path upstream correspondence | comparison | Given aligned pinned references, when matched inputs execute, then numerical and controller differences are explained | VALIDATED | upstream, circuit |
| 045 | canonical-kernel-audit | Policy composition and admission | standard | Given a declared policy, when executed or rejected, then every effective control and state lifetime has a defined meaning | PARTIAL | policies, admission |
| 046 | canonical-kernel-audit | Evidence and public-use readiness | standard | Given outputs from new paths, when exported and replayed, then input/output/work identities and public workflows remain trustworthy | PARTIAL | evidence, readiness |
| 047 | canonical-kernel-audit | E03 circuit result admission fix | standard | Invalid result values fail before conversion and valid immutable evidence remains replayable | VALIDATED | circuit, fixes |
| 048 | canonical-kernel-audit | E01 circuit numerical failure fix | standard | Scalar and compiled NMS fail consistently before overflow can be clipped | VALIDATED | circuit, fixes |
| 049 | canonical-kernel-audit | E02 circuit controller admission fix | standard | Non-default inactive controls are rejected and active settings retain their meaning | VALIDATED | circuit, fixes |
| 050 | canonical-kernel-audit | Shared policy mathematical contracts | standard | Given heterogeneous signed priors, when ordinary and precision policies execute, then independent factors reproduce candidates, beliefs and stopping. | VALIDATED | shared-policies, completeness |
| 051 | canonical-kernel-audit | Shared policy upstream correspondence | standard | Given aligned native implementations, when shared execution runs, then agreement and source-specific differences are explicit. | VALIDATED | shared-policies, completeness |
| 052 | canonical-kernel-audit | Shared policy composition closure | standard | Given accepted policies, when combined and reused, then operands, state lifetime, admission and source semantics remain coherent. | PARTIAL | shared-policies, completeness |
| 053 | canonical-kernel-audit | Shared execution and evidence closure | standard | Given the same decoding problem, when public transports and replay execute, then outputs and evidence preserve their declared identities. | PARTIAL | shared-policies, completeness |
| 054 | cited-bp-baselines | Citation screen | standard | Given candidate papers, resolve one-provider publication identities and dated citation counts without adding duplicate editions. | PARTIAL | literature, citations |
| 055 | cited-bp-baselines | Primary BP baseline evidence | standard | Given citation-prioritized papers, verify explicit standalone BP comparisons and separate code benchmarks and hybrids. | VALIDATED | literature, baseline, min-sum, sum-product |
| 056 | efficient-canonical-bp-osd | Observable efficient OSD-0/CS-10 | comparison | Given pinned public OSD and exact small-code oracles, validate full candidate/scoring/work correspondence and efficient source-derived execution. | VALIDATED | osd, correctness, performance, provenance |
| 057 | efficient-canonical-bp-osd | Canonical BP/OSD handoff and Roffe campaign | standard | Given qualified OSD, preserve canonical terminal BP messages and run paper-budget OSD-0/CS-10 with auditable ledgers and comparison publication. | VALIDATED | osd, canonical, campaign, roffe |

| 058 | priortilt-figure1 | Source artifacts and Fig1 contract | standard | Given published data/circuits, extract exact rates, models, metric and decoder configurations and verify immutable artifact identities. | VALIDATED | circuit, source, provenance |
| 059 | priortilt-figure1 | Canonical PriorTilt policy qualification | comparison | Given independent scalar mathematics and pinned source, preserve messages across six-sweep rounds and qualify offsets, phase boundaries, randomness and work. | VALIDATED | canonical, priortilt, mathematics |
| 060 | priortilt-figure1 | Fig1 one-CPU campaign | standard | Given qualified source-configured decoders and circuits, freeze and dispatch independent point workers with traceable ledgers and source comparisons. | PARTIAL | circuit, campaign, figure1 |
| 061 | workbench-feedback-forecast | Recent results and study discovery | standard | History and live behavior support explicitly qualified feedback predictions; no production changes. | PARTIAL | html, workbench, forecast |
| 062 | workbench-feedback-forecast | Paper comparisons, metrics and work | standard | History and live behavior support explicitly qualified feedback predictions; no production changes. | PARTIAL | html, workbench, forecast |
| 063 | workbench-feedback-forecast | Controls, defaults and experiment builder | standard | History and live behavior support explicitly qualified feedback predictions; no production changes. | PARTIAL | html, workbench, forecast |
| 064 | asced-cuda-replay | Hardware aSCED replay | comparison | Complete CPU point ledgers provide matched inputs for CUDA decisions, all-path work, failure outcomes and performance. | VALIDATED | aSCED, CUDA, BP4 |
| 065 | circuit-controller-cuda | Hardware circuit controller timing | comparison | Paired CPU and CUDA calls on saved BB144 syndromes establish speed, latency, terminal agreement, and speculative work for four controllers. | VALIDATED | circuit, CUDA, throughput |
| 066 | circuit-cuda-scaling | H200 scaling on six memory circuits | comparison | Run four paired CPU/GPU decoders across three codes, both bases, two noise rates, four batch sizes, and disjoint hard shots. | VALIDATED | circuit, CUDA, throughput, latency |

Ordered closure of D03 → D04 → D01 → D02 → D05: [correction report](CANONICAL-KERNEL-COMPLETENESS-FIXES.md), [combined verification](042-batch-evidence-fix/verification.json), and [execution contracts](../../docs/canonical-kernel-contracts.md). Historical 034–037 verdicts remain as originally observed.

Post-extension audit 043–046: [circuit/CUDA audit](CANONICAL-KERNEL-CIRCUIT-CUDA-AUDIT.md).
Ordinary-domain mathematics and matched upstream execution passed. The three
bounded contract findings were subsequently closed in order E03 → E01 → E02 by
047–049; see [closure report](CANONICAL-KERNEL-CIRCUIT-CUDA-FIXES.md). Historical
043–046 verdicts remain unchanged. Publication gates are unchanged.

Shared-policy audit 050–053: [consolidated report](CANONICAL-KERNEL-SHARED-POLICY-AUDIT.md). Independent mathematics and aligned native execution pass. F01 local fixed-prior composition admission and F02 Sinter batch-dependent random identity were subsequently closed in that order by quick task 261109-hhq; see the [correction and result-impact report](CANONICAL-KERNEL-SHARED-POLICY-FIXES.md). Historical 050–053 verdicts and campaign evidence remain unchanged.
