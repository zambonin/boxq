"""Compare both pruning policies with direct matrix predicates."""

from dataclasses import replace

import numpy as np

from ..core.automaton import TableAutomaton
from ..core.tables import compute
from ..core.traversal import evaluate_detailed
from ..analysis.queries import presets

COUNTER_POLICY = (
    "distinct non-pruned (table_state, query_state, depth), including rejected final states"
)


def pruning_rows(entries):
    rows = []
    for kind in ("LAT", "BCT"):
        for name, lookup in entries:
            matrix = compute(lookup, kind)
            n = (len(matrix) - 1).bit_length()
            _, zero_query, mask, threshold = presets(matrix, kind)[0]
            strong = (
                (lambda lo, hi: max(abs(lo), abs(hi)) >= threshold)
                if kind == "LAT"
                else (lambda lo, hi: hi >= threshold)
            )
            bound_query = replace(zero_query, possible=strong)
            graph = TableAutomaton(matrix, n)
            expected = {(int(a), int(b), int(matrix[a, b])) for a, b in np.argwhere(mask)}
            expanded = []
            for query in (zero_query, bound_query):
                hits, stats = evaluate_detailed(graph, query)
                if len(hits) != len(expected) or set(hits) != expected:
                    raise RuntimeError("pruned traversal differs from the dense predicate")
                expanded.append(stats["expanded_product_states"])
            rows.append(
                {
                    "table": kind,
                    "sbox": name,
                    "threshold": threshold,
                    "states": graph.num_states(),
                    "results": len(expected),
                    "expanded": expanded[0],
                    "zero_expanded": expanded[0],
                    "bound_expanded": expanded[1],
                }
            )
    return rows


def illustrative_rows(entries):
    """Retain the dense-mask-checked counts and traversal counters."""
    from ..analysis.queries import query_summary

    return list(query_summary(entries, ("DDT",)))
