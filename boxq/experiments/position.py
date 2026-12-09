"""Row-histogram and linear-coordinate controls for positional sharing."""

import statistics

import numpy as np

from ..core import catalog
from ..core.tables import compute
from ..core.automaton import TableAutomaton


def coordinate_map(rng, bits):
    """Images of the integers under a uniform invertible binary matrix."""
    n = bits.shape[1]
    weights = 1 << np.arange(n)
    while True:
        matrix = rng.integers(0, 2, size=(n, n), dtype=np.int64)
        images = ((bits @ matrix.T) % 2) @ weights
        if np.unique(images).size == len(bits):
            return images


def aes_inversion():
    # Undo the output affine map in the AES S-box to recover field inversion.
    inverse = {}
    for x in range(256):
        value = x ^ 0x63
        for shift in range(1, 5):
            value ^= ((x << shift) | (x >> (8 - shift))) & 255
        inverse[value] = x
    return [inverse[y] for y in catalog.lookup("AES")]


def run(*, seed=2026, shuffles=200, bases=1000):
    rng = np.random.default_rng(seed)
    results = {}
    for name in ("AES", "SKINNY_8", "CSS", "DryGASCON256"):
        lookup = catalog.lookup(name)
        n = lookup.n
        matrix = compute(lookup)
        bits = (np.arange(len(lookup))[:, None] >> np.arange(n)) & 1

        def states(table):
            return TableAutomaton.from_rows(table, n).num_states()

        original = states(matrix)
        shuffled, coordinates = [], []
        for _ in range(shuffles):
            control = matrix.copy()
            for row in control[1:]:
                rng.shuffle(row)
            shuffled.append(states(control))
        for _ in range(bases):
            rows, cols = coordinate_map(rng, bits), coordinate_map(rng, bits)
            coordinates.append(states(matrix[np.ix_(rows, cols)]))

        def summary(counts):
            return {
                "median": statistics.median(counts),
                "min": min(counts),
                "max": max(counts),
                "samples": len(counts),
            }

        results[name] = {
            "n": n,
            "original_states": original,
            "row_shuffle": summary(shuffled),
            "linear_bases": summary(coordinates),
            "row_shuffle_ratio_median": statistics.median(shuffled) / original,
            "original_rank_among_bases": sum(count < original for count in coordinates),
        }
        if name == "AES":
            results[name]["gf_inversion_states"] = states(compute(aes_inversion()))
    return {"seed": seed, "shuffles": shuffles, "bases": bases, "results": results}
