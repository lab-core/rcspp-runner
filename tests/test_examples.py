#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The committed examples: each is valid, and the run file shows every key."""

from dataclasses import fields

from make_runs import write_runs
from ruamel.yaml import YAML

from rcspp_runner.config import GraphConfig, LimitsConfig, MasterConfig, RecordConfig, RunConfig, read_config
from rcspp_runner.instance import ROOT

EXAMPLES = ROOT / "examples"


def names(block) -> set[str]:
    return {field.name for field in fields(block)}


def test_the_example_run_file_is_a_valid_run():
    config = read_config(EXAMPLES / "run.yaml")

    assert config.name == "example"
    assert config.instance == "C101_25"
    assert [stage.algorithm for stage in config.pricing.stages] == ["tabu", "simple"]
    assert config.pricing.stages[1].params["bucket_width"] == 20
    assert config.record.iterations == ("times", "pricers", "duals")


def test_the_example_run_file_has_every_key():
    data = YAML(typ="safe").load((EXAMPLES / "run.yaml").read_text(encoding="utf-8"))

    assert set(data) == names(RunConfig)
    assert set(data["graph"]) == names(GraphConfig)
    assert set(data["master"]) == names(MasterConfig)
    assert set(data["limits"]) == names(LimitsConfig)
    assert set(data["record"]) == names(RecordConfig)
    assert set(data["pricing"]) == {"stages"}


def test_the_example_matrix_generates_valid_runs(tmp_path):
    written = write_runs(EXAMPLES / "matrix.yaml", tmp_path / "generated")

    assert len(written) == 11
    assert all(read_config(run).name == run.stem for run in written)
    assert not any("RC201_25__graph.ng_size-0__pricing-tabu-first" in run.stem for run in written)
