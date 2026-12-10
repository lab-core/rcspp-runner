#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The driver for rcspp's column generation over a ``MasterProblem``: the older API, with ``ColumnGeneration(master,
params)`` and starting columns given to the master.

The master is the same model as ``model_api``'s: one ``= 1`` row per customer, row ``i - 1`` for customer ``i``,
built in a ``highspy`` or ``gurobipy`` model that a master solver wraps, and one starting route per customer (depot,
customer, depot) added to the ``MasterProblem``, columns 0 to n - 1. The names only this API has are reached through
the module object, typed ``Any``: the editor's type checker runs in the environment of the newer API, where they do not
exist.
"""

import importlib
import math
import time
from collections.abc import Callable
from typing import Any

from rcspp._core.graph import Column, Row, Solution
from rcspp.graph import ResourceGraph

from rcspp_runner.config import RunConfig
from rcspp_runner.drivers.common import ZERO, add_cover_rows, engine_stages, new_model, route_rows
from rcspp_runner.graph import get_sink, starting_costs
from rcspp_runner.instance import Instance
from rcspp_runner.result import new_result, relative_gap

#: The statuses after which the master solver holds the last LP's solution: its solve was the last thing done.
LP_READABLE = (
    "Optimal",
    "NotProven",
    "IterationLimit",
    "Cutoff",
    "AbsoluteGapLimit",
    "RelativeGapLimit",
    "IntegerObjectiveGap",
)


# MARK: The master


def starting_columns(instance: Instance, graph: ResourceGraph) -> list[Any]:
    """One starting route per customer, depot to customer and back, as the pricers' solutions."""
    end = get_sink(instance)
    routes: list[Any] = []

    for customer, cost in zip(instance.customers[1:], starting_costs(instance, graph), strict=True):
        column = Column()
        column.cost = cost
        column.rows = [Row(index=customer.number - 1, coefficient=1.0)]
        route = Solution()
        route.cost = 0.0
        route.path_node_ids = [0, customer.number, end]
        route.path_arc_ids = []
        route.column = column
        routes.append(route)

    return routes


# MARK: The iteration lines


def iteration_line(info: Any, groups: tuple[str, ...]) -> dict[str, Any]:
    """One line of ``iterations.jsonl``: the core fields, and the groups asked for."""
    line: dict[str, Any] = {
        "iteration": info.iteration,
        "objective": info.objective,
        "lower_bound": None if math.isinf(info.lower_bound) else info.lower_bound,
        "new_columns": info.new_columns,
        "total_columns": info.total_columns,
        "elapsed_seconds": info.elapsed_seconds,
    }

    if "times" in groups:
        line["relaxation_seconds"] = info.relaxation_seconds
        line["pricing_seconds"] = info.pricing_seconds
        line["search_seconds"] = info.search_seconds
        line["column_add_seconds"] = info.column_add_seconds
        line["master_and_add_seconds"] = info.relaxation_seconds + info.column_add_seconds
        line["pricer_call_seconds"] = info.pricing_seconds - info.column_add_seconds

    if "pricers" in groups:
        line["pricers"] = [
            {
                "status": pricer.status.name,
                "new_columns": pricer.new_columns,
                "min_reduced_cost": pricer.min_reduced_cost,
                "seconds": pricer.seconds,
                "stages": [
                    {
                        "stage": stage.stage,
                        "status": stage.status.name,
                        "new_columns": stage.new_columns,
                        "seconds": stage.seconds,
                        "extended_labels": stage.extended_labels,
                    }
                    for stage in pricer.search_details
                ],
            }
            for pricer in info.pricers
        ]

    if "duals" in groups:
        line["duals"] = info.duals.tolist()

    return line


# MARK: The solution


def used_columns(master: Any, solver: Any) -> list[dict[str, Any]]:
    """The columns with a value in the solver's last solution, starting routes first; a route's rows from its path, as
    ``model_api`` gives them."""
    columns = master.columns
    values = solver.primal(importlib.import_module("numpy").array([column.id for column in columns], "uint64"))
    used: list[dict[str, Any]] = []

    for column, value in zip(columns, values.tolist(), strict=True):
        if abs(value) <= ZERO:
            continue

        path = list(column.solution.path_node_ids)
        used.append(
            {
                "id": column.id,
                "value": value,
                "cost": column.solution.column.cost,
                "path": path,
                "rows": route_rows(path),
            }
        )

    return used


# MARK: Running


def run(
    config: RunConfig, instance: Instance, graph: ResourceGraph, emit: Callable[[dict[str, Any]], None]
) -> dict[str, Any]:
    """Builds the run, runs it and reads what it left; see :mod:`rcspp_runner.drivers`."""
    cg = importlib.import_module("rcspp.column_generation")
    record = config.record
    groups = record.iterations

    # The master: the model with its rows, wrapped by a master solver, then the pricer and the starting columns.
    model = new_model(config.master)
    add_cover_rows(model, len(instance.customers) - 1)
    solver = cg.HighspyMasterSolver(model) if config.master.solver == "highspy" else cg.GurobipyMasterSolver(model)
    master = cg.MasterProblem(solver)
    stages = [cg.PricingStage(name, params, direction) for name, params, direction in engine_stages(config)]
    pricer = master.add_pricer(cg.GraphPricer(graph, stages), cg.ConvexityRow())
    master.add_columns(pricer, starting_columns(instance, graph))

    # The loop: statistics only for the groups asked for, no initialization (the starting columns are the master's).
    asked = groups or ()
    params = cg.ColumnGenerationParams(
        max_iterations=math.inf if config.limits.max_iterations is None else config.limits.max_iterations,
        timeout_s=math.inf if config.limits.timeout_s is None else config.limits.timeout_s,
        tolerances=cg.AbsoluteTolerances(reduced_cost=config.reduced_cost_tolerance),
        initialization=cg.NoInitialization(),
        statistics=cg.StatisticsParams(pricers="pricers" in asked, search="pricers" in asked, duals="duals" in asked),
        log_frequency=record.log_frequency,
        on_iteration=None if groups is None else lambda info: emit(iteration_line(info, asked)),
    )
    loop = cg.ColumnGeneration(master, params)

    started = time.perf_counter()
    outcome = loop.run()
    call_seconds = time.perf_counter() - started

    # The loop's own seconds are the library's: its integer solve is a call of its own, timed below.
    statistics = outcome.statistics
    solve_seconds = statistics.total_seconds
    added = statistics.relaxation_seconds + statistics.column_add_seconds
    result = new_result(
        status=outcome.status.name,
        objective=outcome.objective,
        lower_bound=None if math.isinf(outcome.lower_bound) else outcome.lower_bound,
        iterations=outcome.iterations,
        columns=statistics.generated_columns,
        artificial_columns=statistics.artificial_columns,
        master_seconds=statistics.relaxation_seconds,
        master_and_add_seconds=added,
        column_add_seconds=statistics.column_add_seconds,
        pricing_seconds=statistics.pricing_seconds,
        pricer_call_seconds=statistics.pricing_seconds - statistics.column_add_seconds,
        search_seconds=statistics.search_seconds,
        other_seconds=solve_seconds - statistics.relaxation_seconds - statistics.pricing_seconds,
        overhead_seconds=solve_seconds - statistics.relaxation_seconds - statistics.search_seconds,
        solve_seconds=solve_seconds,
    )

    # The last LP's solution, read before the integer solve changes the model.
    solution: dict[str, Any] = {}

    if record.solution:
        if outcome.status.name in LP_READABLE:
            solution["lp"] = {
                "objective": outcome.objective,
                "columns": used_columns(master, solver),
                "duals": solver.duals().tolist(),
            }
        else:
            solution["lp"] = None
            solution["lp_missing"] = f"the run ended {outcome.status.name}"

    # The integer solve: every column of the master integer, under the model's own settings.
    if config.solve_integer:
        started = time.perf_counter()
        status = loop.solve_restricted_master_integer()
        integer_seconds = time.perf_counter() - started
        call_seconds += integer_seconds
        integer_objective = solver.objective()
        found = math.isfinite(integer_objective)
        result["integer_status"] = status.name
        result["integer_objective"] = integer_objective if found else None
        result["integer_seconds"] = integer_seconds
        result["gap"] = relative_gap(result["status"], result["objective"], result["integer_objective"])

        if record.solution and found:
            solution["integer"] = {"objective": integer_objective, "columns": used_columns(master, solver)}

    return {"result": result, "solution": solution, "call_seconds": call_seconds}
