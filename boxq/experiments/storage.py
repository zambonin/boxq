"""Direct-access payloads and zeroth-order entropy of the normalized DDT."""

import math

import numpy as np

from ..analysis.reports import payload_sizes
from ..core.automaton import TableAutomaton
from ..core.tables import compute
from ..formats._bits import signed_width
from .variants import nodes, vector


def entropy_bits(counts):
    total = sum(counts)
    return sum(count * math.log2(total / count) for count in counts if count)


def dac_size(deltas):
    """Fixed-width DAC chunks, each with a continuation bit; omit rank indexes."""
    if not deltas:
        return 0, None
    values, counts = np.unique(np.concatenate(deltas), return_counts=True)
    if not len(values):
        return 0, None
    widths = np.array([max(1, int(v).bit_length()) for v in values])
    return min((int(counts @ ((widths + b - 1) // b)) * (b + 1), b) for b in range(1, 17))


def quadrants(matrix):
    """Account for the nonzero-pattern tree and min/max raster on the same grid."""
    low = high = matrix
    tree_bits = raster_bitmap = 0
    max_deltas, min_deltas = [], []
    while len(high) > 1:
        side = len(high) // 2
        shape = (side, 2, side, 2)
        lows, highs = low.reshape(shape), high.reshape(shape)
        low, high = lows.min(axis=(1, 3)), highs.max(axis=(1, 3))
        tree_bits += 4 * int(np.count_nonzero(high))
        split = (low != high)[:, None, :, None]
        max_deltas.append((high[:, None, :, None] - highs)[np.broadcast_to(split, shape)])
        # Cell-level children have no split flag or minimum delta.
        if len(high) < len(matrix) // 2:
            raster_bitmap += 4 * int(np.count_nonzero(split))
            min_deltas.append((lows - low[:, None, :, None])[lows != highs])
    max_bits, max_chunk = dac_size(max_deltas)
    min_bits, min_chunk = dac_size(min_deltas)
    return tree_bits, {
        "T_bits": raster_bitmap,
        "Lmax_bits": max_bits,
        "Lmin_bits": min_bits,
        "Lmax_entries": sum(a.size for a in max_deltas),
        "Lmin_entries": sum(a.size for a in min_deltas),
        "Lmax_chunk": max_chunk,
        "Lmin_chunk": min_chunk,
        "bytes": (64 + raster_bitmap + max_bits + min_bits + 7) // 8,
    }


def rows(entries):
    result = []
    for name, lookup in entries:
        matrix = compute(lookup)
        values, counts = np.unique(matrix, return_counts=True)
        hist = dict(zip(map(int, values), map(int, counts)))
        states = TableAutomaton.from_rows(matrix, lookup.n).num_states()
        sizes = payload_sizes(lookup.n, states, hist)
        add = nodes(vector(matrix), arity=2, full=True)
        terminals = len(values)
        add_bits = (add - terminals) * (
            (2 * lookup.n - 1).bit_length() + 2 * (add - 1).bit_length()
        )
        add_bits += terminals * signed_width(list(hist))
        tree_bits, raster = quadrants(matrix)
        positive = [value for value in hist if value]
        tree_bits += len(positive) * signed_width(positive)
        tree_bits += (matrix.size - hist.get(0, 0)) * max(0, len(positive) - 1).bit_length()
        result.append(
            {
                "name": name,
                "states": states,
                **sizes,
                "add_nodes": add,
                "add_packed_bytes": (add_bits + 7) // 8,
                "cudd_node_bytes": 32 * add,
                "k2tree_bytes": (tree_bits + 7) // 8,
                "k2raster": raster,
                "entropy_bytes": math.ceil(entropy_bits(list(hist.values())) / 8),
            }
        )
    return result
