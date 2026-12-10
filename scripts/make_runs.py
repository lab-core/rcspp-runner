#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The runs of a matrix: one run file for each combination of a few values.

``python scripts/make_runs.py MATRIX [--output FOLDER]``. A matrix file (committed) says a base run and the axes that
vary; this script writes one run file for each combination of the axes into ``generated/<matrix>/`` (not committed: it
is derived), or into FOLDER, named after the axes. It runs nothing: a run file is run by the interpreter of the
environment whose rcspp is meant.
"""

import argparse
import copy
import itertools
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from rcspp_runner.config import ConfigError, parse_config
from rcspp_runner.instance import ROOT
from rcspp_runner.run import EXIT_CODES

#: The folder of the generated runs, one folder for each matrix.
GENERATED = ROOT / "generated"

#: The longest run name: a run folder adds a commit and a number, and Windows paths are short.
LONGEST_NAME = 100


class MatrixError(ValueError):
    """A matrix file that does not say a matrix, or one of its runs that is not a run."""


@dataclass(frozen=True)
class Axis:
    """A key of the run file and the values it takes, each with its label."""

    #: The key, dotted for a nested one (``graph.ng_size``).
    key: str
    #: The label of each value (what the run's name says) and the value.
    entries: tuple[tuple[str, Any], ...]


@dataclass(frozen=True)
class Matrix:
    """The base run, the axes and the combinations left out (key to label)."""

    base: dict[str, Any]
    axes: tuple[Axis, ...]
    exclude: tuple[dict[str, str], ...]


# MARK: Reading


def label_of(value: Any) -> str:
    """What a run's name says of a scalar value, written as YAML writes it."""
    if value is None:
        return "null"

    if isinstance(value, bool):
        return "true" if value else "false"

    return str(value)


def load_yaml(path: Path) -> Any:
    """The content of a YAML file; an error that names the file."""
    try:
        return YAML(typ="safe").load(path.read_text(encoding="utf-8"))
    except (YAMLError, OSError) as error:
        raise MatrixError(f"{path}: {error}") from error


def read_axis(key: str, given: Any, path: Path) -> Axis:
    """An axis from a list of scalars (each its own label) or a mapping of labels to values (any value)."""
    where = f"{path}: axes.{key}"

    if not key or any(not part for part in key.split(".")):
        raise MatrixError(f"{path}: axes: {key!r} is not a key (a dotted key has no empty part)")

    if isinstance(given, dict):
        entries = [(str(label), value) for label, value in given.items()]
    elif isinstance(given, list):
        if any(isinstance(value, (dict, list)) for value in given):
            raise MatrixError(f"{where}: a list holds scalars; give a mapping of labels to name a block")

        entries = [(label_of(value), value) for value in given]
    else:
        raise MatrixError(f"{where}: expected a list or a mapping of labels")

    if not entries:
        raise MatrixError(f"{where}: no values")

    labels = [label for label, _ in entries]

    if len(set(labels)) != len(labels):
        raise MatrixError(f"{where}: two values with the same label")

    return Axis(key, tuple(entries))


def read_matrix(path: Path) -> Matrix:
    """The matrix a file says: ``base`` (a mapping, or the path of a run file relative to the matrix file), ``axes`` and
    ``exclude``."""
    data = load_yaml(path)

    if not isinstance(data, dict):
        raise MatrixError(f"{path}: expected a mapping")

    for key in data:
        if key not in ("base", "axes", "exclude"):
            raise MatrixError(f"{path}: {key}: unknown key (expected one of base, axes, exclude)")

    # The base run.
    base = data.get("base", {})

    if isinstance(base, str):
        base = load_yaml(path.parent / base)

    if not isinstance(base, dict):
        raise MatrixError(f"{path}: base: expected a mapping or the path of a run file")

    # The axes: no key inside another's (graph and graph.ng_size would set the same value twice).
    given = data.get("axes")

    if not isinstance(given, dict) or not given:
        raise MatrixError(f"{path}: axes: expected a mapping of at least one axis")

    axes = tuple(read_axis(str(key), values, path) for key, values in given.items())

    for first, second in itertools.permutations(axes, 2):
        if second.key.startswith(first.key + "."):
            raise MatrixError(f"{path}: axes: {second.key} is inside {first.key}")

    # What is left out: partial runs by label. A key or a label that is no axis' is a typo.
    exclude: list[dict[str, str]] = []

    for position, left_out in enumerate(data.get("exclude", [])):
        where = f"{path}: exclude[{position}]"

        if not isinstance(left_out, dict) or not left_out:
            raise MatrixError(f"{where}: expected a mapping of axes to labels")

        labelled: dict[str, str] = {}

        for key, value in left_out.items():
            axis = next((axis for axis in axes if axis.key == key), None)

            if axis is None:
                raise MatrixError(f"{where}.{key}: not an axis")

            if label_of(value) not in [label for label, _ in axis.entries]:
                raise MatrixError(f"{where}.{key}: {label_of(value)!r} is not a label of the axis")

            labelled[str(key)] = label_of(value)

        exclude.append(labelled)

    return Matrix(base, axes, tuple(exclude))


# MARK: The runs


def set_key(content: dict[str, Any], key: str, value: Any) -> None:
    """Sets the value of a dotted key, making the mappings in between."""
    *parents, last = key.split(".")

    for part in parents:
        content = content.setdefault(part, {})

        if not isinstance(content, dict):
            raise MatrixError(f"{key}: {part} is not a mapping in the base")

    content[last] = copy.deepcopy(value)


def expand(matrix: Matrix) -> list[tuple[str, dict[str, Any]]]:
    """Every run of the product, as its name and its run file's content: the base with each axis' value, in the
    order of the axes (the first varies slowest). The name is ``key-label`` for each axis, joined by ``__``."""
    runs: list[tuple[str, dict[str, Any]]] = []

    for combination in itertools.product(*(axis.entries for axis in matrix.axes)):
        labels = {axis.key: label for axis, (label, _) in zip(matrix.axes, combination, strict=True)}

        if any(all(labels[key] == label for key, label in left_out.items()) for left_out in matrix.exclude):
            continue

        name = "__".join(f"{key}-{label}" for key, label in labels.items())
        content: dict[str, Any] = {"name": name}
        content.update(copy.deepcopy(matrix.base))
        content["name"] = name

        for axis, (_, value) in zip(matrix.axes, combination, strict=True):
            set_key(content, axis.key, value)

        runs.append((name, content))

    return runs


def write_runs(path: Path, folder: Path | None = None) -> list[Path]:
    """Writes the runs of the matrix file `path` into `folder` (``generated/<matrix>/`` by default), one run file each,
    and returns their paths.

    Every run is checked as the runner checks a file (the config's loader), and nothing is written unless all of them
    pass. A folder that holds anything is refused: regenerating into it would leave runs that no longer belong. An
    empty one is used.
    """
    matrix = read_matrix(path)
    runs = expand(matrix)

    if folder is None:
        folder = GENERATED / path.stem

    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise MatrixError(f"{folder} exists and is not empty: remove it to generate the matrix again")

    if not runs:
        raise MatrixError(f"{path}: every run is excluded")

    for name, content in runs:
        if len(name) > LONGEST_NAME:
            raise MatrixError(f"run {name}: longer than {LONGEST_NAME} characters, give the values shorter labels")

        try:
            parse_config(content, name)
        except ConfigError as error:
            raise MatrixError(f"run {name}: {error}") from error

    # Round-trip mode keeps the order of the keys, the name first.
    yaml = YAML()
    yaml.default_flow_style = False
    folder.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    for name, content in runs:
        run = folder / f"{name}.yaml"

        with run.open("w", encoding="utf-8", newline="\n") as file:
            yaml.dump(content, file)

        written.append(run)

    return written


# MARK: The command


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="make_runs.py", description=__doc__)
    parser.add_argument("matrix", type=Path, help="the YAML file of the matrix")
    parser.add_argument(
        "--output", type=Path, help="the folder to write the run files into (default: generated/<matrix>/)"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)

    try:
        runs = write_runs(args.matrix, args.output)
    except MatrixError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_CODES["refused"]

    print(f"{len(runs)} run files in {runs[0].parent}")

    for run in runs:
        print(f"  {run.stem}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
