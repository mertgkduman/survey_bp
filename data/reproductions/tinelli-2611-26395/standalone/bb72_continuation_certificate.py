"""Bounded exact search for a cheaper candidate with a different logical prediction."""

import math


class ExtendedLogicalCertificate:
    """Search the original categorical model with a conservative likelihood bound.

    Every nonempty residual detector word requires some remaining state to touch one
    of its set bits. Enumerating only states incident to that bit is exhaustive.
    An exhausted work budget leaves a shot uncertified.
    """

    def __init__(self, base, detectors=432, max_visits=12000):
        self.base = base
        self.max_visits = max_visits
        self.incidence = [[] for _ in range(detectors)]
        for entry in base.entries:
            support = entry[2]
            while support:
                bit = support & -support
                self.incidence[bit.bit_length()-1].append(entry)
                support ^= bit
        self.null_logical_pairs = []
        for states in base.singles.values():
            for index, (cost, owner, logical) in enumerate(states):
                for other_cost, other_owner, other_logical in states[:index]:
                    if owner != other_owner and logical != other_logical:
                        self.null_logical_pairs.append((cost+other_cost, owner, other_owner))
        self.null_logical_pairs.sort()

    def same_logical(self, syndrome, logical, total):
        bound = total-self.base.zero_cost+self.base.margin
        if bound < self.base.min_triple:
            return self.base.same_logical(syndrome, logical, total)
        minimum = self.base.min_cost
        if not math.isfinite(bound) or minimum <= 0. or bound > 6*minimum:
            return False
        visited = 0

        def exists_different(residual, required_logical, remaining, owners):
            nonlocal visited
            visited += 1
            if visited > self.max_visits:
                return True
            if not residual and required_logical:
                return True
            if remaining < minimum:
                return False
            if any(value != required_logical and owner not in owners and cost <= remaining
                   for cost, owner, value in self.base.singles.get(residual, ())):
                return True
            if remaining < 2*minimum:
                return False
            if not residual and remaining < 3*minimum:
                for cost, left, right in self.null_logical_pairs:
                    if cost > remaining:
                        break
                    if left not in owners and right not in owners:
                        return True
                return False
            pool = self.base.entries
            bits = residual
            while bits:
                bit = bits & -bits
                candidates = self.incidence[bit.bit_length()-1]
                if len(candidates) < len(pool):
                    pool = candidates
                bits ^= bit
            for cost, owner, word, value in pool:
                if cost+minimum > remaining:
                    break
                if owner not in owners and exists_different(
                        residual^word, required_logical^value, remaining-cost, owners+(owner,)):
                    return True
            return False

        return not exists_different(syndrome, logical, bound, ())
