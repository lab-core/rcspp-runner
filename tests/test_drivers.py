#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The two drivers, each run by the interpreter of its own environment, on the same config.

Both must give the same kinds of data (the fields of result.json, the iteration lines, the solution), and a name must
keep its meaning from one driver to the other. On this instance the loop is also the same: the same iterations and LP
values. If a version of rcspp parts from that here, this test says so; whether that is a fault is for the owner to
judge.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from rcspp_runner.instance import ROOT
from rcspp_runner.result import RESULT_FIELDS

DRIVE = Path(__file__).parent / "drive.py"
CONFIG = {"solve_integer": True, "record": {"iterations": ["times", "pricers", "duals"]}}


def interpreter(version: int) -> Path:
    folder, name = (".venv-%d" % version, "Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    return ROOT / folder / name


def drive(version: int, solomon_5: Path, config: dict) -> dict:
    python = interpreter(version)

    if not python.exists():
        pytest.skip(f"{python} does not exist: run scripts/setup_venvs.py")

    done = subprocess.run(
        [str(python), str(DRIVE), str(solomon_5), json.dumps(config)], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.splitlines()[-1])


@pytest.fixture(scope="module")
def runs(tmp_path_factory, solomon_5_text):
    folder = tmp_path_factory.mktemp("instance")
    path = folder / "C101_5.txt"
    path.write_text(solomon_5_text, encoding="utf-8")
    return {version: drive(version, path, CONFIG) for version in (1, 2)}


@pytest.fixture(scope="module")
def bucket_runs(tmp_path_factory, solomon_5_text):
    folder = tmp_path_factory.mktemp("bucket")
    path = folder / "C101_5.txt"
    path.write_text(solomon_5_text, encoding="utf-8")
    stage = {
        "algorithm": "simple",
        "direction": "bidirectional",
        "bucket_width": 20,
        "bucket_resource_pos": 1,
        "half_way_point": 618,
        "critical_resource_index": 1,
        "max_solutions": 1000,
    }
    return {version: drive(version, path, {"pricing": {"stages": [stage]}}) for version in (1, 2)}


@pytest.mark.parametrize("version", [1, 2])
def test_each_driver_runs_a_bucket_stage_to_the_same_lp_value(runs, bucket_runs, version):
    result = bucket_runs[version]["result"]

    assert result["status"] == "Optimal"
    assert result["objective"] == pytest.approx(runs[version]["result"]["objective"], rel=1e-9)


@pytest.mark.parametrize("version", [1, 2])
def test_each_driver_gives_the_same_kinds_of_data(runs, version):
    run = runs[version]
    result, lines = run["result"], run["lines"]

    assert list(result) == list(RESULT_FIELDS)
    assert result["status"] == "Optimal"
    assert result["integer_status"] == "Optimal"
    assert result["solve_seconds"] > 0
    assert result["pricer_call_seconds"] > 0
    assert result["master_and_add_seconds"] > 0
    assert [line["iteration"] for line in lines] == list(range(1, len(lines) + 1))
    assert set(lines[0]) == {
        "iteration",
        "objective",
        "lower_bound",
        "new_columns",
        "total_columns",
        "elapsed_seconds",
        "relaxation_seconds",
        "pricing_seconds",
        "search_seconds",
        "column_add_seconds",
        "master_and_add_seconds",
        "pricer_call_seconds",
        "pricers",
        "duals",
    }
    assert lines[-1]["new_columns"] == 0
    assert lines[-1]["total_columns"] == result["columns"] + 5
    assert set(run["solution"]) >= {"integer"}


def test_the_two_versions_run_the_same_loop(runs):
    older, newer = runs[1], runs[2]

    assert older["result"]["iterations"] == newer["result"]["iterations"]
    assert older["result"]["columns"] == newer["result"]["columns"]
    assert older["result"]["objective"] == pytest.approx(newer["result"]["objective"], rel=1e-9)
    assert older["result"]["integer_objective"] == pytest.approx(newer["result"]["integer_objective"], rel=1e-9)

    for first, second in zip(older["lines"], newer["lines"], strict=True):
        assert first["objective"] == pytest.approx(second["objective"], rel=1e-9)
        assert first["new_columns"] == second["new_columns"]
        assert first["total_columns"] == second["total_columns"]
        assert first["duals"] == pytest.approx(second["duals"], abs=1e-9)


@pytest.mark.parametrize("version", [1, 2])
def test_each_driver_gives_every_second_with_the_same_meaning(runs, version):
    result = runs[version]["result"]
    seconds = (
        "master_seconds",
        "master_and_add_seconds",
        "column_add_seconds",
        "pricing_seconds",
        "pricer_call_seconds",
        "search_seconds",
        "other_seconds",
        "overhead_seconds",
        "solve_seconds",
    )

    assert all(result[name] is not None for name in seconds)
    assert runs[version]["call_seconds"] >= result["solve_seconds"] + result["integer_seconds"]

    # The old names, the old meanings: the pricing seconds hold the column adds, the overhead is what the LP solves
    # and the searches leave.
    assert result["master_and_add_seconds"] == pytest.approx(result["master_seconds"] + result["column_add_seconds"])
    assert result["pricing_seconds"] == pytest.approx(result["pricer_call_seconds"] + result["column_add_seconds"])
    assert result["overhead_seconds"] == pytest.approx(
        result["solve_seconds"] - result["master_seconds"] - result["search_seconds"]
    )
    assert result["other_seconds"] == pytest.approx(
        result["solve_seconds"] - result["master_seconds"] - result["pricing_seconds"]
    )
    assert result["search_seconds"] <= result["pricer_call_seconds"]


def test_the_old_version_gives_what_only_it_can(runs):
    older, newer = runs[1]["result"], runs[2]["result"]

    assert older["lower_bound"] is not None and newer["lower_bound"] is None


def test_the_old_version_keeps_the_lp_values_after_the_integer_solve(runs):
    assert runs[1]["solution"]["lp"]["columns"] is not None
    assert runs[2]["solution"]["lp"]["columns"] is None
