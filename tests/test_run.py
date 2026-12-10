#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""A file to a run folder: the files, the record, and how a run can end."""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from rcspp_runner import run as run_module
from rcspp_runner.config import ConfigError, config_digest, read_config
from rcspp_runner.instance import ROOT
from rcspp_runner.run import run_file
from rcspp_runner.stamp import read_stamp


def write_run(tmp_path: Path, solomon: Path, extra: str = "", name: str = "t.yaml") -> Path:
    path = tmp_path / name
    path.write_text(f"instance: {solomon.as_posix()}\nrecord: {{log_frequency: 1}}\n{extra}", encoding="utf-8")
    return path


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_a_finished_run(tmp_path, solomon_5):
    path = write_run(tmp_path, solomon_5, "solve_integer: true\n")
    folder, outcome = run_file(path, tmp_path / "runs")

    assert outcome == "finished"
    assert re.fullmatch(r"t-[0-9a-f]{9}(-dirty)?-r1", folder.name)
    assert sorted(file.name for file in folder.iterdir()) == [
        "iterations.jsonl",
        "log.txt",
        "metadata.json",
        "result.json",
        "run.yaml",
        "solution.json",
    ]
    assert (folder / "run.yaml").read_bytes() == path.read_bytes()

    result = read_json(folder / "result.json")
    lines = [json.loads(line) for line in (folder / "iterations.jsonl").read_text().splitlines()]

    assert result["status"] == "Optimal"
    assert result["iterations"] == len(lines)
    assert result["process_peak_memory_bytes"] > 0
    assert "Optimal after" in (folder / "log.txt").read_text()

    metadata = read_json(folder / "metadata.json")
    stamp = read_stamp()

    assert stamp is not None
    assert metadata["outcome"] == "finished"
    assert metadata["exit_code"] == 0
    assert metadata["config_digest"] == config_digest(read_config(path))
    assert metadata["config"]["instance"] == solomon_5.as_posix()
    assert metadata["instance"]["sha256"] == hashlib.sha256(solomon_5.read_bytes()).hexdigest()
    assert metadata["source"]["commit"] == stamp["commit"]
    assert metadata["source"]["stamp_matches_install"] is True
    assert metadata["machine"]["hostname"]
    assert metadata["versions"]["python"]
    assert metadata["versions"]["highspy"]
    assert metadata["load"]["samples"] >= 2
    assert metadata["wall_seconds"] > 0
    assert 0 < metadata["call_seconds"] <= metadata["wall_seconds"]
    assert len(metadata["runner"]["commit"]) == 40

    # result.json comes last: after the final metadata.
    assert (folder / "metadata.json").stat().st_mtime_ns <= (folder / "result.json").stat().st_mtime_ns


def test_a_run_never_overwrites_another(tmp_path, solomon_5):
    path = write_run(tmp_path, solomon_5)
    first, _ = run_file(path, tmp_path / "runs")
    second, _ = run_file(path, tmp_path / "runs")

    assert first.name.endswith("-r1")
    assert second.name.endswith("-r2")


def test_a_given_round_names_the_folder(tmp_path, solomon_5):
    path = write_run(tmp_path, solomon_5)
    runs = tmp_path / "runs"
    first, _ = run_file(path, runs, round_number=3)
    second, _ = run_file(path, runs)

    assert first.name.endswith("-r3")
    assert second.name.endswith("-r1")


def test_a_round_that_exists_is_an_error_and_leaves_it_alone(tmp_path, solomon_5):
    path = write_run(tmp_path, solomon_5)
    runs = tmp_path / "runs"
    first, _ = run_file(path, runs, round_number=2)
    before = (first / "metadata.json").read_bytes()

    with pytest.raises(FileExistsError, match="already exists"):
        run_file(path, runs, round_number=2)

    assert (first / "metadata.json").read_bytes() == before
    assert sorted(folder.name for folder in runs.iterdir()) == [first.name]


def test_what_the_config_leaves_out_is_not_written(tmp_path, solomon_5):
    path = write_run(tmp_path, solomon_5, "record: {iterations: false, solution: false, process: false}\n")
    path.write_text(path.read_text().replace("record: {log_frequency: 1}\n", ""))
    folder, outcome = run_file(path, tmp_path / "runs")
    result = read_json(folder / "result.json")

    assert outcome == "finished"
    assert not (folder / "iterations.jsonl").exists()
    assert not (folder / "solution.json").exists()
    assert "process_peak_memory_bytes" not in result
    assert "solution_columns" not in result


def test_the_log_is_released_after_the_run(tmp_path, solomon_5):
    import logging

    before = {name: list(logging.getLogger(name).handlers) for name in run_module.LOGGERS}
    run_file(write_run(tmp_path, solomon_5), tmp_path / "runs")

    assert {name: logging.getLogger(name).handlers for name in run_module.LOGGERS} == before


def test_a_run_the_version_cannot_honour_is_refused(tmp_path, solomon_5):
    path = write_run(tmp_path, solomon_5, "pricing: {stages: [{algorithm: fastest}]}\n")
    folder, outcome = run_file(path, tmp_path / "runs")
    metadata = read_json(folder / "metadata.json")

    assert outcome == "refused"
    assert metadata["outcome"] == "refused"
    assert metadata["exit_code"] == 2
    assert "pricing.stages[0].algorithm" in metadata["error"]
    assert not (folder / "result.json").exists()


def test_a_crash_leaves_its_traceback(tmp_path, solomon_5, monkeypatch):
    def explode(*arguments):
        raise ValueError("boom")

    monkeypatch.setattr(run_module, "load_driver", lambda: SimpleNamespace(run=explode))
    folder, outcome = run_file(write_run(tmp_path, solomon_5), tmp_path / "runs")
    metadata = read_json(folder / "metadata.json")

    assert outcome == "crashed"
    assert metadata["error"] == "ValueError: boom"
    assert metadata["exit_code"] == 1
    assert "Traceback" in (folder / "log.txt").read_text()
    assert not (folder / "result.json").exists()


def test_an_interrupt_is_an_outcome(tmp_path, solomon_5, monkeypatch):
    def interrupt(*arguments):
        raise KeyboardInterrupt

    monkeypatch.setattr(run_module, "load_driver", lambda: SimpleNamespace(run=interrupt))
    folder, outcome = run_file(write_run(tmp_path, solomon_5), tmp_path / "runs")

    assert outcome == "interrupted"
    assert read_json(folder / "metadata.json")["outcome"] == "interrupted"
    assert not (folder / "result.json").exists()


def test_what_is_refused_before_the_run_makes_no_folder(tmp_path, solomon_5):
    runs = tmp_path / "runs"
    bad = tmp_path / "bad.yaml"
    bad.write_text("instnace: x\n")
    missing = write_run(tmp_path, tmp_path / "nowhere.txt", name="missing.yaml")

    with pytest.raises(ConfigError, match="instnace: unknown key"):
        run_file(bad, runs)

    with pytest.raises(FileNotFoundError, match="nowhere"):
        run_file(missing, runs)

    assert not runs.exists() or list(runs.iterdir()) == []


@pytest.mark.parametrize("version", [1, 2])
def test_each_environment_runs_the_same_file(tmp_path, solomon_5, version):
    folder, name = f".venv-{version}", "Scripts/python.exe" if sys.platform == "win32" else "bin/python"
    python = ROOT / folder / name

    if not python.exists():
        pytest.skip(f"{python} does not exist: run scripts/setup_venvs.py")

    path = write_run(tmp_path, solomon_5)
    done = subprocess.run(
        [str(python), str(ROOT / "scripts" / "run_file.py"), str(path), "--output", str(tmp_path / "runs")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    outcome, _, ran = done.stdout.splitlines()[-1].partition(": ")
    metadata = read_json(Path(ran) / "metadata.json")
    stamp = read_json(ROOT / folder / "rcspp-commit.json")

    assert outcome == "finished"
    assert metadata["source"]["commit"] == stamp["commit"]
    assert metadata["source"]["stamp_matches_install"] is True
    assert metadata["config_digest"] == config_digest(read_config(path))
    assert read_json(Path(ran) / "result.json")["status"] == "Optimal"
