"""Inspectable capabilities; constructors remain the combination admission gate."""
from typing import get_args


def capability_inventory():
    """Return a fresh, JSON-safe inventory of implemented policy counterparts.

    A family name means that its stated counterpart exists. It does not assert
    interchangeable equations, arbitrary policy compositions or paper fidelity.
    """
    from bp_registry.canonical.policy_decoder import BinaryPolicy
    shared = lambda field: list(get_args(BinaryPolicy.model_fields[field].annotation))
    return {
        "version": "policy-capabilities-v3",
        "scope": "existing_or_source_defined_counterparts_only",
        "admission": "BinaryPolicy plus BinaryPolicyDecoder graph admission; existing Pauli and GPU constructors",
        "shared_binary_and_circuit": {
            "entry_points": ["canonical.policy_decoder.BinaryPolicyDecoder", "circuit.SharedPolicySinterDecoder"],
            "updates": shared("rule"), "schedules": shared("schedule"), "controllers": shared("controller"),
            "assignment_shapes": ["scalar", "source_iteration", "check", "edge"],
            "generated_assignment_refresh": ["configuration", "attempt", "source_iteration"],
            "randomized_traversal": ["layered", "check_node_serial", "variable_node_serial"],
            "memory": ["affine_prior", "v2c_damping", "pdbp_field_mix", "pdprime_delta_mix", "posterior_momentum"],
            "damped_interventions": ["guided_decimation", "impulse_exact_shortening", "freezing", "syndrome_flip", "sign_flip", "restart_belief"],
            "ensemble_selection": ["mbbp_frequency_over_weight", "mbbp_coordinate_majority_declared_tie"],
            "compiled": ["ordinary_scalar_parameter_flooding", "explicit_bp_flooding_policy_v2_v3"],
            "message_formats": ["float16", "float32", "float64", "int8", "int16", "int32"],
            "precision_note": "message rounding with float64 arithmetic; no native low-bit speed claim",
            "qualification": "shared existing binary equations; source controller qualifications are retained; no circuit curve reproduction claim",
            "circuit_identity": {
                "default": "observation-v2",
                "ledger_schema": "circuit-shared-policy-ledger-v2",
                "key": "versioned model/policy context plus normalized detector bytes",
                "repeated_observations": "same model, policy and observation use the same random stream",
                "historical_replay": "batch-index-v1; circuit-shared-policy-ledger-v1",
                "independent_trials": "CPU accepts explicit shot_identity; Sinter transport supplies no global trial ID",
            },
        },
        "pauli": {
            "entry_points": ["quaternary.kernel", "quaternary.schedules", "quaternary.compiled", "quaternary.mbp4", "quaternary.qbpgd", "quaternary.asced"],
            "existing_counterparts": ["scalar_llr_bp4", "compiled_flooding_spa_ms_nms_oms",
                "six_message_formats", "flooding", "variable_serial", "c2v_normalization", "c2v_offset",
                "fixed_alpha_mbp4", "qbpgd", "css_asced", "css_asced_overcomplete"],
            "binary_ports": "excluded unless a separately defined Pauli recurrence already exists; no new adaptations",
            "circuit_boundary": "a DEM exposes binary fault mechanisms, not joint Pauli variables or CSS splitter operands",
        },
        "gpu": {
            "entry_point": "gpu.CudaFlooding",
            "entry_points": ["gpu.CudaFlooding", "gpu_decimation.CudaDecimation", "gpu_unicycle.CudaUnicycle",
                             "circuit.asced_cuda.CudaSegment"],
            "existing": ["binary_flooding", "pauli_flooding", "float64_spa_v3", "ms_nms_oms",
                         "damping", "shot_batching", "six_message_formats", "coefficient_rounding",
                         "historical_binary_spa", "paper_binary_guided_decimation", "dem_guided_decimation",
                         "tanh_product_v2_qbpgd", "fixed_alpha_flooding_mbp4", "unicycle_two_hypotheses"],
            "study_routes": {
                "circuit_spike_065_066": ["prior_tilt", "relay_disordered_memory", "beam_search",
                                          "bounded_bpsf_min_sum"],
                "phase_13_1": ["uniform_gamma_dynamic_relay"],
                "asced": ["code_capacity_bp4_aSCED_replay", "masked_circuit_aSCED_sweeps"],
            },
            "excluded": ["serial_and_residual_schedules", "layered", "group_shuffled",
                         "general_memory_histories", "generated_or_indexed_assignments",
                         "impulse", "freezing", "sign_flip", "restart_belief", "mbbp",
                         "arbitrary_controller_compositions", "shared_sinter_transport"],
            "reason": "explicit hardware-benchmarked routes with source-specific policy admission",
        },
        "required_operands_and_exclusions": {
            "layered": "explicit conflict-free partition covering all original checks",
            "pdprime": "fixed prior and first field position; preceding affine-prior or field transforms are rejected on flooding and local schedules",
            "residual": "nonempty edge pool, undamped SPA, existing residual lifecycle",
            "group_shuffled": "at least two checks, source size-two overlap-one groups and SPA",
            "restart_belief": "explicit source exact-distance declaration or existing B1-only mechanism; no inferred circuit distance",
            "mbbp": "declared original-row transforms; member evidence retains canonical-adaptation qualification",
            "si": "existing CSS-only optional adaptation requires opposite stabilizer support; no defined DEM counterpart",
            "otf": "existing CSS optional adaptation remains available; source circuit procedure is explicitly blocked in postprocessing/otf.py",
            "cluster_learned": "artifact admission exists, but no trained scheduling executor is implemented; not advertised as runnable",
            "adaptive_mbp4": "no complete source contract in the implemented registry",
            "osd_lsd": "optional separate postprocessors/native references, not BP kernel policies",
        },
    }
