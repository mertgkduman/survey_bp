"""Independent original-detector scoring and conservative paired intervals."""

import numpy as np
from scipy.stats import beta, binomtest


def binomial_interval(k, n, alpha=.05):
    """Two-sided fixed-sample Clopper-Pearson interval (not simultaneous)."""
    if n < 1 or not 0 <= k <= n:
        raise ValueError('invalid binomial count')
    return (0. if k == 0 else float(beta.ppf(alpha / 2, k, n - k + 1)),
            1. if k == n else float(beta.ppf(1 - alpha / 2, k + 1, n - k)))


def paired_stats(reference, candidate, alpha=.05):
    """Paired failure difference and conservative Hoeffding interval.

    Positive difference means candidate has more failures. The bound is
    fixed-sample and applies to independent shots, not a multiple-test correction.
    """
    ref = np.asarray(reference, dtype=bool)
    cand = np.asarray(candidate, dtype=bool)
    if ref.ndim != 1 or ref.shape != cand.shape or not len(ref):
        raise ValueError('paired vectors must be nonempty and equal length')
    added = int(np.count_nonzero(cand & ~ref))
    repaired = int(np.count_nonzero(ref & ~cand))
    diff = (added - repaired) / len(ref)
    radius = np.sqrt(2 * np.log(2 / alpha) / len(ref))
    return {'reference_only': repaired, 'candidate_only': added, 'difference': diff,
            'difference_low': max(-1., diff - radius), 'difference_high': min(1., diff + radius),
            'mcnemar_exact_p': float(binomtest(added, added + repaired, .5).pvalue)
            if added + repaired else 1.}


def score_paths(h, logical, probabilities, bits, syndromes, truth, selected, path_work,
                path_caps, elapsed_ns):
    """Validate path arrays and score emitted candidates against original maps.

    bits is a boolean/int array [shot,path,basis bit] with absent paths set to
    zero, and probabilities is the path joint negative-log cost [shot,path].
    A path is present if its iteration count is positive; a zero-syndrome
    shortcut may instead be represented by path zero with zero work.
    Selection is first minimum joint cost among all original-detector-valid
    present paths, independent of augmented convergence. If none is valid,
    selected must be -1 and the default emitted candidate is path zero.
    """
    bits = np.asarray(bits)
    syn, obs = np.asarray(syndromes), np.asarray(truth)
    chosen, work, ns = np.asarray(selected), np.asarray(path_work), np.asarray(elapsed_ns)
    costs = np.asarray(probabilities)
    caps = np.asarray(path_caps)
    if bits.ndim != 3:
        raise ValueError('bits must have shot, path and basis axes')
    n, paths, width = bits.shape
    if (n < 1 or paths < 1 or width != h.shape[1] or logical.shape[1] != width
        or syn.shape != (n, h.shape[0]) or obs.shape != (n, logical.shape[0])
        or chosen.shape != (n,) or work.shape != (n, paths, 4) or ns.shape != (n,)
        or caps.shape != (paths,) or costs.shape != (n, paths)):
        raise ValueError('inconsistent evidence shapes')
    if (np.any((bits != 0) & (bits != 1)) or np.any((syn != 0) & (syn != 1))
        or np.any((obs != 0) & (obs != 1)) or np.any(work < 0) or np.any(ns < 0)
        or np.any(caps < 1) or np.any(work[:, :, 0] > caps)
        or np.any((work[:, :, 3] != 0) & (work[:, :, 3] != 1))
        or np.any(np.isnan(costs)) or np.any(chosen < -1) or np.any(chosen >= paths)):
        raise ValueError('invalid values in evidence')
    present = work[:, :, 0] > 0
    present[:, 0] = True
    if np.any(work[~present]) or np.any((~present) & np.any(bits != 0, axis=2)):
        raise ValueError('absent path carries candidate or work')
    flat = bits.reshape(n * paths, width)
    syndrome = np.asarray(h @ flat.T).T.reshape(n, paths, h.shape[0]) & 1
    valid = np.all(syndrome == syn[:, None, :], axis=2) & present
    # Replacing invalid scores with +infinity would lose valid infinite-cost
    # candidates, so select from the explicit valid indices instead.
    for shot in range(n):
        ids = np.flatnonzero(valid[shot])
        expected = int(ids[np.argmin(costs[shot, ids])]) if len(ids) else -1
        if int(chosen[shot]) != expected:
            raise ValueError(f'incorrect original-valid minimum-cost path at shot {shot}')
    emitted = np.where(chosen < 0, 0, chosen)
    correction = bits[np.arange(n), emitted]
    detector_wrong = np.any((np.asarray(h @ correction.T).T & 1) != syn, axis=1)
    logical_wrong = np.any((np.asarray(logical @ correction.T).T & 1) != obs, axis=1)
    return {'logical': logical_wrong, 'detector': detector_wrong,
            'block': logical_wrong | detector_wrong, 'selected': chosen,
            'iterations': work[:, :, 0].sum(axis=1),
            'message_ops': work[:, :, 1:3].sum(axis=(1, 2)), 'elapsed_ns': ns}
