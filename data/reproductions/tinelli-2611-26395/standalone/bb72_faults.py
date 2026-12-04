"""Exact conditional physical faults for the uniform BB72 circuit."""
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.stats import binom
import stim

NOISE = {"X_ERROR": 1, "Y_ERROR": 1, "Z_ERROR": 1, "DEPOLARIZE1": 3, "DEPOLARIZE2": 15}
PAULIS = {1: "X", 2: "Z", 3: "Y"}


def fault_table(circuit):
    flat = circuit.flattened()
    model = flat.without_noise()
    if circuit.num_detectors != 432 or circuit.num_observables != 12:
        raise ValueError("expected the retained BB72 Z-memory circuit")
    if np.any(model.compile_detector_sampler(seed=123).sample(32, append_observables=True)):
        raise ValueError("noiseless detector/observable offset is nonzero")
    refs, state_counts, site_tags = {}, [], []
    for instruction, op in enumerate(flat):
        args = op.gate_args_copy()
        if op.name not in NOISE:
            if args and op.name in ("M", "MX", "MY", "MR", "MRX", "MRY"):
                if any(args):
                    raise ValueError("noisy measurement would require a separate fault channel")
            continue
        if len(args) != 1 or not 0 < args[0] < 1:
            raise ValueError("all retained physical sites must have nonzero uniform noise")
        targets = op.targets_copy()
        step = 2 if op.name == "DEPOLARIZE2" else 1
        for start in range(0, len(targets), step):
            refs[instruction, start] = len(state_counts)
            state_counts.append(NOISE[op.name])
            site_tags.append((instruction, start, [targets[start + i].value for i in range(step)], op.name))
    uniform = {op.gate_args_copy()[0] for op in flat if op.name in NOISE}
    if len(uniform) != 1:
        raise ValueError("fault counts require equal probabilities at all physical sites")

    n = len(state_counts)
    signatures = np.zeros((n, 16, 56), np.uint8)
    seen = set()
    for effect in flat.explain_detector_error_model_errors():
        bits = np.zeros(448, np.uint8)
        for term in effect.dem_error_terms:
            target = term.dem_target
            index = target.val if target.is_relative_detector_id() else circuit.num_detectors + target.val
            if not (target.is_relative_detector_id() or target.is_logical_observable_id()):
                raise ValueError("unexpected term in the joint signature")
            bits[index] ^= 1
        packed = np.packbits(bits, bitorder="little")
        for entry in effect.circuit_error_locations:
            frames = entry.stack_frames
            instruction = frames[0].instruction_offset
            slot = refs[instruction, entry.instruction_targets.target_range_start]
            _, _, qubits, _ = site_tags[slot]
            mask = 0
            for item in entry.flipped_pauli_product:
                pauli = item.gate_target
                letter = 3 if pauli.is_y_target else 1 if pauli.is_x_target else 2
                mask |= letter << (2 * qubits.index(pauli.value))
            if state_counts[slot] == 1:
                mask = 1
            if len(frames) != 1 or not 1 <= mask <= state_counts[slot] or (slot, mask) in seen:
                raise ValueError("physical circuit explanation has invalid or repeated fault state")
            seen.add((slot, mask))
            signatures[slot, mask] = packed
    expected_locations = Counter({15: 2592, 3: 396, 1: 936})
    if Counter(state_counts) != expected_locations:
        raise ValueError(f"physical BB72 site inventory changed: {Counter(state_counts)}")
    return signatures, np.asarray(state_counts, dtype=np.int16), site_tags


def inject(flat, tags, locations, masks):
    """Independent deterministic Stim replay of selected physical faults."""
    injected, noise_ops = stim.Circuit(), {}
    for slot, mask in zip(locations, masks, strict=True):
        instruction, _, qubits, name = tags[int(slot)]
        operations = noise_ops.setdefault(instruction, [])
        if name.endswith("_ERROR"):
            operations.append((name[0], qubits[0]))
        else:
            for local, qubit in enumerate(qubits):
                state = (int(mask) >> (2 * local)) & 3
                if state:
                    operations.append((PAULIS[state], qubit))
    for index, op in enumerate(flat):
        if op.name in NOISE:
            for name, qubit in noise_ops.get(index, ()):
                injected.append(f"{name}_ERROR", [qubit], 1.0)
        else:
            injected.append(op)
    return np.packbits(injected.compile_detector_sampler(seed=912).sample(1, append_observables=True)[0],
                       bitorder="little")


def qualify(circuit, tables, checks=64):
    signatures, sizes, tags = tables
    rng = np.random.default_rng(26120329)
    flat = list(circuit.flattened())
    for case in range(checks):
        count = (1 if case < checks // 2 else 2 + case % 11)
        slots = rng.choice(len(sizes), count, replace=False)
        masks = rng.integers(1, sizes[slots] + 1)
        signature = np.bitwise_xor.reduce(signatures[slots, masks], axis=0)
        if not np.array_equal(signature, inject(flat, tags, slots, masks)):
            raise ValueError(f"compiled Stim fault injection disagrees at replay {case}")
    return checks


def save_table(path, tables):
    signatures, sizes, _ = tables
    with Path(path).open("wb") as f:
        np.savez_compressed(f, signatures=signatures, sizes=sizes)


def fixed_count(signatures, sizes, count, n, rng):
    """Uniform distinct locations with independent uniform nonidentity Paulis."""
    if count == 0:
        return np.zeros((n, signatures.shape[-1]), np.uint8)
    sites = rng.integers(len(sizes), size=(n, count))
    sorted_sites = np.sort(sites, axis=1)
    dup = (sorted_sites[:, 1:] == sorted_sites[:, :-1]).any(axis=1)
    while dup.any():
        replacement = rng.integers(len(sizes), size=(int(dup.sum()), count))
        sites[dup] = replacement
        replacement.sort(axis=1)
        dup[dup] = (replacement[:, 1:] == replacement[:, :-1]).any(axis=1)
    masks = rng.integers(1, sizes[sites] + 1)
    return np.bitwise_xor.reduce(signatures[sites, masks], axis=1)


def samples(table, p, stratum, size, seed, cutoff):
    with np.load(table, allow_pickle=False) as t:
        signatures, sizes = t["signatures"], t["sizes"]
    rng = np.random.default_rng(seed)
    if stratum <= cutoff:
        return fixed_count(signatures, sizes, stratum, size, rng)
    survival = rng.random(size) * binom.sf(cutoff, len(sizes), p)
    count = binom.isf(survival, len(sizes), p).astype(np.int16)
    if np.any(count <= cutoff) or np.any(count > len(sizes)):
        raise ValueError("tail sample outside its conditional support")
    out = np.empty((size, signatures.shape[-1]), np.uint8)
    for k in np.unique(count):
        selected = count == k
        out[selected] = fixed_count(signatures, sizes, int(k), int(selected.sum()), rng)
    return out
