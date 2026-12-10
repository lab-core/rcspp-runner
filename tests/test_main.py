#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The command line: what it prints and the exit codes."""

from pathlib import Path

from rcspp_runner import __main__ as command
from rcspp_runner.config import ConfigError
from rcspp_runner.run import RUNS


def test_run_prints_the_folder_and_exits_by_the_outcome(monkeypatch, capsys):
    monkeypatch.setattr(command, "run_file", lambda path, runs: (Path("runs/x-abc-r1"), "finished"))

    assert command.main(["run", "x.yaml"]) == 0
    assert "finished: " in capsys.readouterr().out

    monkeypatch.setattr(command, "run_file", lambda path, runs: (Path("runs/x-abc-r1"), "crashed"))

    assert command.main(["run", "x.yaml"]) == 1


def test_a_file_that_is_not_a_run_exits_with_its_error(monkeypatch, capsys):
    def refuse(path, runs):
        raise ConfigError("x.yaml: instnace: unknown key")

    monkeypatch.setattr(command, "run_file", refuse)

    assert command.main(["run", "x.yaml"]) == 2

    captured = capsys.readouterr()

    assert captured.err == "error: x.yaml: instnace: unknown key\n"
    assert captured.out == ""


def test_the_runs_go_to_runs_unless_an_output_is_given(monkeypatch):
    given: list[Path] = []

    monkeypatch.setattr(command, "run_file", lambda path, runs: given.append(runs) or (runs / "x-abc-r1", "finished"))

    assert command.main(["run", "x.yaml"]) == 0
    assert command.main(["run", "x.yaml", "--output", "elsewhere"]) == 0
    assert given == [RUNS, Path("elsewhere")]
