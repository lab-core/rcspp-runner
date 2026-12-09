#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The driver for rcspp's column generation over the user's own model: ``ColumnGeneration(model, params)``.

The master is a ``highspy`` or ``gurobipy`` model that this driver builds: one ``= 1`` row per customer, row ``i - 1``
for customer ``i``, and one starting route per customer (depot, customer, depot) as the model's own variables, columns
0 to n - 1. The loop adds the priced routes after them.
"""

import importlib
import math
import time
from collections import Counter
from collections.abc import Callable
from typing import Any

from rcspp._core.graph import AlgorithmParams
from rcspp.column_generation import (
    ColumnGeneration,
    ColumnGenerationParams,
    ColumnGenerationStatus,
    GraphPricer,
    IterationInfo,
    PricingStage,
)
from rcspp.graph import ALGORITHMS, ResourceGraph

from rcspp_runner.graph import get_sink, starting_costs
from rcspp_runner.instance import Instance
from rcspp_runner.result import RunError, new_result, relative_gap
from rcspp_runner.spec import MasterSpec, Spec

#: The largest value a column has and still counts as unused: a solver's zero can be a rounding error away from it.
ZERO = 1e-9

#: The statuses after which the model holds the last LP's solution.
LP_READABLE = (
    ColumnGenerationStatus.Optimal,
    ColumnGenerationStatus.NotProven,
    ColumnGenerationStatus.IterationLimit,
    ColumnGenerationStatus.Stopped,
)


# MARK: The master


def new_model(master: MasterSpec) -> Any:
    """An empty ``highspy`` or ``gurobipy`` model, silent, with the spec's threads and options."""
    if master.solver == "highspy":
        highspy = importlib.import_module("highspy")
        model = highspy.Highs()
        model.setOptionValue("output_flag", False)
        model.setOptionValue("threads", master.threads)

        for name, value in master.options.items():
            if model.setOptionValue(name, value) == highspy.HighsStatus.kError:
                raise RunError(f"master.options.{name}: HiGHS refuses {value!r}")

        return model

    try:
        gurobipy = importlib.import_module("gurobipy")
    except ImportError as error:
        raise RunError("master.solver: gurobipy is not installed in this environment") from error

    model = gurobipy.Model()
    model.Params.OutputFlag = 0
    model.Params.Threads = master.threads

    for name, value in master.options.items():
        try:
            model.setParam(name, value)
        except (gurobipy.GurobiError, TypeError) as error:
            raise RunError(f"master.options.{name}: Gurobi refuses {value!r}: {error}") from error

    return model


def master_model(master: MasterSpec, instance: Instance, graph: ResourceGraph) -> Any:
    """The model: a row ``= 1`` per customer and a starting route per customer."""
    model = new_model(master)
    costs = starting_costs(instance, graph)

    if master.solver == "highspy":
        highspy = importlib.import_module("highspy")

        for _ in costs:
            model.addRow(1.0, 1.0, 0, [], [])

        for row, cost in enumerate(costs):
            model.addCol(cost, 0.0, highspy.kHighsInf, 1, [row], [1.0])

        return model

    gurobipy = importlib.import_module("gurobipy")

    for _ in costs:
        model.addLConstr(gurobipy.LinExpr(), gurobipy.GRB.EQUAL, 1.0)

    model.update()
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


def graph_pricer(spec: Spec, graph: ResourceGraph) -> GraphPricer:
    """The pricer of the spec's stages: each stage's ``direction`` goes to the stage, every other key is a field of the
    engine's ``AlgorithmParams``."""
    stages: list[PricingStage] = []

    for position, stage in enumerate(spec.pricing.stages):
        where = f"pricing.stages[{position}]"
        params = AlgorithmParams()
        direction = None

        if stage.algorithm not in ALGORITHMS:
            raise RunError(f"{where}.algorithm: {stage.algorithm!r} is not one of {', '.join(ALGORITHMS)}")

        for name, value in stage.params.items():
            if name == "direction":
                direction = value
            elif not hasattr(params, name):
                raise RunError(f"{where}.{name}: not a field of AlgorithmParams")
            else:
                try:
                    setattr(params, name, value)
                except (AttributeError, TypeError) as error:
                    raise RunError(f"{where}.{name}: the engine refuses {value!r}: {error}") from error

        stages.append(PricingStage(algorithm=stage.algorithm, params=params, direction=direction))

    return GraphPricer(graph, stages)


# MARK: The iteration lines


def iteration_line(info: IterationInfo, groups: tuple[str, ...]) -> dict[str, Any]:
    """One line of ``iterations.jsonl``: the core fields, and the groups asked for. A field this version has no value
    for is None."""
    line: dict[str, Any] = {
        "iteration": info.iteration,
        "objective": info.objective,
        "lower_bound": None,
        "new_columns": info.new_columns,
        "total_columns": info.total_columns,
        "elapsed_seconds": info.elapsed_seconds,
    }

    if "times" in groups:
        line["relaxation_seconds"] = None
        line["pricing_seconds"] = info.pricing_seconds
        line["search_seconds"] = sum(stage.seconds for pricer in info.pricers for stage in pricer.stages)
        line["column_add_seconds"] = None
        line["master_and_add_seconds"] = info.master_seconds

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
    routes += [(column.id, column.cost, column.path_node_ids) for column in cg.columns]

    for identifier, cost, path in routes:
        if abs(values[identifier]) <= ZERO:
            continue

        visits = sorted(Counter(path[1:-1]).items())
        used.append(
            {
                "id": identifier,
                "value": values[identifier],
                "cost": cost,
                "path": path,
                "rows": [[customer - 1, float(count)] for customer, count in visits],
            }
        )

    return used


# MARK: Running


def run(spec: Spec, instance: Instance, graph: ResourceGraph, emit: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    """Builds the run, runs it and reads what it left; see :mod:`rcspp_runner.drivers`."""
    record = spec.record
    model = master_model(spec.master, instance, graph)
    pricer = graph_pricer(spec, graph)

    # The hook is set only when something needs the iterations: a timing run without a file has none.
    seen: dict[str, Any] = {"search_seconds": 0.0, "objective": None, "duals": None}

    def on_iteration(info: IterationInfo) -> None:
        seen["objective"] = info.objective
        seen["duals"] = info.duals
        seen["search_seconds"] += sum(stage.seconds for pricer in info.pricers for stage in pricer.stages)

        if record.iterations is not None:
            emit(iteration_line(info, record.iterations))

    hooked = record.iterations is not None or record.solution
    params = ColumnGenerationParams(
        max_iterations=math.inf if spec.limits.max_iterations is None else spec.limits.max_iterations,
        timeout_s=math.inf if spec.limits.timeout_s is None else spec.limits.timeout_s,
        reduced_cost_tolerance=spec.reduced_cost_tolerance,
        log_frequency=record.log_frequency,
        on_iteration=on_iteration if hooked else None,
    )
    cg = ColumnGeneration(model, params)
    cg.add_pricer(pricer)

    started = time.perf_counter()
    outcome = cg.run(solve_integer=spec.solve_integer)
    seconds = time.perf_counter() - started

    # The loop's own seconds: the integer solve is inside run(), and apart.
    statistics = outcome.statistics
    solve_seconds = seconds - statistics.integer_seconds
    result = new_result(
        status=outcome.status.name,
        objective=outcome.objective,
        iterations=outcome.iterations,
        columns=statistics.generated_columns,
        artificial_columns=0,
        master_and_add_seconds=statistics.master_seconds,
        pricing_seconds=statistics.pricing_seconds,
        search_seconds=seen["search_seconds"] if hooked else None,
        other_seconds=solve_seconds - statistics.master_seconds - statistics.pricing_seconds,
        solve_seconds=solve_seconds,
    )

    # An integer solve that found nothing reports infinity: no objective.
    integer_objective = outcome.integer_objective

    if integer_objective is not None and not math.isfinite(integer_objective):
        integer_objective = None

    if spec.solve_integer:
        result["integer_status"] = None if outcome.integer_status is None else outcome.integer_status.name
        result["integer_objective"] = integer_objective
        result["integer_seconds"] = statistics.integer_seconds
        result["gap"] = relative_gap(result["status"], result["objective"], integer_objective)

    # The solution: the model holds the last LP's values, or the integer solve's when one ran.
    solution: dict[str, Any] = {}

    if not record.solution:
        return {"result": result, "solution": solution}

    if outcome.status not in LP_READABLE:
        solution["lp"] = None
        solution["lp_missing"] = f"the run ended {outcome.status.name}"
    elif spec.solve_integer:
        # The values of the last LP are gone: the objective and the duals the last iteration saw stay.
        solution["lp"] = {"objective": seen["objective"], "columns": None, "duals": _list(seen["duals"])}
        solution["lp_missing"] = "the integer solve replaced the LP's values in the model"
    else:
        solution["lp"] = {
            "objective": seen["objective"],
            "columns": used_columns(model, cg, instance, graph),
            "duals": _list(seen["duals"]),
        }

    if spec.solve_integer and integer_objective is not None:
        solution["integer"] = {
            "objective": integer_objective,
            "columns": used_columns(model, cg, instance, graph),
        }

    return {"result": result, "solution": solution}


def _list(duals: Any) -> list[float] | None:
    """The duals as a list, or None when no iteration was seen."""
    return None if duals is None else duals.tolist()
