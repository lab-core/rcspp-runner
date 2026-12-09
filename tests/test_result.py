#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The fields of result.json."""

import pytest

from rcspp_runner.result import RESULT_FIELDS, new_result, relative_gap


def test_new_result_has_every_field_and_only_those():
    result = new_result(status="Optimal", iterations=3)

    assert list(result) == list(RESULT_FIELDS)
    assert result["status"] == "Optimal"
    assert result["iterations"] == 3
    assert result["objective"] is None


def test_new_result_refuses_an_unknown_field():
    with pytest.raises(ValueError, match="iteratons: not a field"):
        new_result(iteratons=3)


def test_relative_gap():
    assert relative_gap("Optimal", 90.0, 100.0) == pytest.approx(0.1)
    assert relative_gap("Optimal", 100.0, 100.0) == 0.0
    assert relative_gap("Optimal", 0.0, 0.0) == 0.0
    assert relative_gap("Optimal", 5.0, 0.0) is None
    assert relative_gap("TimeLimit", 90.0, 100.0) is None
    assert relative_gap("Optimal", None, 100.0) is None
    assert relative_gap("Optimal", 90.0, None) is None
