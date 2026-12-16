#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""What the drivers share: the parts of a run that do not depend on the API of rcspp's column generation.

Nothing here imports ``rcspp.column_generation``: a driver for an older API must be able to import it.
"""

import importlib
from collections import Counter
from typing import Any

from rcspp._core.graph import AlgorithmParams
from rcspp.graph import ALGORITHMS, BucketAlgorithmParams

from rcspp_runner.config import MasterConfig, RunConfig
from rcspp_runner.result import RunError

#: The keys of a stage that make its parameters bucket parameters: the width of the buckets, and the resources that
#: partition and sort the labels, by their position in the order the graph registers them (0 the cost, 1 the time, 2 the
#: load).
BUCKET_KEYS = ("bucket_width", "bucket_resource_pos", "sort_resource_pos")

#: The largest value a column has and still counts as unused: a solver's zero can be a rounding error away from it.
ZERO = 1e-9


# MARK: The master's model


def new_model(master: MasterConfig) -> Any:
    """An empty ``highspy`` or ``gurobipy`` model, silent, with the config's threads and options."""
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


def add_cover_rows(model: Any, count: int) -> None:
    """Appends `count` rows ``= 1`` to a model from :func:`new_model`: row ``i - 1`` is customer ``i``'s."""
    if hasattr(model, "addRow"):
        for _ in range(count):
            model.addRow(1.0, 1.0, 0, [], [])

        return

    gurobipy = importlib.import_module("gurobipy")

    for _ in range(count):
        model.addLConstr(gurobipy.LinExpr(), gurobipy.GRB.EQUAL, 1.0)

    model.update()


# MARK: The pricer


def engine_stages(config: RunConfig) -> list[tuple[str, AlgorithmParams | BucketAlgorithmParams, str | None]]:
    """The config's pricing stages as the engine takes them: the algorithm, its parameters and the direction. A stage's
    ``direction`` is the direction; with any of :data:`BUCKET_KEYS` the parameters are ``BucketAlgorithmParams``, else
    ``AlgorithmParams``; every other key is a field of ``AlgorithmParams``."""
    stages: list[tuple[str, AlgorithmParams | BucketAlgorithmParams, str | None]] = []

    for position, stage in enumerate(config.pricing.stages):
        where = f"pricing.stages[{position}]"
        direction = None
        bucket = {name: value for name, value in stage.params.items() if name in BUCKET_KEYS}
        params: AlgorithmParams | BucketAlgorithmParams = AlgorithmParams()

        if stage.algorithm not in ALGORITHMS:
            raise RunError(f"{where}.algorithm: {stage.algorithm!r} is not one of {', '.join(ALGORITHMS)}")

        if bucket:
            try:
                params = BucketAlgorithmParams(**bucket)
            except (TypeError, ValueError) as error:
                raise RunError(f"{where}: the engine refuses the bucket keys {bucket!r}: {error}") from error

        for name, value in stage.params.items():
            if name == "direction":
                direction = value
            elif name in BUCKET_KEYS:
                continue
            elif not hasattr(params, name):
                raise RunError(f"{where}.{name}: not a field of AlgorithmParams")
            else:
                try:
                    setattr(params, name, value)
                except (AttributeError, TypeError) as error:
                    raise RunError(f"{where}.{name}: the engine refuses {value!r}: {error}") from error

        stages.append((stage.algorithm, params, direction))

    return stages


# MARK: The solution


def route_rows(path: list[int]) -> list[list[float]]:
    """The rows a route covers: its customers, the row of customer ``i`` being ``i - 1``, the coefficient counting the
    visits."""
    return [[customer - 1, float(count)] for customer, count in sorted(Counter(path[1:-1]).items())]
