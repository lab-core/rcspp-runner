#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The documents in docs/ keep up with the code: a command, option, key or field that is not described fails here."""

import json
import re
from dataclasses import fields

import make_runs
import run_file
import run_folder
import setup_venvs
import write_stamp
from rcspp.graph import ALGORITHMS

from rcspp_runner.config import (
    ITERATION_GROUPS,
    SOLVERS,
    STARTS,
    GraphConfig,
    LimitsConfig,
    MasterConfig,
    PricingConfig,
    RecordConfig,
    RunConfig,
)
from rcspp_runner.drivers.common import BUCKET_KEYS
from rcspp_runner.instance import ROOT
from rcspp_runner.result import RESULT_FIELDS
from rcspp_runner.run import run_file as run_one_file

DOCS = ROOT / "docs"


def read(name: str) -> str:
    return (DOCS / name).read_text(encoding="utf-8")


def keys_of(value, prefix: str = "") -> set[str]:
    """The keys of a JSON value, nested ones dotted; the entries of a list are the keys of its first one."""
    found: set[str] = set()

    if isinstance(value, list) and value:
        return keys_of(value[0], prefix)

    if isinstance(value, dict):
        for key, inner in value.items():
            found.add(f"{prefix}{key}")
            found |= keys_of(inner, f"{prefix}{key}.")

    return found


def config_keys() -> set[str]:
    """The keys of a run file, a block's keys dotted (``graph.ng_size``)."""
    blocks = {
        "graph": GraphConfig,
        "master": MasterConfig,
        "pricing": PricingConfig,
        "limits": LimitsConfig,
        "record": RecordConfig,
    }
    found: set[str] = set()

    for field in fields(RunConfig):
        if field.name in blocks:
            found |= {f"{field.name}.{inner.name}" for inner in fields(blocks[field.name])}
        else:
            found.add(field.name)

    return found


# MARK: Usage


def test_every_command_and_option_is_described_in_the_usage_document():
    text = read("usage.md")

    for script in (make_runs, run_file, run_folder, setup_venvs, write_stamp):
        name = script.__name__ + ".py"
        options = set(re.findall(r"--[a-z][a-z-]*", script.make_parser().format_help())) - {"--help"}

        assert f"scripts/{name}" in text, name

        for option in sorted(options):
            assert option in text, f"{name} {option}"


def test_the_example_matrix_is_shown_as_it_is():
    text = read("usage.md")
    lines = (ROOT / "examples" / "matrix.yaml").read_text(encoding="utf-8").splitlines()

    for line in lines:
        if line.strip() and not line.startswith("#"):
            assert line in text.splitlines(), line


# MARK: The run file


def test_every_key_of_the_run_file_is_described():
    text = read("run-file.md")

    for key in sorted(config_keys()):
        assert f"`{key}`" in text, key

    for word in (*ALGORITHMS, *BUCKET_KEYS, *ITERATION_GROUPS, *SOLVERS, *STARTS):
        assert f"`{word}`" in text, word


# MARK: The output


def test_every_field_of_a_run_folder_is_described(tmp_path, solomon_5):
    """A run with everything asked for: its files hold every key the output document must describe."""
    path = tmp_path / "t.yaml"
    path.write_text(
        f"instance: {solomon_5.as_posix()}\nsolve_integer: true\nrecord: {{iterations: [times, pricers, duals]}}\n",
        encoding="utf-8",
    )
    folder, outcome = run_one_file(path, tmp_path / "runs")

    assert outcome == "finished"

    text = read("output.md")
    found = set(RESULT_FIELDS)
    found |= keys_of(json.loads((folder / "result.json").read_text(encoding="utf-8")))
    found |= keys_of(json.loads((folder / "solution.json").read_text(encoding="utf-8")))
    found |= {"error", "killed_after_seconds", "lp_missing"}
    metadata = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
    found |= {key for key in keys_of(metadata) if not key.startswith("config.")}
    first = (folder / "iterations.jsonl").read_text(encoding="utf-8").splitlines()[0]
    found |= keys_of(json.loads(first))

    for key in sorted(found):
        assert f"`{key.rpartition('.')[2]}`" in text, key

    for name in ("run.yaml", "metadata.json", "iterations.jsonl", "solution.json", "log.txt", "result.json"):
        assert (folder / name).is_file(), name
        assert f"`{name}`" in text, name


def test_the_reader_in_the_output_document_reads_the_runs(tmp_path, solomon_5, monkeypatch, capsys):
    path = tmp_path / "t.yaml"
    path.write_text(f"instance: {solomon_5.as_posix()}\n", encoding="utf-8")

    for _ in range(2):
        run_one_file(path, tmp_path / "runs")

    monkeypatch.chdir(tmp_path)
    scope: dict[str, object] = {}

    for block in re.findall(r"```python\n(.*?)```", read("output.md"), re.DOTALL):
        exec(compile(block, "output.md", "exec"), scope)  # noqa: S102  # nosec B102: the document's own code

    runs = scope["read_runs"]("runs")  # type: ignore[operator]

    assert [run["round"] for run in runs] == [1, 2]  # type: ignore[index]
    assert re.search(r"^t (?:[0-9a-f]{9}|nocommit) 2 rounds, median", capsys.readouterr().out, re.MULTILINE)


# MARK: Links


def test_the_links_between_the_documents_lead_somewhere():
    for document in (*DOCS.glob("*.md"), ROOT / "README.md"):
        for target in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", document.read_text(encoding="utf-8")):
            if target.startswith("http"):
                continue

            assert (document.parent / target).exists(), f"{document.name}: {target}"
