#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The batch, ``scripts/run_folder.py``: what it runs, in which order, and what it does when a run does not finish."""

import subprocess
import sys
import time
from pathlib import Path

import pytest
from run_folder import RUN_FILE, main, make_parser, run_command


@pytest.fixture
def folder(tmp_path) -> Path:
    """A folder of three run files, a file that is none, and a subfolder with a run file the batch must not reach."""
    (tmp_path / "b.yml").write_text("name: b\n")
    (tmp_path / "a.yaml").write_text("name: a\n")
    (tmp_path / "c.yaml").write_text("name: c\n")
    (tmp_path / "notes.txt").write_text("not a run\n")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "d.yaml").write_text("name: d\n")
    return tmp_path


@pytest.fixture
def commands(monkeypatch) -> list[list[str]]:
    """Every command the batch starts, instead of running it; each one finishes, and every interpreter is found."""
    started: list[list[str]] = []

    monkeypatch.setattr("run_folder.run_command", lambda command, timeout=None: started.append(command) or 0)
    monkeypatch.setattr("run_folder.shutil.which", lambda python: python)
    return started


def test_the_runs_are_repeats_then_files_then_interpreters(folder, commands, capsys):
    code = main([str(folder), "--repeats", "2", "--python", "p1", "--python", "p2"])

    assert code == 0
    assert [(command[0], Path(command[-1]).name) for command in commands] == [
        (python, name) for _ in range(2) for name in ("a.yaml", "b.yml", "c.yaml") for python in ("p1", "p2")
    ]
    assert commands[0] == ["p1", str(RUN_FILE), str((folder / "a.yaml").resolve())]
    assert "12 of 12 runs finished" in capsys.readouterr().out


def test_the_output_is_given_to_every_run_as_a_full_path(folder, commands):
    assert main([str(folder), "--output", "out"]) == 0
    assert all(command[-2:] == ["--output", str(Path("out").resolve())] for command in commands)
    assert len(commands) == 3


def test_without_an_output_the_runs_get_none(folder, commands):
    assert main([str(folder)]) == 0
    assert all("--output" not in command for command in commands)


def test_the_timeout_is_given_to_every_run(folder, monkeypatch):
    given: list[float | None] = []

    monkeypatch.setattr("run_folder.run_command", lambda command, timeout=None: given.append(timeout) or 0)

    assert main([str(folder), "--timeout", "90"]) == 0
    assert given == [90.0] * 3

    given.clear()

    assert main([str(folder)]) == 0
    assert given == [None] * 3


def test_a_run_that_is_killed_does_not_stop_the_batch(folder, monkeypatch, capsys):
    started: list[list[str]] = []

    def run(command, timeout=None):
        started.append(command)

        if len(started) == 2:
            raise subprocess.TimeoutExpired(command, 5.0)

        return 0

    monkeypatch.setattr("run_folder.run_command", run)

    assert main([str(folder), "--timeout", "5"]) == 1
    assert len(started) == 3

    out = capsys.readouterr().out

    assert "2 of 3 runs finished" in out
    assert "killed after 5 s: b.yml with" in out


def test_the_default_is_one_run_with_this_interpreter(folder, commands):
    assert main([str(folder)]) == 0
    assert [command[0] for command in commands] == [sys.executable] * 3


def test_a_run_that_does_not_finish_does_not_stop_the_batch(folder, monkeypatch, capsys):
    codes = iter([1, 0, 2])
    started: list[list[str]] = []

    monkeypatch.setattr("run_folder.run_command", lambda command, timeout=None: started.append(command) or next(codes))

    assert main([str(folder)]) == 1
    assert len(started) == 3

    out = capsys.readouterr().out

    assert "1 of 3 runs finished" in out
    assert "exit 1: a.yaml with" in out
    assert "exit 2: c.yaml with" in out
    assert "b.yml with" not in out.split("runs finished")[1]


def test_ctrl_c_stops_the_batch_after_the_run_in_progress(folder, monkeypatch, capsys):
    started: list[list[str]] = []

    def run(command, timeout=None):
        started.append(command)

        if len(started) == 2:
            raise KeyboardInterrupt

        return 0

    monkeypatch.setattr("run_folder.run_command", run)

    assert main([str(folder)]) == 1
    assert len(started) == 2

    captured = capsys.readouterr()

    assert "1 of 3 runs finished" in captured.out
    assert "interrupted: b.yml with" in captured.out
    assert "interrupted: 1 runs not started" in captured.err


@pytest.mark.parametrize("what", ["missing", "empty"])
def test_a_folder_with_nothing_to_run_is_refused(tmp_path, commands, capsys, what):
    (tmp_path / "notes.txt").write_text("not a run\n")

    assert main([str(tmp_path / "nowhere" if what == "missing" else tmp_path)]) == 2
    assert commands == []
    assert "no .yml or .yaml run file" in capsys.readouterr().err


def test_an_interpreter_that_is_not_found_is_refused_before_any_run(folder, commands, monkeypatch, capsys):
    monkeypatch.setattr("run_folder.shutil.which", lambda python: None if python == "gone" else python)

    assert main([str(folder), "--python", "p1", "--python", "gone"]) == 2
    assert commands == []
    assert "--python gone: not found" in capsys.readouterr().err


def test_the_options_default_to_one_repeat_this_interpreter_and_runs(folder):
    args = make_parser().parse_args([str(folder)])

    assert (args.repeats, args.python, args.output) == (1, None, None)


@pytest.mark.parametrize("seconds", ["0", "-3", "soon"])
def test_a_timeout_that_is_not_a_positive_number_is_refused(folder, commands, capsys, seconds):
    with pytest.raises(SystemExit) as error:
        main([str(folder), "--timeout", seconds])

    assert error.value.code == 2
    assert "--timeout" in capsys.readouterr().err
    assert commands == []


@pytest.mark.parametrize("repeats", ["0", "-2", "many"])
def test_a_repeat_count_that_is_not_a_positive_whole_number_is_refused(folder, commands, capsys, repeats):
    with pytest.raises(SystemExit) as error:
        main([str(folder), "--repeats", repeats])

    assert error.value.code == 2
    assert "--repeats" in capsys.readouterr().err
    assert commands == []


def test_a_command_past_its_timeout_is_killed():
    started = time.perf_counter()

    with pytest.raises(subprocess.TimeoutExpired):
        run_command([sys.executable, "-c", "import time; time.sleep(60)"], timeout=0.5)

    assert time.perf_counter() - started < 30


def test_a_command_within_its_timeout_gives_its_exit_code():
    assert run_command([sys.executable, "-c", "raise SystemExit(4)"], timeout=60) == 4


def test_a_command_gives_its_exit_code():
    assert run_command([sys.executable, "-c", "raise SystemExit(3)"]) == 3
    assert run_command([sys.executable, "-c", "pass"]) == 0
