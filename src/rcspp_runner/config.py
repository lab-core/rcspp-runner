#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The config of one run: what a YAML file says, as typed values.

One file describes exactly one run. The file names no version of rcspp: the environment the runner is started in
decides which one runs. Only what every version honours is a key here. Unknown keys, duplicate keys and values of
the wrong kind are refused, with the path of the key (``pricing.stages[1].algoritm``).
"""

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

#: The groups an iteration line may hold besides its core fields.
ITERATION_GROUPS = ("times", "pricers", "duals")
#: The master's LP solvers.
SOLVERS = ("highspy", "gurobipy")
#: The ways a run starts.
STARTS = ("single-customer",)


class ConfigError(ValueError):
    """A file that does not say a run."""


# MARK: The blocks


@dataclass(frozen=True, kw_only=True)
class GraphConfig:
    #: The size of the ng-route neighbourhoods; 0 builds the graph without ng-routes.
    ng_size: int = 0


@dataclass(frozen=True, kw_only=True)
class MasterConfig:
    #: The LP solver of the master.
    solver: str = "highspy"
    #: The solver's threads.
    threads: int = 1
    #: Solver options, passed to the solver as they are.
    options: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, kw_only=True)
class StageConfig:
    #: The engine's algorithm of the stage.
    algorithm: str
    #: The other keys of the stage: fields of the engine's ``AlgorithmParams``, checked when the run is built.
    params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, kw_only=True)
class PricingConfig:
    #: The pricer's stages, in order.
    stages: tuple[StageConfig, ...] = (StageConfig(algorithm="simple"),)


@dataclass(frozen=True, kw_only=True)
class LimitsConfig:
    #: The most iterations; None for no limit.
    max_iterations: int | None = None
    #: The run's time limit in seconds; None for no limit.
    timeout_s: float | None = None


@dataclass(frozen=True, kw_only=True)
class RecordConfig:
    #: The groups of ITERATION_GROUPS each iteration line holds; () for the core fields only, None for no file.
    iterations: tuple[str, ...] | None = ()
    #: Whether the last LP's solution is written.
    solution: bool = True
    #: Whether the process's peak memory and processor time are recorded.
    process: bool = True
    #: A log line every this many iterations; 0 logs nothing.
    log_frequency: int = 10


@dataclass(frozen=True, kw_only=True)
class RunConfig:
    #: The instance: a name, or a path.
    instance: str
    #: A label, the run folder's name; the file's name when the file has none. Not part of the digest.
    name: str
    graph: GraphConfig = field(default_factory=GraphConfig)
    master: MasterConfig = field(default_factory=MasterConfig)
    pricing: PricingConfig = field(default_factory=PricingConfig)
    #: How the master starts.
    start: str = "single-customer"
    limits: LimitsConfig = field(default_factory=LimitsConfig)
    #: A column improves when its reduced cost is below minus this.
    reduced_cost_tolerance: float = 1e-9
    #: Whether the model is solved with integer columns after the loop.
    solve_integer: bool = False
    record: RecordConfig = field(default_factory=RecordConfig)


# MARK: Reading


def check_keys(data: Any, allowed: tuple[str, ...], path: str) -> dict[str, Any]:
    """`data` as a mapping whose keys are all in `allowed`."""
    if not isinstance(data, dict):
        raise ConfigError(f"{path or 'the file'}: expected a mapping")

    for key in data:
        if key not in allowed:
            raise ConfigError(f"{path + '.' if path else ''}{key}: unknown key (expected one of {', '.join(allowed)})")

    return data


def read(
    data: dict[str, Any],
    key: str,
    kinds: type | tuple[type, ...],
    default: Any,
    path: str,
    minimum: float | None = None,
) -> Any:
    """The value of `key`, or `default`; an error unless it is of `kinds` and at least `minimum`.

    A boolean is never a number, and an integer is a float.
    """
    value = data.get(key, default)
    kinds = kinds if isinstance(kinds, tuple) else (kinds,)
    where = f"{path + '.' if path else ''}{key}"
    wanted = " or ".join("null" if kind is type(None) else kind.__name__ for kind in kinds)

    if isinstance(value, bool) and bool not in kinds:
        raise ConfigError(f"{where}: expected {wanted}, got a boolean")

    if isinstance(value, int) and not isinstance(value, bool) and float in kinds and int not in kinds:
        value = float(value)

    if not isinstance(value, kinds):
        raise ConfigError(f"{where}: expected {wanted}, got {type(value).__name__}")

    if minimum is not None and value is not None and value < minimum:
        raise ConfigError(f"{where}: must be at least {minimum}, got {value}")

    return value


def parse_config(data: Any, name: str) -> RunConfig:
    """The config a mapping says; `name` is the label when the mapping has none."""
    top = check_keys(
        data,
        ("name", "instance", "graph", "master", "pricing", "start", "limits")
        + ("reduced_cost_tolerance", "solve_integer", "record"),
        "",
    )

    if "instance" not in top:
        raise ConfigError("instance: required")

    # The name is the run folder's: letters, digits, dots, dashes and underscores.
    label = read(top, "name", str, name, "")

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", label):
        raise ConfigError(
            f"name: {label!r} must be letters, digits, dots, dashes and underscores, not starting with one"
        )

    # The blocks, each a mapping of known keys.
    graph = check_keys(read(top, "graph", dict, {}, ""), ("ng_size",), "graph")
    master = check_keys(read(top, "master", dict, {}, ""), ("solver", "threads", "options"), "master")
    pricing = check_keys(read(top, "pricing", dict, {}, ""), ("stages",), "pricing")
    limits = check_keys(read(top, "limits", dict, {}, ""), ("max_iterations", "timeout_s"), "limits")
    record = check_keys(
        read(top, "record", dict, {}, ""), ("iterations", "solution", "process", "log_frequency"), "record"
    )

    # The pricer's stages: `algorithm`, and the rest of the keys as the engine's parameters.
    stages: list[StageConfig] = []
    given = read(pricing, "stages", list, [{"algorithm": "simple"}], "pricing")

    if not given:
        raise ConfigError("pricing.stages: at least one stage")

    for position, stage in enumerate(given):
        where = f"pricing.stages[{position}]"

        if not isinstance(stage, dict):
            raise ConfigError(f"{where}: expected a mapping")

        if "algorithm" not in stage:
            raise ConfigError(f"{where}.algorithm: required")

        algorithm = read(stage, "algorithm", str, None, where)
        stages.append(StageConfig(algorithm=algorithm, params={k: v for k, v in stage.items() if k != "algorithm"}))

    # The groups of the iteration lines: a list, or false for no file.
    groups = read(record, "iterations", (list, bool), [], "record")

    if groups is True:
        raise ConfigError("record.iterations: expected a list of groups or false, got true")

    for group in [] if groups is False else groups:
        if group not in ITERATION_GROUPS:
            raise ConfigError(
                f"record.iterations: unknown group {group!r} (expected one of {', '.join(ITERATION_GROUPS)})"
            )

    solver = read(master, "solver", str, "highspy", "master")
    start = read(top, "start", str, "single-customer", "")

    if solver not in SOLVERS:
        raise ConfigError(f"master.solver: unknown solver {solver!r} (expected one of {', '.join(SOLVERS)})")

    if start not in STARTS:
        raise ConfigError(f"start: unknown start {start!r} (expected one of {', '.join(STARTS)})")

    return RunConfig(
        instance=read(top, "instance", str, None, ""),
        name=label,
        graph=GraphConfig(ng_size=read(graph, "ng_size", int, 0, "graph", minimum=0)),
        master=MasterConfig(
            solver=solver,
            threads=read(master, "threads", int, 1, "master", minimum=1),
            options=read(master, "options", dict, {}, "master"),
        ),
        pricing=PricingConfig(stages=tuple(stages)),
        start=start,
        limits=LimitsConfig(
            max_iterations=read(limits, "max_iterations", (int, type(None)), None, "limits", minimum=1),
            timeout_s=read(limits, "timeout_s", (float, type(None)), None, "limits", minimum=0),
        ),
        reduced_cost_tolerance=read(top, "reduced_cost_tolerance", float, 1e-9, "", minimum=0),
        solve_integer=read(top, "solve_integer", bool, False, ""),
        record=RecordConfig(
            iterations=None if groups is False else tuple(groups),
            solution=read(record, "solution", bool, True, "record"),
            process=read(record, "process", bool, True, "record"),
            log_frequency=read(record, "log_frequency", int, 10, "record", minimum=0),
        ),
    )


def read_config(path: Path) -> RunConfig:
    """The config of a YAML file (YAML 1.2, duplicate keys refused); its stem is the default name."""
    try:
        data = YAML(typ="safe").load(path.read_text(encoding="utf-8"))
    except YAMLError as error:
        raise ConfigError(f"{path}: {error}") from error

    try:
        return parse_config(data, path.stem)
    except ConfigError as error:
        raise ConfigError(f"{path}: {error}") from error


# MARK: Digest


def config_digest(config: RunConfig) -> str:
    """The sha256 of the config's canonical JSON, its name left out: two runs with the same digest ask the same
    question."""
    content = asdict(config)
    del content["name"]
    text = json.dumps(content, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("ascii")).hexdigest()
