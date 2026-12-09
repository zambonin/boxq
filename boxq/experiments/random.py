"""Exhaustive and sampled random-permutation baselines with retained inputs."""

from itertools import permutations
import statistics

import numpy as np

from ..core.tables import compute
from ..core.automaton import TableAutomaton
from .provenance import lookup_digest


def run(*, widths=range(3, 10), seed=2026):
    """Enumerate width three and draw 200 permutations at each higher width."""
    widths = tuple(sorted(set(widths)))
    if set(widths) - set(range(3, 10)):
        raise ValueError("small random widths must be 3..9")
    rng = np.random.default_rng(seed)
    rows = []
    for n in range(3, max(widths, default=3) + 1):
        count = 40320 if n == 3 else 200
        inputs = (
            permutations(range(8))
            if n == 3
            else (rng.permutation(1 << n).tolist() for _ in range(count))
        )
        samples = []
        for index, values in enumerate(inputs):
            if n not in widths:
                continue
            states = TableAutomaton.from_rows(compute(list(values), "DDT"), n).num_states()
            samples.append(
                {
                    "sample": index,
                    "input": list(values),
                    "input_sha256": lookup_digest(values),
                    "states": states,
                    "ratio": (1 << (2 * n)) / states,
                }
            )
        if samples:
            ratios = [s["ratio"] for s in samples]
            rows.append(
                {
                    "n": n,
                    "seed": None if n == 3 else seed,
                    "rng": "exhaustive lexicographic" if n == 3 else "NumPy PCG64",
                    "samples": samples,
                    "count": count,
                    "median": statistics.median(ratios),
                    "q1": float(np.quantile(ratios, 0.25)),
                    "q3": float(np.quantile(ratios, 0.75)),
                    "min": min(ratios),
                    "max": max(ratios),
                }
            )
    return {"rows": rows, "seed": seed, "stream": "one sequential PCG64 stream through widths 4..9"}


def large_samples(folder, *, seeds=range(2027, 2032), partition_mib=128):
    """Measure additional 16-bit permutations without retaining their graphs."""
    from pathlib import Path
    from tempfile import TemporaryDirectory

    from ..native.build import build

    rows = []
    for seed in seeds:
        values = np.random.default_rng(seed).permutation(65536).tolist()
        with TemporaryDirectory(dir=folder) as tmp:
            record = build(values, "DDT", Path(tmp) / "graph.qnf", partition_mib=partition_mib)
        rows.append(
            {
                "seed": seed,
                "input_sha256": lookup_digest(values),
                "states": record["states"],
                "ratio": 2**32 / record["states"],
                "build_seconds": record["build_seconds"],
            }
        )
    return {"rows": rows, "rng": "NumPy PCG64", "verification": "construction only"}
