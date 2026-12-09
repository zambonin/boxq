"""Compare the four paper queries with fresh OxiDD managers and exact model counts."""

import statistics
import time

import numpy as np
import oxidd
from oxidd.bdd import BDDManager

from ..analysis.layouts import affinity
from ..core import catalog
from ..core.tables import compute
from ..paper.benchmark import CASES, paper_cases
from .variants import vector


def build_forest(matrix, n):
    """Return (manager, {value: BDD}) and the construction time in seconds."""
    t0 = time.perf_counter()
    m = BDDManager(1 << 22, 1 << 20, 1)
    m.add_vars(2 * n)
    var = [m.var(i) for i in range(2 * n)]  # level i = i-th bit of the interleaved word
    vec = vector(matrix)
    classes = {}
    for v in np.unique(vec):
        if v == 0:
            continue
        ids = (vec == v).astype(np.int64)  # 0 = false, 1 = true
        funcs = [m.false(), m.true()]
        level = 2 * n
        while len(ids) > 1:
            level -= 1
            pairs = ids.reshape(-1, 2)
            uniq, inv = np.unique(pairs, axis=0, return_inverse=True)
            new_funcs = []
            for lo, hi in uniq:
                new_funcs.append(var[level].ite(funcs[hi], funcs[lo]) if lo != hi else funcs[lo])
            funcs = new_funcs
            ids = inv.reshape(-1)
        classes[int(v)] = funcs[0]
    return m, classes, time.perf_counter() - t0


def weight_at_most(m, nvars, w):
    """BDD of words with at most w ones (bottom-up counter)."""
    layer = [m.true()] * (w + 2)
    layer[w + 1] = m.false()
    for i in range(nvars - 1, -1, -1):
        x = m.var(i)
        new = []
        for used in range(w + 2):
            if used > w:
                new.append(m.false())
            else:
                new.append(x.ite(layer[min(used + 1, w + 1)], layer[used]))
        layer = new
    return layer[0]


def a_bits(m, n, value):
    """Cube fixing every input bit a_i to the bits of value."""
    f = m.true()
    for i in range(n):  # a_{n-1-i} sits at level 2i
        bit = (value >> (n - 1 - i)) & 1
        f = f & (m.var(2 * i) if bit else ~m.var(2 * i))
    return f


def run_case(matrix, n, name, label, expected, threshold, repeats):
    samples, construction_times = [], []
    for iteration in range(repeats + 1):
        manager, classes, build_seconds = build_forest(matrix, n)
        inner_nodes = manager.num_inner_nodes()
        if label == "fixed":
            word = a_bits(manager, n, 5)
        elif label == "truncated":
            word = manager.var(0) & manager.var(2)
        elif label == "composite":
            word = weight_at_most(manager, 2 * n, 4)
        else:
            word = manager.true()
        keep = [node for value, node in classes.items() if value >= (threshold or 1)]
        start = time.perf_counter_ns()
        selected = manager.false()
        for node in keep:
            selected = selected | node
        matches = (selected & word).sat_count(2 * n)
        elapsed = time.perf_counter_ns() - start
        if matches != expected:
            raise ValueError(f"OxiDD counted {matches} cells, expected {expected}")
        if iteration:
            samples.append(elapsed / 1000)
            construction_times.append(build_seconds)
    q1, q3 = np.quantile(samples, [0.25, 0.75])
    return {
        "name": name,
        "query": label,
        "matches": expected,
        "samples_us": samples,
        "oxidd_median_us": statistics.median(samples),
        "oxidd_iqr_us": float(q3 - q1),
        "oxidd_build_median_s": statistics.median(construction_times),
        "oxidd_inner_nodes": inner_nodes,
        "value_classes": len(classes),
    }


def run(repeats, cpu):
    if not 1 <= repeats <= 1000:
        raise ValueError("repeats must be 1..1000")
    rows = []
    with affinity(cpu):
        for name in dict(CASES):
            lookup = catalog.lookup(name)
            matrix = compute(lookup)
            for label, _, mask, threshold in paper_cases(matrix):
                if (name, label) in CASES:
                    rows.append(
                        run_case(matrix, lookup.n, name, label, int(mask.sum()), threshold, repeats)
                    )
    return {"oxidd_version": oxidd.__version__, "repeats": repeats, "warmups": 1, "rows": rows}
