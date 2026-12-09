#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The fields of a run's ``result.json``, whichever version of rcspp ran it.

A field keeps the name and the meaning it had in the old benchmark's ``result.json`` where a version can give it, and is
None where it cannot, never absent. A quantity the old fields do not have gets a new name.
"""

from typing import Any

#: The fields of ``result.json`` a driver fills, in the order they are written.
RESULT_FIELDS = (
    # How the loop ended, and its totals.
    "status",
    "objective",
    "lower_bound",
    "iterations",
    "columns",
    "artificial_columns",
    # Where the loop's time went. The old fields: the LP solves alone, the columns added alone, the pricing (the
    # pricers' calls and the columns added), the engine's searches, what is left of the loop's own seconds, and the
    # loop's without the LP and the search. The two new ones, which every version can give: the LP solves and the
    # columns added together, and the pricers' calls alone. A version that cannot give an old field leaves it None.
    "master_seconds",
    "master_and_add_seconds",
    "column_add_seconds",
    "pricing_seconds",
    "pricer_call_seconds",
    "search_seconds",
    "other_seconds",
    "overhead_seconds",
    "solve_seconds",
    # The integer solve, when asked.
    "integer_status",
    "integer_objective",
    "integer_seconds",
    "gap",
)


class RunError(RuntimeError):
    """A run that cannot be built or run with this version of rcspp: a key it does not honour, a solver it lacks."""


def new_result(**given: Any) -> dict[str, Any]:
    """A result with every field, the ones given set and the others None; an error for a name that is not a field."""
    for name in given:
        if name not in RESULT_FIELDS:
            raise ValueError(f"{name}: not a field of result.json")

    return {name: given.get(name) for name in RESULT_FIELDS}


def relative_gap(status: str, objective: float | None, integer: float | None) -> float | None:
    """(integer - LP) / |integer|, the solvers' MIP gap; None unless column generation ended ``Optimal``: only then is
    the LP a lower bound."""
    if status != "Optimal" or objective is None or integer is None:
        return None

    if integer == 0.0:
        return 0.0 if objective == 0.0 else None

    return (integer - objective) / abs(integer)
