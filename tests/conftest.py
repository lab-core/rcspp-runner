#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""Fixtures shared by the tests."""

from pathlib import Path

import pytest

#: Five customers of Solomon's C101, in the file's format.
SOLOMON_5 = """C101

VEHICLE
NUMBER     CAPACITY
  25         200

CUSTOMER
CUST NO.  XCOORD.   YCOORD.    DEMAND   READY TIME  DUE DATE   SERVICE   TIME

    0      40         50          0          0       1236          0
    1      45         68         10        912        967         90
    2      45         70         30        825        870         90
    3      42         66         10         65        146         90
    4      42         68         10        727        782         90
    5      42         65         10         15         67         90
"""


@pytest.fixture
def solomon_5(tmp_path) -> Path:
    """A file with five customers, a name that is a path."""
    path = tmp_path / "C101_5.txt"
    path.write_text(SOLOMON_5, encoding="utf-8")
    return path


@pytest.fixture(scope="session")
def solomon_5_text() -> str:
    """The file's content, for a fixture that outlives a test."""
    return SOLOMON_5
