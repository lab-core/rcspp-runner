#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The config: what a run file says, and what it refuses."""

from pathlib import Path

import pytest

from rcspp_runner.config import ConfigError, StageConfig, config_digest, parse_config, read_config

FULL = """
name: c101-25-exact          # a label
instance: C101_25
graph: {ng_size: 8}
master: {solver: gurobipy, threads: 2, options: {Method: 0}}
pricing:
  stages:
    - {algorithm: tabu, max_solutions: 20, max_iterations: 1000}
    - {algorithm: simple}
start: single-customer
limits: {max_iterations: 500, timeout_s: 60}
reduced_cost_tolerance: 1.0e-8
solve_integer: true
record: {iterations: [times, pricers], solution: false, process: false, log_frequency: 0}
"""


def write(tmp_path: Path, text: str, name: str = "point.yaml") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_minimal_file_takes_the_defaults(tmp_path):
    config = read_config(write(tmp_path, "instance: C101_25\n"))

    assert config.instance == "C101_25"
    assert config.name == "point"
    assert config.graph.ng_size == 0
    assert config.master.solver == "highspy"
    assert config.master.threads == 1
    assert config.pricing.stages == (StageConfig(algorithm="simple"),)
    assert config.limits.max_iterations is None
    assert config.limits.timeout_s is None
    assert config.reduced_cost_tolerance == 1e-9
    assert config.solve_integer is False
    assert config.record.iterations == ()


def test_full_file(tmp_path):
    config = read_config(write(tmp_path, FULL))

    assert config.name == "c101-25-exact"
    assert config.graph.ng_size == 8
    assert config.master.solver == "gurobipy"
    assert config.master.options == {"Method": 0}
    assert config.pricing.stages[0] == StageConfig(
        algorithm="tabu", params={"max_solutions": 20, "max_iterations": 1000}
    )
    assert config.pricing.stages[1] == StageConfig(algorithm="simple")
    assert config.limits.max_iterations == 500
    assert config.limits.timeout_s == 60.0
    assert isinstance(config.limits.timeout_s, float)
    assert config.reduced_cost_tolerance == 1e-8
    assert config.solve_integer is True
    assert config.record.iterations == ("times", "pricers")
    assert config.record.log_frequency == 0


def test_no_iteration_file(tmp_path):
    config = read_config(write(tmp_path, "instance: C101_25\nrecord: {iterations: false}\n"))

    assert config.record.iterations is None


@pytest.mark.parametrize(
    "text, message",
    [
        ("graph: {ng_size: 8}\n", "instance: required"),
        ("instance: C101_25\nnmae: x\n", "nmae: unknown key"),
        (
            "instance: C101_25\npricing: {stages: [{algorithm: simple}, {algoritm: tabu}]}\n",
            "pricing.stages[1].algorithm: required",
        ),
        ("instance: C101_25\ngraph: {ng_sise: 8}\n", "graph.ng_sise: unknown key"),
        ("instance: C101_25\ngraph: {ng_size: 2.5}\n", "graph.ng_size: expected int, got float"),
        ("instance: C101_25\ngraph: {ng_size: true}\n", "graph.ng_size: expected int, got a boolean"),
        ("instance: C101_25\ngraph: {ng_size: -1}\n", "graph.ng_size: must be at least 0"),
        ("instance: C101_25\nmaster: {solver: cplex}\n", "master.solver: unknown solver 'cplex'"),
        ("instance: C101_25\nmaster: {threads: 0}\n", "master.threads: must be at least 1"),
        ("instance: C101_25\nstart: artificial\n", "start: unknown start 'artificial'"),
        ("instance: C101_25\npricing: {stages: []}\n", "pricing.stages: at least one stage"),
        ("instance: C101_25\nrecord: {iterations: true}\n", "record.iterations: expected a list of groups or false"),
        ("instance: C101_25\nrecord: {iterations: [timez]}\n", "record.iterations: unknown group 'timez'"),
        ("instance: C101_25\nlimits: {timeout_s: -1}\n", "limits.timeout_s: must be at least 0"),
        ("instance: [C101_25]\n", "instance: expected str, got list"),
        ("- instance\n", "the file: expected a mapping"),
        ("name: a/b\ninstance: C101_25\n", "name: 'a/b' must be letters"),
        ("name: -a\ninstance: C101_25\n", "name: '-a' must be letters"),
    ],
)
def test_refuses_what_is_not_a_run(tmp_path, text, message):
    with pytest.raises(ConfigError, match=message.replace("[", r"\[").replace("]", r"\]")):
        read_config(write(tmp_path, text))


def test_refuses_a_duplicate_key_and_bad_yaml(tmp_path):
    with pytest.raises(ConfigError, match="point.yaml"):
        read_config(write(tmp_path, "instance: C101_25\ninstance: R201_25\n"))

    with pytest.raises(ConfigError, match="point.yaml"):
        read_config(write(tmp_path, "instance: [C101_25\n"))


def test_the_error_names_the_file(tmp_path):
    with pytest.raises(ConfigError, match="point.yaml: graph.ng_sise"):
        read_config(write(tmp_path, "instance: C101_25\ngraph: {ng_sise: 8}\n"))


def test_digest_ignores_the_name_and_the_layout(tmp_path):
    first = read_config(write(tmp_path, "name: a\ninstance: C101_25\ngraph: {ng_size: 8}\n", "a.yaml"))
    second = read_config(write(tmp_path, "graph:\n  ng_size: 8   # same\ninstance: C101_25\n", "b.yaml"))

    assert first.name != second.name
    assert config_digest(first) == config_digest(second)
    assert len(config_digest(first)) == 64


def test_digest_follows_every_value(tmp_path):
    base = config_digest(parse_config({"instance": "C101_25"}, "x"))

    assert config_digest(parse_config({"instance": "R201_25"}, "x")) != base
    assert config_digest(parse_config({"instance": "C101_25", "graph": {"ng_size": 8}}, "x")) != base
    assert (
        config_digest(parse_config({"instance": "C101_25", "pricing": {"stages": [{"algorithm": "tabu"}]}}, "x"))
        != base
    )
    assert config_digest(parse_config({"instance": "C101_25", "record": {"solution": False}}, "x")) != base
    assert config_digest(parse_config({"instance": "C101_25", "limits": {"timeout_s": 60}}, "x")) == config_digest(
        parse_config({"instance": "C101_25", "limits": {"timeout_s": 60.0}}, "x")
    )
