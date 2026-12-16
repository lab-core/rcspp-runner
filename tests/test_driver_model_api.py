#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The driver for rcspp's column generation over the user's own model: it runs with the rcspp of the environment the
tests run in, ``.venv-2``'s."""

import importlib.util

import pytest

from rcspp_runner.config import parse_config
from rcspp_runner.drivers.model_api import run
from rcspp_runner.graph import pricing_graph
from rcspp_runner.instance import read_solomon
from rcspp_runner.result import RESULT_FIELDS, RunError


def solve(path, **changes):
    """Runs the file's instance with the config's keys `changes`; the result of the driver and the lines it emitted."""
    config = parse_config({"instance": str(path), **changes}, "t")
    instance = read_solomon(path)
    lines: list[dict] = []
    outcome = run(config, instance, pricing_graph(instance, config.graph.ng_size), lines.append)
    return outcome, lines


def test_a_run_ends_optimal_with_its_lines(solomon_5):
    outcome, lines = solve(solomon_5)
    result = outcome["result"]

    assert list(result) == list(RESULT_FIELDS)
    assert result["status"] == "Optimal"
    assert result["iterations"] == len(lines) >= 1
    assert result["lower_bound"] is None
    assert result["artificial_columns"] == 0
    assert result["master_seconds"] > 0
    assert result["column_add_seconds"] > 0
    assert result["pricer_call_seconds"] > 0
    assert result["search_seconds"] > 0
    assert result["overhead_seconds"] is not None
    assert result["integer_status"] is None
    assert result["gap"] is None
    assert result["solve_seconds"] > 0
    assert [line["iteration"] for line in lines] == list(range(1, len(lines) + 1))
    assert lines[-1]["new_columns"] == 0
    assert lines[-1]["objective"] == pytest.approx(result["objective"])
    assert lines[-1]["total_columns"] == result["columns"] + 5
    assert set(lines[0]) == {"iteration", "objective", "lower_bound", "new_columns", "total_columns", "elapsed_seconds"}


def test_the_groups_asked_for(solomon_5):
    _, lines = solve(solomon_5, record={"iterations": ["times", "pricers", "duals"]})
    line = lines[0]

    assert line["relaxation_seconds"] >= 0
    assert line["master_and_add_seconds"] == pytest.approx(line["relaxation_seconds"] + line["column_add_seconds"])
    assert line["pricing_seconds"] == pytest.approx(line["pricer_call_seconds"] + line["column_add_seconds"])
    assert line["pricers"][0]["stages"][0]["extended_labels"] > 0
    assert len(line["duals"]) == 5


def test_a_run_is_deterministic(solomon_5):
    first = solve(solomon_5)
    second = solve(solomon_5)

    assert [line["objective"] for line in first[1]] == [line["objective"] for line in second[1]]
    assert [line["new_columns"] for line in first[1]] == [line["new_columns"] for line in second[1]]


def test_the_lp_solution(solomon_5):
    outcome, lines = solve(solomon_5)
    lp = outcome["solution"]["lp"]

    assert lp["objective"] == pytest.approx(outcome["result"]["objective"])
    assert len(lp["duals"]) == 5
    assert sum(column["value"] * column["cost"] for column in lp["columns"]) == pytest.approx(lp["objective"])

    # Every customer is covered once: the rows' coefficients, weighted by the values, are 1.
    covered = [0.0] * 5

    for column in lp["columns"]:
        for row, coefficient in column["rows"]:
            covered[row] += column["value"] * coefficient

    assert covered == pytest.approx([1.0] * 5)


def test_the_integer_solve(solomon_5):
    outcome, _ = solve(solomon_5, solve_integer=True)
    result, solution = outcome["result"], outcome["solution"]

    assert result["integer_status"] == "Optimal"
    assert result["integer_objective"] >= result["objective"] - 1e-9
    assert result["gap"] >= -1e-9
    assert result["integer_seconds"] >= 0
    assert solution["integer"]["objective"] == pytest.approx(result["integer_objective"])
    assert solution["lp"]["columns"] is None
    assert "integer solve" in solution["lp_missing"]
    assert all(column["value"] == pytest.approx(1.0) for column in solution["integer"]["columns"])


def test_the_limit_of_iterations_leaves_an_lp_solution(solomon_5):
    outcome, lines = solve(solomon_5, limits={"max_iterations": 1})

    assert outcome["result"]["status"] == "IterationLimit"
    assert outcome["result"]["iterations"] == len(lines) == 1
    assert outcome["solution"]["lp"]["objective"] == pytest.approx(lines[0]["objective"])


def test_no_hook_when_nothing_needs_the_iterations(solomon_5):
    outcome, lines = solve(solomon_5, record={"iterations": False, "solution": False})

    assert lines == []
    assert outcome["solution"] == {}
    assert outcome["result"]["status"] == "Optimal"
    assert outcome["result"]["search_seconds"] > 0


def test_a_stage_with_engine_parameters(solomon_5):
    outcome, _ = solve(
        solomon_5,
        pricing={"stages": [{"algorithm": "tabu", "max_solutions": 3, "max_iterations": 50}, {"algorithm": "simple"}]},
    )

    assert outcome["result"]["status"] == "Optimal"


def test_a_stage_with_buckets(solomon_5):
    exact, _ = solve(solomon_5)
    outcome, _ = solve(
        solomon_5,
        pricing={
            "stages": [
                {
                    "algorithm": "simple",
                    "direction": "bidirectional",
                    "bucket_width": 20,
                    "bucket_resource_pos": 1,
                    "half_way_point": 618,
                    "critical_resource_index": 1,
                    "max_solutions": 1000,
                }
            ]
        },
    )

    assert outcome["result"]["status"] == "Optimal"
    assert outcome["result"]["objective"] == pytest.approx(exact["result"]["objective"], rel=1e-9)


@pytest.mark.parametrize(
    "changes, message",
    [
        (
            {"pricing": {"stages": [{"algorithm": "fastest"}]}},
            r"pricing.stages\[0\].algorithm: 'fastest' is not one of",
        ),
        (
            {"pricing": {"stages": [{"algorithm": "simple", "max_solutons": 3}]}},
            r"stages\[0\].max_solutons: not a field",
        ),
        (
            {"pricing": {"stages": [{"algorithm": "simple", "max_solutions": "many"}]}},
            r"max_solutions: the engine refuses",
        ),
        (
            {"pricing": {"stages": [{"algorithm": "simple", "bucket_width": "wide"}]}},
            r"stages\[0\]: the engine refuses the bucket keys",
        ),
        (
            {"pricing": {"stages": [{"algorithm": "simple", "bucket_width": 20, "max_solutons": 3}]}},
            r"stages\[0\].max_solutons: not a field",
        ),
        ({"master": {"options": {"no_such_option": 1}}}, "master.options.no_such_option: HiGHS refuses"),
    ],
)
def test_refuses_what_this_version_cannot_honour(solomon_5, changes, message):
    with pytest.raises(RunError, match=message):
        solve(solomon_5, **changes)


@pytest.mark.skipif(importlib.util.find_spec("gurobipy") is not None, reason="gurobipy is installed")
def test_gurobipy_is_refused_when_it_is_not_installed(solomon_5):
    with pytest.raises(RunError, match="gurobipy is not installed"):
        solve(solomon_5, master={"solver": "gurobipy"})
