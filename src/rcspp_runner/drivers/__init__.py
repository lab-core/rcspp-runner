#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The drivers: one module per API of rcspp's column generation, named after the API it drives.

There are two because the runner exists to run one file on two versions of rcspp whose column generation has two
different APIs, and they differ in who owns the LP:

- ``master_problem_api``: the older one (``external/rcspp-1``). The LP is behind rcspp's own ``MasterProblem``: the
  model is wrapped by a master solver, the starting columns are added to the ``MasterProblem``, and
  ``ColumnGeneration(master, params)`` runs on it.
- ``model_api``: the newer one (``external/rcspp-2``). The LP is the user's own ``highspy`` or ``gurobipy`` model, its
  starting columns are the model's own variables, and ``ColumnGeneration(model, params)`` runs on it.

:func:`load_driver` picks the module by the API the environment has, not by a version number, so a later rcspp that
keeps one of the two APIs needs no new driver.

A driver builds the run a config describes with the classes of the rcspp its environment holds, runs it, and hands back
plain data. Every driver has the same function::

    run(config, instance, graph, emit) -> {"result": {...}, "solution": {...}, "call_seconds": float}

``emit(line)`` is called with one dict per iteration, while the run goes on (the core line of ``iterations.jsonl``, and
the groups ``config.record.iterations`` asks for); it is not called when the config asks for no iteration file.
``result`` holds the fields of :data:`rcspp_runner.result.RESULT_FIELDS`. ``solution`` is ``solution.json``'s content:
``lp`` (the last LP: its objective, the columns with a value and the duals), ``lp_missing`` (why there is none), and
``integer`` when the integer solve ran. ``call_seconds`` is the runner's own wall clock around the library's call (the
loop and, when asked, the integer solve): the metadata keeps it beside the library's seconds in ``result``.

A driver raises :class:`rcspp_runner.result.RunError` for a config its version cannot honour.
"""

import importlib
from types import ModuleType


def load_driver() -> ModuleType:
    """The driver of the rcspp this environment holds, chosen by the API it has: the older one has ``MasterProblem``."""
    column_generation = importlib.import_module("rcspp.column_generation")
    name = "master_problem_api" if hasattr(column_generation, "MasterProblem") else "model_api"
    return importlib.import_module(f"rcspp_runner.drivers.{name}")
