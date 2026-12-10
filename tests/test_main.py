#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The command line: what it prints and the exit codes."""

from pathlib import Path

from rcspp_runner import __main__ as command
from rcspp_runner.config import ConfigError


def test_run_prints_the_folder_and_exits_by_the_outcome(monkeypatch, capsys):
    monkeypatch.setattr(command, "run_file", lambda path: (Path("runs/x-abc-r1"), "finished"))

    assert command.main(["run", "x.yaml"]) == 0
    assert "finished: " in capsys.readouterr().out

    monkeypatch.setattr(command, "run_file", lambda path: (Path("runs/x-abc-r1"), "crashed"))

    assert command.main(["run", "x.yaml"]) == 1


def test_a_file_that_is_not_a_run_exits_with_its_error(monkeypatch, capsys):
    def refuse(path):
        raise ConfigError("x.yaml: instnace: unknown key")

    monkeypatch.setattr(command, "run_file", refuse)

    assert command.main(["run", "x.yaml"]) == 2

    captured = capsys.readouterr()

    assert captured.err == "error: x.yaml: instnace: unknown key\n"
    assert captured.out == ""
