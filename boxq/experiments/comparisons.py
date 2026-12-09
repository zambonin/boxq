"""Checked product counts, construction timings and value-bound ablations."""

import json
from pathlib import Path
import statistics
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

from ..analysis.layouts import affinity, layout_files
from ..core import catalog
from ..core.automaton import TableAutomaton
from ..core.query import make
from ..core.tables import compute, ddt_row
from ..core.traversal import count_compare
from ..native.build import build
from ..native.table import NativeQuery, NativeTable
from ..paper.benchmark import CASES, paper_cases, paper_queries
from .provenance import digest
from .storage import entropy_bits


def cross_table():
    names = ("PRESENT", "Noekeon")
    matrices = {name: compute(catalog.lookup(name)) for name in names}
    graphs = {name: TableAutomaton.from_rows(matrix, 4) for name, matrix in matrices.items()}
    rows = []
    for left, right in (names, names[::-1]):
        stats = {}
        count = count_compare(
            graphs[left], graphs[right], "left-only", query=make(4, "DDT"), stats=stats
        )
        expected = np.count_nonzero((matrices[left][1:] != 0) & (matrices[right][1:] == 0))
        if count != expected:
            raise ValueError("cross-table count disagrees with dense support difference")
        rows.append({"left": left, "right": right, "count": count, **stats})
    return {"rows": rows}


def construction():
    rows = []
    for name in dict(CASES):
        lookup = catalog.lookup(name)
        python, native = [], []
        for _ in range(5):
            start = perf_counter()
            graph = TableAutomaton(compute(lookup), lookup.n)
            python.append(perf_counter() - start)
            with TemporaryDirectory() as tmp:
                result = build(lookup, "DDT", Path(tmp) / "table.qnf")
            if graph.num_states() != result["states"]:
                raise ValueError(f"construction state count differs for {name}")
            native.append(result["build_seconds"])
        rows.append(
            {
                "name": name,
                "states": graph.num_states(),
                "python_constructor_s": statistics.median(python),
                "native_build_s": statistics.median(native),
                "python_samples_s": python,
                "native_samples_s": native,
            }
        )
    return {"rows": rows}


def pruning_counts(path, n, query, expected, repeats):
    if not 1 <= repeats <= 1000:
        raise ValueError("repeats must be 1..1000")
    row = {"matches": expected}
    for bounds in (True, False):
        with NativeTable(path, variant="mapped") as table, NativeQuery(query, n) as compiled:
            prep = table.value_bounds()["preprocessing_ns"] if bounds else 0
            samples = []
            for i in range(repeats + 1):
                record = table.run(compiled, mode="count", bounds=bounds)
                if record["count"] != expected:
                    raise ValueError(f"expected {expected} matches, got {record['count']}")
                if i:
                    samples.append(record["elapsed_ns"] / 1000)
            row["with_pruning" if bounds else "without_pruning"] = {
                "median_us": statistics.median(samples),
                "samples_us": samples,
                "checked": record["checked"],
                "pruned": record["pruned"],
                "accepted_shortcuts": record["accepted_shortcuts"],
                "plan": record.get("plan_name"),
                "bounds_preprocessing_ms": prep / 1e6,
                "open_setup_ms": table.info()["open_setup_ns"] / 1e6,
            }
    return row


def ablation(repeats, cpu):
    rows = []
    with affinity(cpu):
        for name in dict(CASES):
            lookup = catalog.lookup(name)
            matrix = compute(lookup)
            with TemporaryDirectory() as tmp:
                path = layout_files(matrix, Path(tmp), {"graph"})["graph"]
                for label, query, mask, _ in paper_cases(matrix):
                    if (name, label) in CASES:
                        row = pruning_counts(
                            path, lookup.n, query, int(np.count_nonzero(mask)), repeats
                        )
                        rows.append({"name": name, "query": label, **row})
    return {"rows": rows, "warmups": 1, "repeats": repeats}


def midori_queries(folder, repeats, cpu):
    folder = Path(folder)
    record = json.loads((folder / "midori64-0000.json").read_text())
    lookup_file = folder / "midori64-0000.lookup.json"
    packed = folder / "midori64-0000.qdd"
    hashes = {item["path"]: item["sha256"] for item in record["outputs"]}
    check = record["construction"]["verification"]
    if (
        record["name"] != "Midori64:0000"
        or record["status"] != "complete"
        or not check["all_rows"]
        or check["cells"] != 2**32
        or any(digest(p) != hashes[p.name] for p in (lookup_file, packed))
    ):
        raise ValueError("expected a fully verified Midori64 build and matching payload")
    values = np.asarray(json.loads(lookup_file.read_text()), dtype=np.int64)
    size = len(values)
    x = np.arange(size)
    weight = np.array([i.bit_count() for i in range(size)])
    hist = {int(k): v for k, v in record["metrics"]["histogram_all_normalized_coordinates"].items()}
    maximum = max(hist)
    queries = paper_queries(16, maximum)
    threshold = queries["composite"][1]

    def row(a):
        result = ddt_row(values, x, a, size)
        if a == 0:
            result[0] = 0
        return result

    expected = {
        "fixed": int(np.count_nonzero(row(5))),
        "extremal": hist[maximum],
        "truncated": sum(int(np.count_nonzero(row(a))) for a in range(3 * size // 4, size)),
        "composite": sum(
            int(np.count_nonzero((row(a) >= threshold) & (weight <= 4 - weight[a])))
            for a in np.flatnonzero(weight <= 4)
        ),
    }
    with affinity(cpu):
        row_samples = []
        for iteration in range(repeats + 1):
            start = perf_counter()
            count = int(np.count_nonzero(row(5)))
            elapsed = (perf_counter() - start) * 1e6
            if count != expected["fixed"]:
                raise ValueError("fixed-row count changed between repetitions")
            if iteration:
                row_samples.append(elapsed)
        rows = [
            {"query": label, **pruning_counts(packed, 16, query, expected[label], repeats)}
            for label, (query, _) in queries.items()
        ]
    return {
        "rows": rows,
        "input_sha256": record["input_sha256"],
        "qdd_bytes": packed.stat().st_size,
        "maximum": maximum,
        "threshold": threshold,
        "fixed_row_median_us": statistics.median(row_samples),
        "fixed_row_samples_us": row_samples,
        "warmups": 1,
        "repeats": repeats,
        "entropy_bits": entropy_bits(hist.values()),
    }
