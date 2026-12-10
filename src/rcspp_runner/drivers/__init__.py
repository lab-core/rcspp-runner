#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The drivers: one module per API of rcspp's column generation.

A driver builds the run a config describes with the classes of the rcspp its environment holds, runs it, and hands back
plain data. Every driver has the same function::

    run(config, instance, graph, emit) -> {"result": {...}, "solution": {...}}

``emit(line)`` is called with one dict per iteration, while the run goes on (the core line of ``iterations.jsonl``, and
the groups ``config.record.iterations`` asks for); it is not called when the config asks for no iteration file.
``result`` holds the fields of :data:`rcspp_runner.result.RESULT_FIELDS`. ``solution`` is ``solution.json``'s content:
``lp`` (the last LP: its objective, the columns with a value and the duals), ``lp_missing`` (why there is none), and
``integer`` when the integer solve ran.

A driver raises :class:`rcspp_runner.result.RunError` for a config its version cannot honour.
"""

import importlib
from types import ModuleType


def load_driver() -> ModuleType:
    """The driver of the rcspp this environment holds, chosen by the API it has: the older one has ``MasterProblem``."""
    column_generation = importlib.import_module("rcspp.column_generation")
    name = "master_problem" if hasattr(column_generation, "MasterProblem") else "model"
    return importlib.import_module(f"rcspp_runner.drivers.{name}")
