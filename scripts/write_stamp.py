#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""Writes the stamp of the rcspp that the environment of the interpreter holds.

``python scripts/write_stamp.py SUBMODULE``, with the git tree rcspp was built from (``external/rcspp-1``): the stamp
is its commit, the changes since it, and a digest of the files installed. ``scripts/setup_venvs.py`` runs it after each
build.
"""

import argparse
from pathlib import Path

from rcspp_runner.stamp import write_stamp

# MARK: The command


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="write_stamp.py", description=__doc__)
    parser.add_argument("submodule", type=Path, help="the git tree of rcspp, e.g. external/rcspp-1")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)

    stamp = write_stamp(args.submodule)
    print(f"stamp: {stamp['commit'][:9]}, dirty: {stamp['dirty']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
