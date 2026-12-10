"""Empirical tables in the order of Positional Redundancy in S-Box Tables."""

from decimal import Decimal, ROUND_HALF_UP
import statistics

from ..experiments.provenance import digest, output_record
from ..formats.text import write
from .benchmark import BACKENDS
from .format import QUERY_LABELS, present_body
from .tables import DISPLAY_NAMES


def setup_rows(timing):
    rows = {}
    for record in timing["records"]:
        name = record["name"]
        if name in rows:
            continue
        row = {"name": name}
        for backend in BACKENDS:
            setup = record["setup"][backend]
            row[backend + "_bytes"] = sum(
                setup[k]
                for k in (
                    "mapped_file_bytes",
                    "decoded_array_bytes",
                    "index_coordinates_capacity_bytes",
                    "bounds_bytes",
                )
            )
            row[backend + "_setup_us"] = setup["open_setup_ns"] / 1000 + setup["bounds_us"]
        rows[name] = row
    return list(rows.values())


def package_rows(timing, oxidd):
    cases = {(r["name"], r["query"]): r for r in oxidd["rows"]}
    rows = []
    for row in timing["rows"]:
        case = cases[row["name"], row["query"]]
        rows.append(
            {
                "name": row["name"],
                "query": row["query"],
                "oxidd_median_us": case["oxidd_median_us"],
                "oxidd_iqr_us": case["oxidd_iqr_us"],
                "oxidd_to_packed": case["oxidd_median_us"] / float(row["packed_us"]),
            }
        )
    return rows


def ablation_rows(records):
    return [
        {
            "name": r["name"],
            "query": r["query"],
            "matches": r["matches"],
            "on_us": r["with_pruning"]["median_us"],
            "off_us": r["without_pruning"]["median_us"],
            "on_calls": r["with_pruning"]["checked"],
            "off_calls": r["without_pruning"]["checked"],
            "pruned": r["with_pruning"]["pruned"],
        }
        for r in records
    ]


def ratio_rows(catalog, random, large, extra):
    samples = {r["n"]: r for r in random["rows"]}
    if large:
        ratios = [large["Random16"]["summary"]["ratio"], *(r["ratio"] for r in extra["rows"])]
        samples[16] = dict(
            count=len(ratios), min=min(ratios), median=statistics.median(ratios), max=max(ratios)
        )
    return [
        {**r, **{"random_" + k: samples[r["n"]][k] for k in ("count", "min", "median", "max")}}
        for r in catalog
    ]


def position_rows(data):
    rows = []
    for name in ("AES", "SKINNY_8", "CSS", "DryGASCON256"):
        r = data["results"][name]
        row = {
            "name": name,
            "states": r["original_states"],
            "factor": r["row_shuffle_ratio_median"],
            "below": r["original_rank_among_bases"],
            "bases": data["bases"],
        }
        for prefix, key in (("shuffle", "row_shuffle"), ("linear", "linear_bases")):
            row.update({prefix + "_" + k: r[key][k] for k in ("median", "min", "max")})
        rows.append(row)
    return rows


def integer(value):
    value = int(Decimal(str(value)).to_integral_value(rounding=ROUND_HALF_UP))
    return f"{value:,}" if value >= 10000 else str(value)


def amount(value, *, kib=False):
    if value < 1024 and not kib:
        return f"{value}~B"
    size = value / 1024
    digits = 1 if size >= 10 else 2
    return f"{size:.{digits}f}~KiB"


def rounded(value, digits):
    return str(Decimal(str(value)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def tex_cells(number, row):
    """Body rows used verbatim in the journal manuscript."""
    name = row.get("name", row.get("sbox"))
    display = DISPLAY_NAMES.get(name, name)
    if number == 3:
        return [row["a"], *(str(row[f"b{b}"]) for b in range(8))]
    if number == 4:
        return [
            name,
            *(
                cell
                for b in BACKENDS
                for cell in (integer(row[b + "_bytes"]), str(round(row[b + "_setup_us"])))
            ),
        ]
    if number == 5:
        label = QUERY_LABELS[row["query"]].replace("2 MSB input", "2 most significant input bits")
        return [
            label,
            *(
                integer(row[k])
                for k in ("present_results", "present_expanded", "aes_results", "aes_expanded")
            ),
        ]
    if number in (6, 7):
        label = "fixed input" if row["query"] == "fixed" else row["query"]
        cells = [f"{name}: {label}"]
        if number == 7:
            return cells + [
                f"{rounded(row['oxidd_median_us'], 1)} [{rounded(row['oxidd_iqr_us'], 1)}]",
                rounded(row["oxidd_to_packed"], 2),
            ]
        for b in BACKENDS:
            cells.append(
                f"{rounded(row[b + '_us'], 3)} [{rounded(row[b + '_iqr_us'], 3)}]"
            )
        return cells
    if number == 8:
        label = "fixed input" if row["query"] == "fixed" else row["query"]
        return [
            f"{name}: {label}",
            *(rounded(row[k], 2 if row[k] < 10 else 1) for k in ("on_us", "off_us")),
            *(integer(row[k]) for k in ("on_calls", "off_calls", "pruned")),
        ]
    if number == 9:
        symbol = r"\mathcal{L}" if row["table"] == "LAT" else r"\beta"
        label = (
            r"$|\mathrm{LAT}| \ge \mathcal{L}$"
            if row["table"] == "LAT"
            else r"$\mathrm{BCT} = \beta$"
        )
        return [
            label,
            name + " ($" + f"{symbol} = {row['threshold']}$)",
            *(integer(row[k]) for k in ("states", "results", "zero_expanded", "bound_expanded")),
        ]
    if number == 10:

        def ratio(k):
            return row[k].replace("–", "--").replace("—", "n/a")

        return [
            str(row["n"]),
            "1 (FI)" if row["n"] == 16 else str(row["sboxes"]),
            ratio("DDT"),
            f"{row['random_median']:.1f} [{row['random_min']:.1f}--{row['random_max']:.1f}]",
            ratio("LAT"),
            ratio("BCT"),
        ]
    if number in (11, 13):
        cells = [name, str(row["n"]), integer(row["delta"])]
        if number == 11:
            return cells + [
                integer(row["states"]),
                *(row[k].replace("—", "n/a") for k in ("DDT", "LAT", "BCT")),
            ]
        return cells + [row[k].replace(" ", "~") for k in ("graph", "dense", "bitmap")]
    if number == 12:

        def span(k):
            return f"{integer(row[k + '_median'])} [{integer(row[k + '_min'])}--{integer(row[k + '_max'])}]"

        factor = Decimal(str(row["factor"])).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
        return [
            display,
            integer(row["states"]),
            span("shuffle"),
            str(factor),
            span("linear"),
            f"{row['below']} of {row['bases']}",
        ]
    if number == 14:
        return [
            display,
            integer(row["states"]),
            amount(row["graph_bytes"]),
            f"{row['add_nodes']:,}",
            *(
                amount(row[k])
                for k in (
                    "add_packed_bytes",
                    "cudd_node_bytes",
                    "k2tree_bytes",
                    "k2raster_bytes",
                    "entropy_bytes",
                )
            ),
        ]
    if number == 15:
        kib = name not in ("PRESENT", "Ascon")
        return [
            display,
            *(
                cell
                for k in ("quaternary", "binary", "row_major")
                for cell in (integer(row[k]), amount(row[k + "_bytes"], kib=kib))
            ),
        ]
    raise ValueError(f"no journal row format for table {number}")


def export(folder, tables, data, large):
    paper = folder / "paper"
    paper.mkdir(exist_ok=True)
    timing = data["timing"]
    original = {t.number: t.rows for t in tables}
    storage = [
        {k: v for k, v in r.items() if k != "k2raster"} | {"k2raster_bytes": r["k2raster"]["bytes"]}
        for r in data["storage"]["rows"]
    ]
    rows = {
        2: (original[1], ["catalog.json"]),
        3: (original[2], ["catalog.json"]),
        4: (setup_rows(timing), ["timing.json"]),
        5: (original[3], ["queries.json"]),
        6: (timing["rows"], ["timing.json"]),
        7: (package_rows(timing, data["oxidd"]), ["timing.json", "oxidd.json"]),
        8: (ablation_rows(data["ablation"]["rows"]), ["ablation.json"]),
        9: (data["queries"]["pruning"], ["queries.json"]),
        10: (
            ratio_rows(original[6], data["random"], large, data.get("random16")),
            ["catalog.json", "random.json"] + (["random16.json"] if large else []),
        ),
        11: (original[7], ["catalog.json"]),
        12: (position_rows(data["position"]), ["position.json"]),
        13: (original[8], ["catalog.json"]),
        14: (storage, ["storage.json"]),
        15: (data["variants"]["rows"], ["variants.json"]),
    }
    index = [{"table": 1, "source": "literature comparison in the manuscript"}]
    for number, (values, files) in rows.items():
        path = paper / f"table-{number:02}.csv"
        with path.open("w") as stream:
            write(values, stream)
        outputs = [output_record(path, folder)]
        path = path.with_suffix(".tex")
        with path.open("w") as stream:
            if number == 2:
                present_body(next(t for t in tables if t.number == 1), stream)
            else:
                for row in values:
                    print(" & ".join(tex_cells(number, row)), r"\\", file=stream)
        outputs.append(output_record(path, folder))
        inputs = [
            {"path": name, "source": "run", "sha256": digest(folder / name)} for name in files
        ]
        if large and number in (10, 11, 13):
            names = ("FI:0000", "Random16") if number == 10 else ("FI:0000", "Midori64:0000")
            inputs.extend(
                {"large_input": name, "outputs": large[name]["outputs"]} for name in names
            )
        index.append({"table": number, "inputs": inputs, "outputs": outputs})
    return index
