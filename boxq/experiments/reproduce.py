"""Archive paper tables, supporting experiments and per-result provenance.

run() orchestrates producers and paper.tables renders their results.
Reused records retain their original producer identity and timing environment.
"""

from pathlib import Path

from ..core.catalog import data_path
from ..paper.tables import PaperTable, generate
from ..paper.revision import export
from ..paper.format import write
from ..paper.examples import example_numbers
from .commands import execute
from .provenance import identity, write_json, digest, output_record
from .records import read, large_records


def obtain(kind, folder, reuse, **options):
    prior = Path(reuse) / (kind + ".json") if reuse else None
    if not prior or not prior.is_file():
        return execute(kind, folder, **options)
    data = read(prior)
    if kind == "random":
        counts = [(r["n"], r["count"], len(r["samples"])) for r in data["rows"]]
        valid = data.get("seed") == 2026 and counts == [
            (3, 40320, 40320),
            *((n, 200, 200) for n in range(4, 10)),
        ]
    elif kind == "random16":
        valid = [r["seed"] for r in data["rows"]] == list(range(2027, 2032))
    elif kind == "position":
        valid = (data.get("seed"), data.get("shuffles"), data.get("bases")) == (2026, 200, 1000)
    elif kind == "catalog":
        valid = data.get("names") == 288 and all(r.get("cells_verified") for r in data["rows"])
    else:
        valid = True
    if not valid:
        raise ValueError(f"{prior} does not cover the paper experiment; rerun without --reuse")
    write_json(folder / (kind + ".json"), data)
    return data


def benchmark_results(folder, reuse, *, repeats, cpu):
    # Table 7 divides the OxiDD median by the packed median from the same run.
    kinds = ("timing", "oxidd", "ablation")
    if reuse and not all((Path(reuse) / f"{kind}.json").is_file() for kind in kinds):
        reuse = None
    return {kind: obtain(kind, folder, reuse, repeats=repeats, cpu=cpu) for kind in kinds}


def run(folder, *, small_only=False, large_folder=None, reuse=None, repeats=15, cpu=None):
    if small_only and large_folder:
        raise ValueError("choose --small-only or --large-results")
    if not 1 <= repeats <= 1000:
        raise ValueError("repeats must be 1..1000")
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    producer = identity()
    if cpu is None:
        import os

        cpu = min(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None
    datasets = {}
    for kind in ("catalog", "random", "present", "position"):
        datasets[kind] = obtain(kind, folder, reuse, repeats=repeats, cpu=cpu)
    datasets.update(benchmark_results(folder, reuse, repeats=repeats, cpu=cpu))
    for kind in (
        "variants",
        "compression",
        "queries",
        "storage",
        "cross-table",
        "construction",
    ):
        datasets[kind] = execute(kind, folder, repeats=repeats, cpu=cpu)
    large = {}
    if not small_only:
        if large_folder:
            large = large_records(large_folder)
        else:
            from .large import run as build_large

            large_folder = folder / "large"
            large = build_large(large_folder)
        datasets["random16"] = obtain("random16", folder, reuse)
        datasets["midori-queries"] = execute(
            "midori-queries", folder, large_folder=large_folder, repeats=repeats, cpu=cpu
        )
    tables = generate(
        range(1, 10),
        without_fi=small_only,
        stats_rows=datasets["catalog"]["rows"],
        random_results=datasets["random"],
        large_results=large,
        timing=PaperTable(4, datasets["timing"]["rows"], datasets["timing"]["note"]),
    )
    dependencies = {
        1: ("catalog",),
        2: ("catalog",),
        3: ("queries",),
        4: ("timing",),
        5: ("queries",),
        6: ("catalog", "random"),
        7: ("catalog",),
        8: ("catalog",),
        9: ("variants",),
    }
    manifest = {
        "schema": "boxq-reproduction-v1",
        "producer": producer,
        "scope": "small-only" if small_only else "complete paper experiments",
        "requested_repeats": repeats,
        "requested_cpu": cpu,
        "catalog": {"path": str(data_path()), "sha256": digest(data_path())},
        "results": [],
        "paper_tables": export(folder, tables, datasets, large),
    }
    for table in tables:
        outputs = []
        for fmt in ("csv", "tex", "dkvp"):
            path = folder / f"table-{table.number}.{fmt}"
            with path.open("w") as stream:
                write(table, stream, format=fmt)
            outputs.append(output_record(path, folder))
        inputs = [
            output_record(folder / (kind + ".json"), folder) for kind in dependencies[table.number]
        ]
        if table.number in (6, 7, 8):
            inputs.extend(
                {
                    "name": name,
                    "input_sha256": record["input_sha256"],
                    "producer": record["producer"],
                    "summary": record["summary"],
                    "record": str(
                        Path(large_folder).resolve() / (name.lower().replace(":", "-") + ".json")
                    ),
                    "record_sha256": digest(
                        Path(large_folder) / (name.lower().replace(":", "-") + ".json")
                    ),
                }
                for name, record in large.items()
            )
        manifest["results"].append(
            {
                "table": table.number,
                "command": f"boxq reproduce --output-dir {folder}"
                + (" --small-only" if small_only else f" --large-results {large_folder}")
                + (f" --reuse {Path(reuse).resolve()}" if reuse else "")
                + f" --repeats {repeats}"
                + (f" --cpu {cpu}" if cpu is not None else ""),
                "producer": producer,
                "inputs": inputs,
                "outputs": outputs,
                "computation_producers": {
                    kind: datasets[kind]["producer"] for kind in dependencies[table.number]
                },
            }
        )
    write_json(
        folder / "numbers.json",
        {"producer": producer, "rows": list(example_numbers(fi_record=large.get("FI:0000")))},
    )
    manifest["supporting_results"] = [
        output_record(folder / (name + ".json"), folder) for name in (*datasets, "numbers")
    ]
    write_json(folder / "manifest.json", manifest)
    print(f"wrote {folder / 'manifest.json'}")
    return manifest
