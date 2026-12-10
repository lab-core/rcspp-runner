#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The generator, ``scripts/make_runs.py``: the runs of a matrix, their names, and what it refuses."""

from pathlib import Path

import pytest
from make_runs import LONGEST_NAME, MatrixError, expand, label_of, main, read_matrix, write_runs
from ruamel.yaml import YAML

from rcspp_runner.config import read_config
from rcspp_runner.instance import ROOT

MATRIX = """
base:
  master: {solver: highspy, threads: 1}
  solve_integer: true
axes:
  instance: [C101_25, R201_25]
  graph.ng_size: [0, 8]
  pricing:
    exact:
      stages: [{algorithm: simple}]
    tabu-first:
      stages:
        - {algorithm: tabu, max_solutions: 20, max_iterations: 1000}
        - {algorithm: simple}
"""


def write(tmp_path: Path, text: str, name: str = "matrix.yaml") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_the_runs_are_the_product_with_the_first_axis_slowest(tmp_path):
    runs = expand(read_matrix(write(tmp_path, MATRIX)))
    names = [name for name, _ in runs]

    assert len(names) == 8
    assert names[0] == "instance-C101_25__graph.ng_size-0__pricing-exact"
    assert names[1] == "instance-C101_25__graph.ng_size-0__pricing-tabu-first"
    assert names[2] == "instance-C101_25__graph.ng_size-8__pricing-exact"
    assert names[4] == "instance-R201_25__graph.ng_size-0__pricing-exact"


def test_a_run_is_the_base_with_each_value_set_by_its_dotted_key(tmp_path):
    runs = dict(expand(read_matrix(write(tmp_path, MATRIX))))
    content = runs["instance-R201_25__graph.ng_size-8__pricing-tabu-first"]

    assert list(content)[0] == "name"
    assert content["name"] == "instance-R201_25__graph.ng_size-8__pricing-tabu-first"
    assert content["instance"] == "R201_25"
    assert content["graph"] == {"ng_size": 8}
    assert content["master"] == {"solver": "highspy", "threads": 1}
    assert content["pricing"]["stages"][0]["algorithm"] == "tabu"


def test_runs_do_not_share_their_values(tmp_path):
    runs = expand(read_matrix(write(tmp_path, MATRIX)))

    runs[0][1]["master"]["threads"] = 99

    assert runs[1][1]["master"]["threads"] == 1


def test_labels_are_written_as_yaml_writes_the_value():
    assert label_of(None) == "null"
    assert label_of(True) == "true"
    assert label_of(False) == "false"
    assert label_of(8) == "8"
    assert label_of("highspy") == "highspy"


def test_a_name_in_the_base_is_overridden_by_the_runs_name(tmp_path):
    matrix = write(tmp_path, "base: {name: other}\naxes: {instance: [C101_25]}\n")

    ((name, content),) = expand(read_matrix(matrix))

    assert name == content["name"] == "instance-C101_25"


def test_a_base_can_be_the_path_of_a_run_file_beside_the_matrix(tmp_path):
    write(tmp_path, "master: {solver: highspy, threads: 3}\n", "base.yaml")
    matrix = write(tmp_path, "base: base.yaml\naxes: {instance: [C101_25]}\n")

    ((_, content),) = expand(read_matrix(matrix))

    assert content["master"]["threads"] == 3


def test_exclude_leaves_out_the_runs_that_match_its_labels(tmp_path):
    text = MATRIX + "exclude:\n  - {graph.ng_size: 8, pricing: tabu-first}\n  - {instance: R201_25, graph.ng_size: 0}\n"
    names = [name for name, _ in expand(read_matrix(write(tmp_path, text)))]

    assert len(names) == 4
    assert "instance-C101_25__graph.ng_size-8__pricing-tabu-first" not in names
    assert "instance-R201_25__graph.ng_size-0__pricing-exact" not in names
    assert "instance-R201_25__graph.ng_size-8__pricing-exact" in names


@pytest.mark.parametrize(
    "text, message",
    [
        ("axes: {instance: [C101_25]}\nexclude: [{instnace: C101_25}]\n", "instnace: not an axis"),
        ("axes: {instance: [C101_25]}\nexclude: [{instance: C101_26}]\n", "not a label of the axis"),
        ("axes: {instance: [C101_25]}\nexclude: [{}]\n", "expected a mapping of axes to labels"),
        ("axes: {graph: {big: {ng_size: 8}}, graph.ng_size: [0]}\n", "is inside"),
        ("axes: {instance: [a, a]}\n", "two values with the same label"),
        ("axes: {instance: []}\n", "no values"),
        ("axes: {instance: C101_25}\n", "expected a list or a mapping"),
        ("axes: {instance: [{a: 1}]}\n", "a list holds scalars"),
        ("axes: {graph.: [1]}\n", "is not a key"),
        ("axes: {}\n", "at least one axis"),
        ("base: {}\n", "at least one axis"),
        ("base: 3\naxes: {instance: [a]}\n", "base: expected a mapping"),
        ("axs: {instance: [a]}\n", "axs: unknown key"),
        ("- a\n", "expected a mapping"),
    ],
)
def test_a_file_that_is_no_matrix_is_refused_with_its_place(tmp_path, text, message):
    with pytest.raises(MatrixError, match=message):
        read_matrix(write(tmp_path, text))


def test_a_value_set_through_a_key_that_is_no_mapping_is_refused(tmp_path):
    matrix = write(tmp_path, "base: {graph: 3}\naxes: {graph.ng_size: [0]}\n")

    with pytest.raises(MatrixError, match="graph is not a mapping in the base"):
        expand(read_matrix(matrix))


def test_the_files_are_written_and_read_back_as_the_runs_they_say(tmp_path):
    written = write_runs(write(tmp_path, MATRIX), tmp_path / "out")

    assert len(written) == 8
    assert {run.parent for run in written} == {tmp_path / "out"}

    config = read_config(tmp_path / "out" / "instance-R201_25__graph.ng_size-8__pricing-tabu-first.yaml")

    assert config.instance == "R201_25"
    assert config.graph.ng_size == 8
    assert config.name == "instance-R201_25__graph.ng_size-8__pricing-tabu-first"
    assert [stage.algorithm for stage in config.pricing.stages] == ["tabu", "simple"]
    assert config.solve_integer


def test_the_name_comes_first_in_a_file(tmp_path):
    written = write_runs(write(tmp_path, MATRIX), tmp_path / "out")

    assert written[0].read_text(encoding="utf-8").startswith("name: instance-C101_25__")


def test_generating_again_gives_the_same_bytes(tmp_path):
    matrix = write(tmp_path, MATRIX)
    first = {run.name: run.read_bytes() for run in write_runs(matrix, tmp_path / "one")}
    second = {run.name: run.read_bytes() for run in write_runs(matrix, tmp_path / "two")}

    assert first == second


def test_an_existing_folder_is_refused_and_left_alone(tmp_path):
    matrix = write(tmp_path, MATRIX)
    write_runs(matrix, tmp_path / "out")
    kept = tmp_path / "out" / "mine.yaml"
    kept.write_text("keep\n", encoding="utf-8")

    with pytest.raises(MatrixError, match="not empty"):
        write_runs(matrix, tmp_path / "out")

    assert kept.read_text(encoding="utf-8") == "keep\n"


def test_a_run_that_is_no_run_is_named_and_nothing_is_written(tmp_path):
    text = "base: {instance: C101_25}\naxes: {graph.ng_size: [0, -1]}\n"

    with pytest.raises(MatrixError, match="run graph.ng_size--1: "):
        write_runs(write(tmp_path, text), tmp_path / "out")

    assert not (tmp_path / "out").exists()


def test_a_name_that_is_too_long_is_refused(tmp_path):
    label = "x" * LONGEST_NAME
    matrix = write(tmp_path, f"axes: {{instance: [{label}]}}\n")

    with pytest.raises(MatrixError, match="longer than"):
        write_runs(matrix, tmp_path / "out")

    assert not (tmp_path / "out").exists()


def test_a_matrix_that_excludes_every_run_is_refused(tmp_path):
    matrix = write(tmp_path, "axes: {instance: [C101_25]}\nexclude: [{instance: C101_25}]\n")

    with pytest.raises(MatrixError, match="every run is excluded"):
        write_runs(matrix, tmp_path / "out")


def test_an_unreadable_yaml_names_the_file(tmp_path):
    matrix = write(tmp_path, "axes: [unclosed\n")

    with pytest.raises(MatrixError, match="matrix.yaml"):
        read_matrix(matrix)


def test_the_files_are_plain_yaml(tmp_path):
    written = write_runs(write(tmp_path, MATRIX), tmp_path / "out")
    content = YAML(typ="safe").load(written[0].read_text(encoding="utf-8"))

    assert content["graph"] == {"ng_size": 0}
    assert content["pricing"]["stages"] == [{"algorithm": "simple"}]


def test_the_example_matrix_generates_valid_runs(tmp_path):
    written = write_runs(ROOT / "examples" / "matrix.yaml", tmp_path / "out")

    assert len(written) == 12
    assert all(read_config(run).name == run.stem for run in written)


def test_an_empty_folder_is_used(tmp_path):
    (tmp_path / "out").mkdir()

    written = write_runs(write(tmp_path, MATRIX), tmp_path / "out")

    assert len(written) == 8


def test_the_default_folder_is_generated_and_the_matrix(monkeypatch, tmp_path):
    monkeypatch.setattr("make_runs.GENERATED", tmp_path / "generated")

    written = write_runs(write(tmp_path, "axes: {instance: [C101_25]}\n"))

    assert written == [tmp_path / "generated" / "matrix" / "instance-C101_25.yaml"]


def test_the_command_prints_the_runs_and_exits_0(capsys, tmp_path):
    matrix = write(tmp_path, "axes: {instance: [C101_25, R201_25]}\n")

    assert main([str(matrix), "--output", str(tmp_path / "out")]) == 0

    lines = capsys.readouterr().out.splitlines()

    assert lines[0] == f"2 run files in {tmp_path / 'out'}"
    assert lines[1:] == ["  instance-C101_25", "  instance-R201_25"]
    assert (tmp_path / "out" / "instance-R201_25.yaml").exists()


def test_the_command_exits_2_with_the_error(capsys, tmp_path):
    matrix = write(tmp_path, "axes: {instance: []}\n")

    assert main([str(matrix), "--output", str(tmp_path / "out")]) == 2

    captured = capsys.readouterr()

    assert captured.err.startswith("error: ")
    assert "no values" in captured.err
    assert captured.out == ""
    assert not (tmp_path / "out").exists()
