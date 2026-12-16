#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The batch, ``scripts/run_folder.py``: what it runs, in which order, and what it does when a run does not finish."""

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest
from run_folder import RUN_FILE, main, make_parser, mark_killed, read_state, run_command, set_aside

from rcspp_runner.config import config_digest, read_config
from rcspp_runner.stamp import read_stamp


@pytest.fixture
def folder(tmp_path) -> Path:
    """A folder of three run files, a file that is none, and a subfolder with a run file the batch must not reach."""
    (tmp_path / "b.yml").write_text("instance: C101\n")
    (tmp_path / "a.yaml").write_text("instance: C101\n")
    (tmp_path / "c.yaml").write_text("instance: C101\n")
    (tmp_path / "notes.txt").write_text("not a run\n")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "d.yaml").write_text("instance: C101\n")
    return tmp_path


def find_instance(value: str) -> Path:
    """The instances of the test: every name is a file, except the names that start with ``gone`` (not found) or
    ``pointer`` (an LFS pointer that was not pulled), so that no test reads the real ``instances/`` folders."""
    if value.startswith("gone"):
        raise FileNotFoundError(f"instance {value!r}: not a file")

    if value.startswith("pointer"):
        raise FileNotFoundError(f"instance {value!r}: is an LFS pointer, run `git lfs pull` there")

    return Path(value)


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch) -> None:
    """The batch looks for run folders in a folder of the test when it is given no output, never the repository's own
    ``runs/``; and it knows the stamp of an interpreter of the test only, so the real environment's commit is no part of
    the folders' names (they say ``nocommit``)."""
    monkeypatch.setattr("run_folder.RUNS", tmp_path / "default-runs")
    monkeypatch.setattr("run_folder.find_instance", find_instance)
    monkeypatch.setattr(
        "run_folder.read_stamp", lambda prefix: read_stamp(prefix) if tmp_path in prefix.parents else None
    )


@pytest.fixture
def venvs(tmp_path) -> list[str]:
    """Two interpreters, each in an environment with its own stamp, as ``setup_venvs.py`` leaves them."""
    pythons = []

    for number in (1, 2):
        prefix = tmp_path / f"venv{number}"
        (prefix / "bin").mkdir(parents=True)
        (prefix / "rcspp-commit.json").write_text(json.dumps({"commit": f"{number}" * 40, "dirty": False}))
        pythons.append(str(prefix / "bin" / "python"))

    return pythons


def leave_run(output: Path, file: Path, outcome: str, round_number: int = 1, commit: str = "nocommit") -> Path:
    """A run folder as a run leaves it: ``finished`` has a result, any other outcome only its metadata."""
    folder = output / f"{file.stem}-{commit}-r{round_number}"
    folder.mkdir(parents=True)
    (folder / "metadata.json").write_text(
        json.dumps({"outcome": outcome, "config_digest": config_digest(read_config(file))}), encoding="utf-8"
    )

    if outcome == "finished":
        (folder / "result.json").write_text("{}", encoding="utf-8")

    return folder


@pytest.fixture
def commands(monkeypatch) -> list[list[str]]:
    """Every command the batch starts, instead of running it; each one finishes, and every interpreter is found."""
    started: list[list[str]] = []

    monkeypatch.setattr("run_folder.run_command", lambda command, timeout=None: started.append(command) or 0)
    monkeypatch.setattr("run_folder.shutil.which", lambda python: python)
    return started


def test_the_runs_are_repeats_then_files_then_interpreters(folder, commands, venvs, capsys):
    p1, p2 = venvs
    code = main([str(folder), "--repeats", "2", "--python", p1, "--python", p2])

    assert code == 0
    assert [(command[0], Path(command[2]).name) for command in commands] == [
        (python, name) for _ in range(2) for name in ("a.yaml", "b.yml", "c.yaml") for python in (p1, p2)
    ]
    assert commands[0] == [p1, str(RUN_FILE), str((folder / "a.yaml").resolve()), "--round", "1"]
    assert [command[command.index("--round") + 1] for command in commands] == ["1"] * 6 + ["2"] * 6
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


def rounds_of(commands: list[list[str]]) -> list[tuple[str, str]]:
    """The (file, round) of each command, in order."""
    return [(Path(command[2]).name, command[command.index("--round") + 1]) for command in commands]


def test_a_batch_started_again_does_what_is_left(folder, commands, tmp_path, capsys):
    # Two rounds of three files, stopped half-way: round 1 is done, round 2 only for a.yaml and b.yml.
    output = tmp_path / "out"

    for name in ("a.yaml", "b.yml", "c.yaml"):
        leave_run(output, folder / name, "finished", 1)

    for name in ("a.yaml", "b.yml"):
        leave_run(output, folder / name, "finished", 2)

    assert main([str(folder), "--repeats", "2", "--output", str(output)]) == 0
    assert rounds_of(commands) == [("c.yaml", "2")]
    assert "1 to run, 5 already done, 0 skipped" in capsys.readouterr().out


def test_a_batch_with_nothing_left_runs_nothing(folder, commands, tmp_path, capsys):
    output = tmp_path / "out"

    for name in ("a.yaml", "b.yml", "c.yaml"):
        leave_run(output, folder / name, "finished")

    assert main([str(folder), "--output", str(output)]) == 0
    assert commands == []
    assert "0 to run, 3 already done" in capsys.readouterr().out


@pytest.mark.parametrize("outcome", ["interrupted", "running"])
def test_a_run_that_stopped_with_the_batch_is_run_again_and_its_folder_set_aside(folder, commands, tmp_path, outcome):
    output = tmp_path / "out"
    left = leave_run(output, folder / "b.yml", outcome)

    assert main([str(folder), "--output", str(output)]) == 0
    assert rounds_of(commands) == [("a.yaml", "1"), ("b.yml", "1"), ("c.yaml", "1")]
    assert not left.exists()
    assert (output / "retried" / left.name / "metadata.json").is_file()


def test_a_folder_without_metadata_is_run_again(folder, commands, tmp_path):
    output = tmp_path / "out"
    (output / "b-nocommit-r1").mkdir(parents=True)

    assert main([str(folder), "--output", str(output)]) == 0
    assert ("b.yml", "1") in rounds_of(commands)
    assert (output / "retried" / "b-nocommit-r1").is_dir()


@pytest.mark.parametrize(("outcome", "flag"), [("killed", "--retry-timeouts"), ("crashed", "--retry-crashes")])
def test_a_killed_or_crashed_run_is_skipped_unless_its_retry_flag_is_given(
    folder, commands, tmp_path, capsys, outcome, flag
):
    output = tmp_path / "out"
    left = leave_run(output, folder / "b.yml", outcome)

    assert main([str(folder), "--output", str(output)]) == 0
    assert rounds_of(commands) == [("a.yaml", "1"), ("c.yaml", "1")]
    assert left.is_dir()
    assert f"skipped, {outcome}: b.yml with" in capsys.readouterr().out

    commands.clear()

    other = "--retry-crashes" if flag == "--retry-timeouts" else "--retry-timeouts"

    assert main([str(folder), "--output", str(output), other]) == 0
    assert rounds_of(commands) == [("a.yaml", "1"), ("c.yaml", "1")]

    commands.clear()

    assert main([str(folder), "--output", str(output), flag]) == 0
    assert rounds_of(commands) == [("a.yaml", "1"), ("b.yml", "1"), ("c.yaml", "1")]
    assert not left.exists()
    assert (output / "retried" / left.name).is_dir()


def test_a_refused_run_is_never_run_again(folder, commands, tmp_path):
    output = tmp_path / "out"
    leave_run(output, folder / "b.yml", "refused")

    assert main([str(folder), "--output", str(output), "--retry-timeouts", "--retry-crashes"]) == 0
    assert ("b.yml", "1") not in rounds_of(commands)


def test_a_folder_of_another_config_stops_the_batch_before_any_run(folder, commands, tmp_path, capsys):
    output = tmp_path / "out"
    left = leave_run(output, folder / "b.yml", "finished")
    (folder / "b.yml").write_text("instance: R201\n")

    assert main([str(folder), "--output", str(output)]) == 2
    assert commands == []
    assert left.is_dir()
    assert "its config is not b.yml's" in capsys.readouterr().err


def test_a_file_that_is_not_a_run_stops_the_batch_before_any_run(folder, commands, capsys):
    (folder / "b.yml").write_text("instnace: C101\n")

    assert main([str(folder)]) == 2
    assert commands == []
    assert "b.yml" in capsys.readouterr().err


def test_instances_that_cannot_be_read_stop_the_batch_before_any_run_and_are_all_listed(folder, commands, capsys):
    (folder / "a.yaml").write_text("instance: gone1\n")
    (folder / "b.yml").write_text("instance: pointer2\n")
    (folder / "c.yaml").write_text("instance: gone1\n")

    assert main([str(folder)]) == 2
    assert commands == []

    err = capsys.readouterr().err

    assert "2 instances cannot be read" in err
    assert "instance 'gone1': not a file" in err
    assert "instance 'pointer2': is an LFS pointer" in err


def test_a_dry_run_prints_what_would_be_run_and_runs_nothing(folder, commands, tmp_path, capsys):
    output = tmp_path / "out"
    leave_run(output, folder / "a.yaml", "finished")

    assert main([str(folder), "--output", str(output), "--repeats", "2", "--dry-run"]) == 0
    assert commands == []
    assert not (output / "retried").exists()

    out = capsys.readouterr().out

    assert "5 to run, 1 already done, 0 skipped" in out
    assert "would run [1/5] b.yml" in out
    assert "would run [5/5] c.yaml" in out
    assert "runs finished" not in out


def test_a_dry_run_refuses_what_a_batch_would_refuse(folder, commands, capsys):
    (folder / "a.yaml").write_text("instance: gone1\n")

    assert main([str(folder), "--dry-run"]) == 2
    assert "instance 'gone1'" in capsys.readouterr().err


def test_the_folder_is_named_after_the_commit_the_stamp_gives(folder, commands, venvs, tmp_path):
    p1, p2 = venvs
    (tmp_path / "venv2" / "rcspp-commit.json").write_text(json.dumps({"commit": "2" * 40, "dirty": True}))
    output = tmp_path / "out"
    leave_run(output, folder / "a.yaml", "finished", commit="1" * 9)
    leave_run(output, folder / "b.yml", "finished", commit="2" * 9 + "-dirty")

    assert main([str(folder), "--output", str(output), "--python", p1, "--python", p2]) == 0
    assert [(command[0], Path(command[2]).name) for command in commands] == [
        (p2, "a.yaml"),
        (p1, "b.yml"),
        (p1, "c.yaml"),
        (p2, "c.yaml"),
    ]


def test_two_interpreters_with_one_commit_are_refused(folder, commands, tmp_path, capsys):
    assert main([str(folder), "--python", "p1", "--python", "p2"]) == 2
    assert commands == []
    assert "the same rcspp commit" in capsys.readouterr().err


def test_a_killed_run_is_marked_in_its_metadata(folder, monkeypatch, tmp_path):
    output = tmp_path / "out"
    killed = output / "b-nocommit-r1"

    def run(command, timeout=None):
        if Path(command[2]).name == "b.yml":
            killed.mkdir(parents=True)
            (killed / "metadata.json").write_text(json.dumps({"outcome": "running"}))
            raise subprocess.TimeoutExpired(command, 5.0)

        return 0

    monkeypatch.setattr("run_folder.run_command", run)
    monkeypatch.setattr("run_folder.shutil.which", lambda python: python)

    assert main([str(folder), "--output", str(output), "--timeout", "5"]) == 1
    assert read_state(killed) == ("killed", None)
    assert json.loads((killed / "metadata.json").read_text())["killed_after_seconds"] == 5.0


def test_what_a_run_folder_says(tmp_path):
    assert read_state(tmp_path / "none") is None

    done = tmp_path / "done"
    done.mkdir()
    (done / "metadata.json").write_text(json.dumps({"outcome": "finished", "config_digest": "abc"}))

    assert read_state(done) == ("running", "abc")

    (done / "result.json").write_text("{}")

    assert read_state(done) == ("finished", "abc")


def test_a_folder_that_is_set_aside_never_overwrites_one(tmp_path):
    for _ in range(3):
        left = tmp_path / "b-nocommit-r1"
        left.mkdir()
        set_aside(left, tmp_path)

    assert sorted(path.name for path in (tmp_path / "retried").iterdir()) == [
        "b-nocommit-r1",
        "b-nocommit-r1-2",
        "b-nocommit-r1-3",
    ]


def test_marking_a_run_that_has_no_folder_does_nothing(tmp_path):
    mark_killed(tmp_path / "none", 5.0)

    assert not (tmp_path / "none").exists()


def test_a_stop_file_stops_the_batch_after_the_run_in_progress(folder, monkeypatch, tmp_path, capsys):
    output = tmp_path / "out"
    started: list[list[str]] = []

    def run(command, timeout=None):
        started.append(command)
        output.mkdir(exist_ok=True)

        if len(started) == 2:
            (output / "STOP").write_text("")

        return 0

    monkeypatch.setattr("run_folder.run_command", run)
    monkeypatch.setattr("run_folder.shutil.which", lambda python: python)

    assert main([str(folder), "--output", str(output)]) == 1

    captured = capsys.readouterr()

    assert rounds_of(started) == [("a.yaml", "1"), ("b.yml", "1")]
    assert not (output / "STOP").exists()
    assert "2 of 3 runs finished" in captured.out
    assert "stopped: " in captured.err and "1 runs not started" in captured.err


def test_a_stop_file_that_is_there_at_the_start_stops_the_batch_before_its_first_run(
    folder, commands, tmp_path, capsys
):
    output = tmp_path / "out"
    output.mkdir()
    (output / "STOP").write_text("")

    assert main([str(folder), "--output", str(output)]) == 1
    assert commands == []
    assert not (output / "STOP").exists()
    assert "3 runs not started" in capsys.readouterr().err


def test_a_batch_started_after_a_stop_does_what_is_left(folder, commands, tmp_path):
    output = tmp_path / "out"
    leave_run(output, folder / "a.yaml", "finished")
    leave_run(output, folder / "b.yml", "finished")

    assert main([str(folder), "--output", str(output)]) == 0
    assert rounds_of(commands) == [("c.yaml", "1")]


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
    assert (args.retry_timeouts, args.retry_crashes, args.dry_run) == (False, False, False)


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
