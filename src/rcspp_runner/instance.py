#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""A vehicle routing problem with time windows, read from a file in Solomon's format."""

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path

#: The repository's root: the runner is installed editable, so this file is in its ``src/``.
ROOT = Path(__file__).resolve().parents[2]

#: What an LFS pointer file starts with: a file that was not pulled holds this instead of its content.
LFS_POINTER = b"version https://git-lfs"


@dataclass(frozen=True)
class Customer:
    """A customer, or the depot (number 0): where it is, what it asks for and when."""

    number: int
    x: float
    y: float
    demand: float
    ready_time: float
    due_time: float
    service_time: float


@dataclass(frozen=True)
class Instance:
    """The vehicles and the customers, the depot first."""

    name: str
    vehicles: int
    capacity: float
    customers: list[Customer]

    @property
    def depot(self) -> Customer:
        return self.customers[0]


def distance(first: Customer, second: Customer) -> float:
    """The Euclidean distance between two customers, also the travel time."""
    return math.hypot(second.x - first.x, second.y - first.y)


# MARK: Finding and reading


def is_pointer(path: Path) -> bool:
    """Whether `path` is an LFS pointer: a file that was not pulled."""
    with path.open("rb") as file:
        return file.read(len(LFS_POINTER)) == LFS_POINTER


def find_instance(value: str, root: Path = ROOT) -> Path:
    """The file an instance names: an existing path, or ``value`` (``.txt`` added without an extension) in the
    ``instances/`` folder of a submodule under ``root/external/``.

    The Solomon files are git LFS files, pulled for one submodule only: the first file that is not a pointer is the
    one, so that both environments read the same file. Anything else is an error that says where it looked.
    """
    given = Path(value)
    name = given.name if given.suffix else given.name + ".txt"
    found = [given] if given.is_file() else sorted(root.glob(f"external/*/instances/{name}"))

    for path in found:
        if is_pointer(path):
            continue

        return path

    if found:
        raise FileNotFoundError(f"instance {value!r}: {found[0]} is an LFS pointer, run `git lfs pull` there")

    raise FileNotFoundError(f"instance {value!r}: not a file, and no {name} in {root / 'external/*/instances'}")


def read_solomon(path: Path) -> Instance:
    """Reads a Solomon file: a title line, the line with the number of vehicles and their capacity, then one line of
    seven numbers per customer (number, x, y, demand, ready time, due time, service time), the depot first. Other
    lines are headers.
    """
    lines = path.read_text(encoding="utf-8").splitlines()
    vehicles: tuple[int, float] | None = None
    customers: list[Customer] = []

    for line in lines[1:]:
        try:
            numbers = [float(field) for field in line.split()]
        except ValueError:
            continue

        if len(numbers) == 2 and vehicles is None:
            vehicles = (int(numbers[0]), numbers[1])
        elif len(numbers) == 7:
            customers.append(Customer(int(numbers[0]), *numbers[1:]))

    if vehicles is None or not customers:
        raise ValueError(f"{path}: no vehicle line or no customers")

    if [customer.number for customer in customers] != list(range(len(customers))):
        raise ValueError(f"{path}: the customers must be numbered 0, 1, 2, ..., the depot 0")

    # The title line gives the full instance's name (C101 in C101_25.txt): the file's is clearer.
    return Instance(path.stem, vehicles[0], vehicles[1], customers)


def file_digest(path: Path) -> str:
    """The sha256 of a file's bytes: two runs that read the same digest read the same instance."""
    return hashlib.sha256(path.read_bytes()).hexdigest()
