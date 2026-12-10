#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The generator: the points of a study, their names, and what it refuses."""

from pathlib import Path

import pytest
from ruamel.yaml import YAML

from rcspp_runner import __main__ as command
from rcspp_runner.config import read_config
from rcspp_runner.instance import ROOT
from rcspp_runner.study import LONGEST_NAME, StudyError, expand, label_of, read_study, write_points

STUDY = """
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


def write(tmp_path: Path, text: str, name: str = "study.yaml") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_the_points_are_the_product_with_the_first_axis_slowest(tmp_path):
    points = expand(read_study(write(tmp_path, STUDY)))
    names = [name for name, _ in points]

    assert len(names) == 8
    assert names[0] == "instance-C101_25__graph.ng_size-0__pricing-exact"
    assert names[1] == "instance-C101_25__graph.ng_size-0__pricing-tabu-first"
    assert names[2] == "instance-C101_25__graph.ng_size-8__pricing-exact"
    assert names[4] == "instance-R201_25__graph.ng_size-0__pricing-exact"


def test_a_point_is_the_base_with_each_value_set_by_its_dotted_key(tmp_path):
    points = dict(expand(read_study(write(tmp_path, STUDY))))
    content = points["instance-R201_25__graph.ng_size-8__pricing-tabu-first"]

    assert list(content)[0] == "name"
    assert content["name"] == "instance-R201_25__graph.ng_size-8__pricing-tabu-first"
    assert content["instance"] == "R201_25"
    assert content["graph"] == {"ng_size": 8}
    assert content["master"] == {"solver": "highspy", "threads": 1}
    assert content["pricing"]["stages"][0]["algorithm"] == "tabu"


def test_points_do_not_share_their_values(tmp_path):
    points = expand(read_study(write(tmp_path, STUDY)))

    points[0][1]["master"]["threads"] = 99

    assert points[1][1]["master"]["threads"] == 1


def test_labels_are_written_as_yaml_writes_the_value():
    assert label_of(None) == "null"
    assert label_of(True) == "true"
    assert label_of(False) == "false"
    assert label_of(8) == "8"
    assert label_of("highspy") == "highspy"


def test_a_name_in_the_base_is_overridden_by_the_points_name(tmp_path):
    study = write(tmp_path, "base: {name: other}\naxes: {instance: [C101_25]}\n")

    ((name, content),) = expand(read_study(study))

    assert name == content["name"] == "instance-C101_25"


def test_a_base_can_be_the_path_of_a_run_file_beside_the_study(tmp_path):
    write(tmp_path, "master: {solver: highspy, threads: 3}\n", "base.yaml")
    study = write(tmp_path, "base: base.yaml\naxes: {instance: [C101_25]}\n")

    ((_, content),) = expand(read_study(study))

    assert content["master"]["threads"] == 3


def test_exclude_leaves_out_the_points_that_match_its_labels(tmp_path):
    text = STUDY + "exclude:\n  - {graph.ng_size: 8, pricing: tabu-first}\n  - {instance: R201_25, graph.ng_size: 0}\n"
    names = [name for name, _ in expand(read_study(write(tmp_path, text)))]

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
def test_a_file_that_is_no_study_is_refused_with_its_place(tmp_path, text, message):
    with pytest.raises(StudyError, match=message):
        read_study(write(tmp_path, text))


def test_a_value_set_through_a_key_that_is_no_mapping_is_refused(tmp_path):
    study = write(tmp_path, "base: {graph: 3}\naxes: {graph.ng_size: [0]}\n")

    with pytest.raises(StudyError, match="graph is not a mapping in the base"):
        expand(read_study(study))


def test_the_files_are_written_and_read_back_as_the_runs_they_say(tmp_path):
    written = write_points(write(tmp_path, STUDY), tmp_path / "points")

    assert len(written) == 8
    assert {point.parent for point in written} == {tmp_path / "points" / "study"}

    config = read_config(tmp_path / "points" / "study" / "instance-R201_25__graph.ng_size-8__pricing-tabu-first.yaml")

    assert config.instance == "R201_25"
    assert config.graph.ng_size == 8
    assert config.name == "instance-R201_25__graph.ng_size-8__pricing-tabu-first"
    assert [stage.algorithm for stage in config.pricing.stages] == ["tabu", "simple"]
    assert config.solve_integer


def test_the_name_comes_first_in_a_file(tmp_path):
    written = write_points(write(tmp_path, STUDY), tmp_path / "points")

    assert written[0].read_text(encoding="utf-8").startswith("name: instance-C101_25__")


def test_generating_again_gives_the_same_bytes(tmp_path):
    study = write(tmp_path, STUDY)
    first = {point.name: point.read_bytes() for point in write_points(study, tmp_path / "one")}
    second = {point.name: point.read_bytes() for point in write_points(study, tmp_path / "two")}

    assert first == second


def test_an_existing_folder_is_refused_and_left_alone(tmp_path):
    study = write(tmp_path, STUDY)
    write_points(study, tmp_path / "points")
    kept = tmp_path / "points" / "study" / "mine.yaml"
    kept.write_text("keep\n", encoding="utf-8")

    with pytest.raises(StudyError, match="exists"):
        write_points(study, tmp_path / "points")

    assert kept.read_text(encoding="utf-8") == "keep\n"


def test_a_point_that_is_no_run_is_named_and_nothing_is_written(tmp_path):
    text = "base: {instance: C101_25}\naxes: {graph.ng_size: [0, -1]}\n"

    with pytest.raises(StudyError, match="point graph.ng_size--1: "):
        write_points(write(tmp_path, text), tmp_path / "points")

    assert not (tmp_path / "points").exists()


def test_a_name_that_is_too_long_is_refused(tmp_path):
    label = "x" * LONGEST_NAME
    study = write(tmp_path, f"axes: {{instance: [{label}]}}\n")

    with pytest.raises(StudyError, match="longer than"):
        write_points(study, tmp_path / "points")

    assert not (tmp_path / "points").exists()


def test_a_study_that_excludes_every_point_is_refused(tmp_path):
    study = write(tmp_path, "axes: {instance: [C101_25]}\nexclude: [{instance: C101_25}]\n")

    with pytest.raises(StudyError, match="every point is excluded"):
        write_points(study, tmp_path / "points")


def test_an_unreadable_yaml_names_the_file(tmp_path):
    study = write(tmp_path, "axes: [unclosed\n")

    with pytest.raises(StudyError, match="study.yaml"):
        read_study(study)


def test_the_files_are_plain_yaml(tmp_path):
    written = write_points(write(tmp_path, STUDY), tmp_path / "points")
    content = YAML(typ="safe").load(written[0].read_text(encoding="utf-8"))

    assert content["graph"] == {"ng_size": 0}
    assert content["pricing"]["stages"] == [{"algorithm": "simple"}]


def test_the_committed_studies_generate_valid_points(tmp_path):
    for study in sorted((ROOT / "studies").glob("*.yaml")):
        written = write_points(study, tmp_path / "points")

        assert written
        assert all(read_config(point).name == point.stem for point in written)


def test_the_command_prints_the_points_and_exits_0(monkeypatch, capsys, tmp_path):
    study = write(tmp_path, "axes: {instance: [C101_25, R201_25]}\n")

    monkeypatch.setattr(command, "write_points", lambda path: write_points(path, tmp_path / "points"))

    assert command.main(["study", str(study)]) == 0

    lines = capsys.readouterr().out.splitlines()

    assert lines[0].startswith("2 points in ")
    assert lines[1:] == ["  instance-C101_25", "  instance-R201_25"]


def test_the_command_exits_2_with_the_error(monkeypatch, capsys, tmp_path):
    study = write(tmp_path, "axes: {instance: []}\n")

    monkeypatch.setattr(command, "write_points", lambda path: write_points(path, tmp_path / "points"))

    assert command.main(["study", str(study)]) == 2

    captured = capsys.readouterr()

    assert captured.err.startswith("error: ")
    assert "no values" in captured.err
    assert captured.out == ""
