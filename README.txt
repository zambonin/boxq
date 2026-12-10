boxq
====

boxq represents S-box difference distribution, linear approximation and
boomerang connectivity tables as quaternary decision diagrams. Use it to
count or list table entries that satisfy bit, weight and value constraints.

Getting started
---------------

Run these commands from the checkout with uv and a C++17 compiler installed:

    uv run --frozen boxq generate-sboxes
    uv run --frozen boxq matrix PRESENT -f csv
    uv run --frozen boxq query AES --max-weight 4 --at-least 2
    uv run --frozen boxq --help

The first command downloads the pinned SageMath 10.9 catalog and writes it to
the user data directory. Set BOXQ_DATA to use a different catalog file.
Commands also accept a lookup table from a local JSON file as @lookup.json.

Reproducing the paper
---------------------

To reproduce the experiments in “Positional Redundancy in S-Box Tables:
A Study with Quaternary Decision Diagrams”, generate the catalog, then run:

    uv run --frozen boxq reproduce --output-dir ../boxq-results

The output directory contains the raw results and a manifest. Its paper/
directory contains Tables 2–15 as CSV and LaTeX. Timings are measured on the
machine running the experiments. Allow at least 8 GiB of available RAM and
16 GiB of free disk for the full run. Use --small-only to skip the 16-bit
experiments. For individual experiments, see boxq experiment --help.

Development and license
-----------------------

Run the tests with uv run --frozen python -m pytest after generating the
catalog. The code is released under the BSD-2-Clause license. See LICENSE
and THIRD-PARTY-NOTICES.txt for the terms and sources of the S-box inputs.
