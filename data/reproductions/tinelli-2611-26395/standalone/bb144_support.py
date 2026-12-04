"""Independent physical-fault checks for the BB144 mixed-alphabet model."""

from collections import Counter
import math

import numpy as np
import stim

from bb72_faults import NOISE, PAULIS

MEASUREMENTS = frozenset(("M", "MX", "MY", "MR", "MRX", "MRY"))


def physical_inventory(circuit):
    """Map every supported physical fault outcome to its joint Stim signature."""
    flat = circuit.flattened()
    if np.any(flat.without_noise().compile_detector_sampler(seed=123).sample(16, append_observables=True)):
        raise ValueError("noiseless detector or observable offset is nonzero")
    slots, sizes, tags, probabilities = {}, [], [], []
    for instruction, op in enumerate(flat):
        args = op.gate_args_copy()
        if op.name not in NOISE and not (op.name in MEASUREMENTS and any(args)):
            continue
        if len(args) != 1 or not 0 < args[0] < 1:
            raise ValueError("unexpected physical fault rate")
        targets = op.targets_copy()
        step = 2 if op.name == "DEPOLARIZE2" else 1
        for start in range(0, len(targets), step):
            slots[instruction, start] = len(sizes)
            sizes.append(1 if op.name in MEASUREMENTS else NOISE[op.name])
            probabilities.append(args[0])
            tags.append((instruction, start, [targets[start + i].value for i in range(step)], op.name))
    bits = circuit.num_detectors + circuit.num_observables
    signatures = np.zeros((len(sizes), 16, (bits + 7) // 8), np.uint8)
    seen = set()
    for effect in flat.explain_detector_error_model_errors():
        word = np.zeros(bits, np.uint8)
        for term in effect.dem_error_terms:
            target = term.dem_target
            if target.is_relative_detector_id():
                index = target.val
            elif target.is_logical_observable_id():
                index = circuit.num_detectors + target.val
            else:
                raise ValueError("unexpected target in joint physical signature")
            word[index] ^= 1
        packed = np.packbits(word, bitorder="little")
        for entry in effect.circuit_error_locations:
            frames = entry.stack_frames
            if len(frames) != 1:
                raise ValueError("fault explanation was not flattened")
            slot = slots[frames[0].instruction_offset, entry.instruction_targets.target_range_start]
            qubits = tags[slot][2]
            mask = 0
            for item in entry.flipped_pauli_product:
                pauli = item.gate_target
                letter = 3 if pauli.is_y_target else 1 if pauli.is_x_target else 2
                mask |= letter << (2 * qubits.index(pauli.value))
            if sizes[slot] == 1:
                mask = 1
            if not 1 <= mask <= sizes[slot] or (slot, mask) in seen:
                raise ValueError("invalid or repeated physical fault explanation")
            seen.add((slot, mask))
            signatures[slot, mask] = packed
    return signatures, np.asarray(sizes, np.int16), tags, np.asarray(probabilities)


def qualify(circuit, model, *, replays=16, random_moments=256):
    """Compare physical Stim replays and parity moments to the mixed model."""
    if (model.detector_count, model.observable_count) != (circuit.num_detectors, circuit.num_observables):
        raise ValueError("mixed-model and circuit dimensions differ")
    signatures, sizes, tags, probabilities = physical_inventory(circuit)
    rng = np.random.default_rng(26120401)
    flat = list(circuit.flattened())
    measurement_sites = [i for i, tag in enumerate(tags) if tag[-1] in MEASUREMENTS]
    for index in range(replays):
        count = 1 if index < replays // 2 else 2 + index % 7
        if index < 4 and measurement_sites:
            sites = [measurement_sites[index * len(measurement_sites) // 4]]
        else:
            sites = rng.choice(len(sizes), count, replace=False)
        masks = rng.integers(1, sizes[sites] + 1)
        predicted = np.bitwise_xor.reduce(signatures[sites, masks], axis=0)
        if not np.array_equal(predicted, inject(flat, tags, sites, masks)):
            raise ValueError(f"Stim physical fault replay {index} disagrees")
    bits = circuit.num_detectors + circuit.num_observables
    probes = [(int(i),) for i in rng.choice(bits, min(bits, 128), replace=False)]
    probes += [tuple(map(int, rng.choice(bits, 2, replace=False))) for _ in range(random_moments)]
    max_difference = 0.0
    for probe in probes:
        state_parity = np.zeros(signatures.shape[:2], np.uint8)
        for bit in probe:
            state_parity ^= (signatures[:, :, bit // 8] >> (bit % 8)) & 1
        physical = 1.0
        for size in (1, 3, 15):
            selected = sizes == size
            if selected.any():
                odd = state_parity[selected, 1:size + 1].sum(axis=1)
                physical *= float(np.prod(1.0 - 2.0 * probabilities[selected] * odd / size))
        mixed = 1.0
        for group in model.columns:
            parity = [sum(bit in axis for bit in probe) & 1 for axis in group.basis]
            expected = 0.0
            for state, probability in enumerate(group.probabilities):
                sign = sum(parity[j] for j in range(group.rank) if state & (1 << j)) & 1
                expected += probability * (-1.0 if sign else 1.0)
            mixed *= expected
        max_difference = max(max_difference, abs(physical - mixed))
    if not math.isclose(max_difference, 0.0, abs_tol=5e-11):
        raise ValueError(f"mixed and physical parity moments disagree by {max_difference}")
    return dict(status="passed", detector_count=bits - circuit.num_observables,
                observable_count=circuit.num_observables, physical_sites=len(sizes),
                measurement_sites=len(measurement_sites),
                site_alphabets={str(k): v for k, v in sorted(Counter(map(int, sizes)).items())},
                physical_replays=replays, parity_moments=len(probes), max_moment_difference=max_difference)


def inject(flat, tags, sites, masks):
    """Recreate deterministic Pauli faults and reported measurement-bit flips."""
    injected = stim.Circuit()
    selected = {}
    for site, mask in zip(sites, masks, strict=True):
        instruction, offset, qubits, name = tags[site]
        selected.setdefault(instruction, []).append((offset, qubits, name, int(mask)))
    for index, op in enumerate(flat):
        faults = selected.get(index, ())
        if op.name in MEASUREMENTS:
            flip = {offset for offset, _, _, _ in faults}
            if flip:
                for offset, target in enumerate(op.targets_copy()):
                    injected.append(op.name, [target], [1.] if offset in flip else [])
            else:
                injected.append(op.name, op.targets_copy())
        elif op.name in NOISE:
            for _, qubits, name, mask in faults:
                if name.endswith("_ERROR"):
                    injected.append(name, qubits, 1.)
                else:
                    for offset, qubit in enumerate(qubits):
                        state = (mask >> (2 * offset)) & 3
                        if state:
                            injected.append(f"{PAULIS[state]}_ERROR", [qubit], 1.)
        else:
            injected.append(op)
    sampled = injected.compile_detector_sampler(seed=912).sample(1, append_observables=True)[0]
    return np.packbits(sampled, bitorder="little")
