"""Scientific producers and archival failure paths beyond CLI formatting."""

import hashlib

import numpy as np
import pytest

from boxq.core.catalog import lookup, select
from boxq.core.automaton import TableAutomaton
from boxq.core.tables import compute
from boxq.experiments.properties import degree
from boxq.experiments.query_checks import illustrative_rows, pruning_rows
from boxq.experiments.records import large_records
from boxq.experiments.provenance import write_json
from boxq.experiments.variants import rows
from boxq.paper.benchmark import measure_table4


@pytest.mark.parametrize(
    "kind,identity_digest,permuted_digest,states",
    [
        ("DDT", "a07202d4af41fd87", "f948b97322a2c10f", (7, 46)),
        ("LAT", "cdbd5cb363e52039", "379b33f5d22afbac", (7, 74)),
        ("BCT", "25c008791537782e", "45dc16f82153b076", (9, 75)),
    ],
)
def test_dense_tables_and_state_counts(kind, identity_digest, permuted_digest, states):
    permutations = (list(range(8)), np.random.default_rng(17).permutation(16).tolist())
    for values, digest, count in zip(permutations, (identity_digest, permuted_digest), states):
        matrix = compute(values, kind)
        assert hashlib.sha256(matrix.astype("<i4").tobytes()).hexdigest().startswith(digest)
        assert (
            TableAutomaton.from_rows(matrix, (len(values) - 1).bit_length()).num_states() == count
        )


def test_queries_include_rejected_final_states():
    entries = select(("PRESENT", "AES"))
    counts = {(r["name"], r["query"]): r["expanded"] for r in illustrative_rows(entries)}
    assert counts["PRESENT", "impossible"] == 11
    assert counts["AES", "impossible"] == 135
    assert [(r["zero_expanded"], r["bound_expanded"]) for r in pruning_rows(entries)] == [
        (53, 34),
        (17098, 3373),
        (43, 8),
        (5459, 1255),
    ]


def test_variant_and_degree_landmarks():
    result = rows(select(("PRESENT", "CSS")))
    assert [(r["quaternary"], r["binary"], r["row_major"]) for r in result] == [
        (39, 84, 50),
        (240, 470, 291),
    ]
    assert degree(list(range(16)))["algebraic_degree"] == 1
    assert degree(lookup("PRESENT"))["algebraic_degree"] == 3
    assert degree(lookup("AES"))["algebraic_degree"] == 7


def test_oxidd_composite_count():
    from boxq.experiments.oxidd import run_case
    from boxq.paper.benchmark import paper_cases

    matrix = compute(lookup("PRESENT"))
    label, _, mask, threshold = next(case for case in paper_cases(matrix) if case[0] == "composite")
    row = run_case(matrix, 4, "PRESENT", label, int(mask.sum()), threshold, repeats=2)
    assert row["matches"] == int(mask.sum())
    assert len(row["samples_us"]) == 2
    assert row["oxidd_inner_nodes"] > 0


def test_incomplete_large_job_is_not_reusable(tmp_path):
    write_json(
        tmp_path / "fi-0000.json",
        {
            "producer": {"schema": "boxq-reproduction-v1"},
            "name": "FI:0000",
            "status": "complete",
            "construction": {"verification": {"all_rows": False, "cells": 3 * 65536}},
        },
    )
    with pytest.raises(ValueError, match="incomplete"):
        large_records(tmp_path)


def test_disk_samples_distinguish_existing_outputs_from_build_space(tmp_path):
    from boxq.experiments.large import sampled_disk

    (tmp_path / "prior.qnf").write_bytes(b"a" * 8192)
    with sampled_disk(tmp_path) as disk:
        (tmp_path / "new.qdd").write_bytes(b"b" * 1024)
    assert disk["initial_bytes"] >= 8192
    assert disk["peak_added_bytes"] >= 1024
    assert disk["peak_bytes"] == max(r["bytes"] for r in disk["samples"])


def test_old_random_experiment_is_not_reused_for_the_revised_paper(tmp_path):
    from boxq.experiments.reproduce import obtain

    write_json(
        tmp_path / "random.json",
        {
            "producer": {"schema": "boxq-reproduction-v1"},
            "seed": 1,
            "rows": [],
        },
    )
    with pytest.raises(ValueError, match="does not cover"):
        obtain("random", tmp_path, tmp_path)


def test_direct_access_components_for_sea():
    from boxq.experiments.storage import rows as storage

    (row,) = storage(select(("SEA",)))
    assert (row["states"], row["add_nodes"], row["add_packed_bytes"]) == (9, 14, 18)
    assert (row["k2tree_bytes"], row["k2raster"]["bytes"], row["entropy_bytes"]) == (11, 46, 8)


def test_table_ratio_includes_all_six_large_samples():
    from boxq.paper.revision import ratio_rows

    large = {"Random16": {"summary": {"ratio": 4.0}}}
    extra = {"rows": [{"ratio": n} for n in (1.0, 8.0, 5.0, 7.0, 6.0)]}
    (row,) = ratio_rows([{"n": 16}], {"rows": []}, large, extra)
    assert (row["random_count"], row["random_min"], row["random_median"], row["random_max"]) == (
        6,
        1.0,
        5.5,
        8.0,
    )


def test_archival_benchmark_sink(fake_benchmark):
    records = []
    table = measure_table4(repeats=2, records=records)
    assert "retained" in table.note
    assert all(options["records"] is records for _, _, options in fake_benchmark)
    assert all(r["packed_iqr_us"] == "0.020" for r in table.rows)


def test_experiment_command_returns_no_exit_payload(tmp_path):
    # The console script passes main()'s result to sys.exit; None means status 0.
    from boxq.cli.main import main

    assert (
        main(["experiment", "compression", "--names", "PRESENT", "--output-dir", str(tmp_path)])
        is None
    )
    assert (tmp_path / "compression.json").is_file()
