#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The command line: ``python -m rcspp_runner <command> <argument>``, run with the interpreter of the environment
whose rcspp is meant."""

import argparse
from pathlib import Path

from rcspp_runner.stamp import write_stamp


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rcspp_runner", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    stamp = commands.add_parser(
        "stamp", help="write this environment's stamp, from the git tree its rcspp was built from"
    )
    stamp.add_argument("submodule", type=Path, help="the git tree of rcspp, e.g. external/rcspp-1")
    args = parser.parse_args(argv)

    if args.command == "stamp":
        stamp_written = write_stamp(args.submodule)
        print(f"stamp: {stamp_written['commit'][:9]}, dirty: {stamp_written['dirty']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
