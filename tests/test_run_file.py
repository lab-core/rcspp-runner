#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The run command, ``scripts/run_file.py``: what it prints and the exit codes."""

from pathlib import Path

import pytest
from run_file import main

from rcspp_runner.config import ConfigError
from rcspp_runner.run import RUNS


def test_run_prints_the_folder_and_exits_by_the_outcome(monkeypatch, capsys):
    monkeypatch.setattr("run_file.run_file", lambda path, runs, round_number=None: (Path("runs/x-abc-r1"), "finished"))

    assert main(["x.yaml"]) == 0
    assert "finished: " in capsys.readouterr().out

    monkeypatch.setattr("run_file.run_file", lambda path, runs, round_number=None: (Path("runs/x-abc-r1"), "crashed"))

    assert main(["x.yaml"]) == 1


def test_a_file_that_is_not_a_run_exits_with_its_error(monkeypatch, capsys):
    def refuse(path, runs, round_number=None):
        raise ConfigError("x.yaml: instnace: unknown key")

    monkeypatch.setattr("run_file.run_file", refuse)

    assert main(["x.yaml"]) == 2

    captured = capsys.readouterr()

    assert captured.err == "error: x.yaml: instnace: unknown key\n"
    assert captured.out == ""


def test_the_runs_go_to_runs_unless_an_output_is_given(monkeypatch):
    given: list[Path] = []

    monkeypatch.setattr(
        "run_file.run_file", lambda path, runs, round_number=None: given.append(runs) or (runs / "x-abc-r1", "finished")
    )

    assert main(["x.yaml"]) == 0
    assert main(["x.yaml", "--output", "elsewhere"]) == 0
    assert given == [RUNS, Path("elsewhere")]


def test_the_round_is_given_to_the_run(monkeypatch):
    given: list[int | None] = []

    monkeypatch.setattr(
        "run_file.run_file", lambda path, runs, round_number=None: given.append(round_number) or (runs, "finished")
    )

    assert main(["x.yaml"]) == 0
    assert main(["x.yaml", "--round", "3"]) == 0
    assert given == [None, 3]


def test_a_round_that_exists_is_refused(monkeypatch, capsys):
    def exists(path, runs, round_number=None):
        raise FileExistsError("runs/x-abc-r2 already exists")

    monkeypatch.setattr("run_file.run_file", exists)

    assert main(["x.yaml", "--round", "2"]) == 2
    assert capsys.readouterr().err == "error: runs/x-abc-r2 already exists\n"


def test_the_round_is_a_whole_number_of_at_least_1(capsys):
    for text in ("0", "-1", "two"):
        with pytest.raises(SystemExit):
            main(["x.yaml", "--round", text])
