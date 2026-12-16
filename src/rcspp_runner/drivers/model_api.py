#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The driver for rcspp's column generation over the user's own model: ``ColumnGeneration(model, params)``, the newer
of the two APIs (see :mod:`rcspp_runner.drivers` for why there are two). The LP is the user's own model, given to
rcspp as it is.

The master is a ``highspy`` or ``gurobipy`` model that this driver builds: one ``= 1`` row per customer, row ``i - 1``
for customer ``i``, and one starting route per customer (depot, customer, depot) as the model's own variables, columns
0 to n - 1. The loop adds the priced routes after them.
"""

import importlib
import math
import time
from collections.abc import Callable
from typing import Any

from rcspp.column_generation import (
    ColumnGeneration,
    ColumnGenerationParams,
    ColumnGenerationStatus,
    GraphPricer,
    IterationInfo,
    PricingStage,
)
from rcspp.graph import ResourceGraph

from rcspp_runner.config import MasterConfig, RunConfig
from rcspp_runner.drivers.common import ZERO, add_cover_rows, engine_stages, new_model, route_rows
from rcspp_runner.graph import get_sink, starting_costs
from rcspp_runner.instance import Instance
from rcspp_runner.result import new_result, relative_gap

#: The statuses after which the model holds the last LP's solution.
LP_READABLE = (
    ColumnGenerationStatus.Optimal,
    ColumnGenerationStatus.NotProven,
    ColumnGenerationStatus.IterationLimit,
    ColumnGenerationStatus.Stopped,
)


# MARK: The master


def master_model(master: MasterConfig, instance: Instance, graph: ResourceGraph) -> Any:
    """The model: a row ``= 1`` per customer and a starting route per customer."""
    model = new_model(master)
    costs = starting_costs(instance, graph)
    add_cover_rows(model, len(costs))

    if master.solver == "highspy":
        highspy = importlib.import_module("highspy")

        for row, cost in enumerate(costs):
            model.addCol(cost, 0.0, highspy.kHighsInf, 1, [row], [1.0])

        return model

    gurobipy = importlib.import_module("gurobipy")
    rows = model.getConstrs()

    for row, cost in enumerate(costs):
        model.addVar(obj=cost, column=gurobipy.Column([1.0], [rows[row]]))

    model.update()
    return model


def model_values(model: Any) -> list[float]:
    """The value of each variable in the model's last solution, by index."""
    if hasattr(model, "getSolution"):
        return list(model.getSolution().col_value)

    return list(model.getAttr("X", model.getVars()))


# MARK: The pricer


def graph_pricer(config: RunConfig, graph: ResourceGraph) -> GraphPricer:
    """The pricer of the config's stages."""
    stages = [
        PricingStage(algorithm=name, params=params, direction=direction)
        for name, params, direction in engine_stages(config)
    ]
    return GraphPricer(graph, stages)


# MARK: The iteration lines


def iteration_line(info: IterationInfo, groups: tuple[str, ...], starting: int) -> dict[str, Any]:
    """One line of ``iterations.jsonl``: the core fields, and the groups asked for. A field this version has no value
    for is None. ``total_columns`` counts the master's columns, the `starting` ones the model began with included, as
    the older API's does."""
    line: dict[str, Any] = {
        "iteration": info.iteration,
        "objective": info.objective,
        "lower_bound": None,
        "new_columns": info.number_of_new_columns,
        "total_columns": info.number_of_columns + starting,
        "elapsed_seconds": info.elapsed_seconds,
    }

    if "times" in groups:
        # The old names keep their old meaning: the pricing seconds of the older API hold the column adds.
        line["relaxation_seconds"] = info.master_seconds
        line["pricing_seconds"] = info.pricing_seconds + info.column_add_seconds
        line["search_seconds"] = sum(stage.seconds for pricer in info.pricers for stage in pricer.stages)
        line["column_add_seconds"] = info.column_add_seconds
        line["master_and_add_seconds"] = info.master_seconds + info.column_add_seconds
        line["pricer_call_seconds"] = info.pricing_seconds

    if "pricers" in groups:
        line["pricers"] = [
            {
                "status": pricer.status.name,
                "new_columns": pricer.number_of_new_columns,
                "min_reduced_cost": pricer.min_reduced_cost,
                "seconds": pricer.seconds,
                "stages": [
                    {
                        "stage": stage.stage,
                        "status": stage.status.name,
                        "new_columns": stage.number_of_columns_returned,
                        "seconds": stage.seconds,
                        "extended_labels": stage.number_of_extended_labels,
                    }
                    for stage in pricer.stages
                ],
            }
            for pricer in info.pricers
        ]

    if "duals" in groups:
        line["duals"] = info.duals.tolist()

    return line


# MARK: The solution


def used_columns(model: Any, cg: ColumnGeneration, instance: Instance, graph: ResourceGraph) -> list[dict[str, Any]]:
    """The columns with a value in the model's solution: the starting routes, then the priced ones. A route's rows
    are its customers, the row of customer ``i`` being ``i - 1``, a coefficient counting the visits."""
    values = model_values(model)
    end = get_sink(instance)
    used: list[dict[str, Any]] = []
    routes = [(position, cost, [0, position + 1, end]) for position, cost in enumerate(starting_costs(instance, graph))]
    routes += [(column.column_id, column.cost, list(column.path_node_ids)) for column in cg.columns]

    for identifier, cost, path in routes:
        if abs(values[identifier]) <= ZERO:
            continue

        used.append(
            {
                "id": identifier,
                "value": values[identifier],
                "cost": cost,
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
    record = config.record
    model = master_model(config.master, instance, graph)
    pricer = graph_pricer(config, graph)

    # The hook is set only when something needs the iterations: a timing run without a file has none.
    seen: dict[str, Any] = {"objective": None, "duals": None}

    def on_iteration(info: IterationInfo) -> None:
        seen["objective"] = info.objective
        seen["duals"] = info.duals

        if record.iterations is not None:
            emit(iteration_line(info, record.iterations, len(instance.customers) - 1))

    hooked = record.iterations is not None or record.solution
    params = ColumnGenerationParams(
        max_iterations=math.inf if config.limits.max_iterations is None else config.limits.max_iterations,
        timeout_s=math.inf if config.limits.timeout_s is None else config.limits.timeout_s,
        reduced_cost_tolerance=config.reduced_cost_tolerance,
        log_frequency=record.log_frequency,
        on_iteration=on_iteration if hooked else None,
    )
    cg = ColumnGeneration(model, params)
    cg.add_pricer(pricer)

    started = time.perf_counter()
    outcome = cg.run(end_with_mip=config.solve_integer)
    call_seconds = time.perf_counter() - started

    # The library's seconds: the loop's own (the integer solve is inside run(), and apart), the LP solves, the column
    # adds, the pricers' calls and their searches. The old names keep their old meaning: the pricing seconds of the
    # older API hold the column adds.
    statistics = outcome.statistics
    solve_seconds = statistics.total_seconds
    pricing_seconds = statistics.pricing_seconds + statistics.column_add_seconds
    result = new_result(
        status=outcome.status.name,
        objective=outcome.objective,
        iterations=outcome.number_of_iterations,
        columns=statistics.number_of_generated_columns,
        artificial_columns=0,
        master_seconds=statistics.master_seconds,
        master_and_add_seconds=statistics.master_seconds + statistics.column_add_seconds,
        column_add_seconds=statistics.column_add_seconds,
        pricing_seconds=pricing_seconds,
        pricer_call_seconds=statistics.pricing_seconds,
        search_seconds=statistics.search_seconds,
        other_seconds=solve_seconds - statistics.master_seconds - pricing_seconds,
        overhead_seconds=solve_seconds - statistics.master_seconds - statistics.search_seconds,
        solve_seconds=solve_seconds,
    )

    # An integer solve that found nothing reports infinity: no objective.
    integer_objective = outcome.final_mip_objective

    if integer_objective is not None and not math.isfinite(integer_objective):
        integer_objective = None

    if config.solve_integer:
        result["integer_status"] = None if outcome.final_mip_status is None else outcome.final_mip_status.name
        result["integer_objective"] = integer_objective
        result["integer_seconds"] = statistics.final_mip_seconds
        result["gap"] = relative_gap(result["status"], result["objective"], integer_objective)

    # The solution: the model holds the last LP's values, or the integer solve's when one ran.
    solution: dict[str, Any] = {}

    if not record.solution:
        return {"result": result, "solution": solution, "call_seconds": call_seconds}

    if outcome.status not in LP_READABLE:
        solution["lp"] = None
        solution["lp_missing"] = f"the run ended {outcome.status.name}"
    elif config.solve_integer:
        # The values of the last LP are gone: the objective and the duals the last iteration saw stay.
        solution["lp"] = {"objective": seen["objective"], "columns": None, "duals": _list(seen["duals"])}
        solution["lp_missing"] = "the integer solve replaced the LP's values in the model"
    else:
        solution["lp"] = {
            "objective": seen["objective"],
            "columns": used_columns(model, cg, instance, graph),
            "duals": _list(seen["duals"]),
        }

    if config.solve_integer and integer_objective is not None:
        solution["integer"] = {
            "objective": integer_objective,
            "columns": used_columns(model, cg, instance, graph),
        }

    return {"result": result, "solution": solution, "call_seconds": call_seconds}


def _list(duals: Any) -> list[float] | None:
    """The duals as a list, or None when no iteration was seen."""
    return None if duals is None else duals.tolist()
