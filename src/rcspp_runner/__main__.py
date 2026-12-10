#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The command line: ``python -m rcspp_runner <command> <argument>``, run with the interpreter of the environment
whose rcspp is meant."""

import argparse
import sys
from pathlib import Path

from rcspp_runner.config import ConfigError
from rcspp_runner.run import EXIT_CODES, run_file
from rcspp_runner.stamp import StampError, write_stamp
from rcspp_runner.study import StudyError, write_points


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rcspp_runner", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    stamp = commands.add_parser(
        "stamp", help="write this environment's stamp, from the git tree its rcspp was built from"
    )
    stamp.add_argument("submodule", type=Path, help="the git tree of rcspp, e.g. external/rcspp-1")
    run = commands.add_parser("run", help="run a file with this environment's rcspp, in a new folder of runs/")
    run.add_argument("file", type=Path, help="the YAML file of one run")
    study = commands.add_parser("study", help="write the run files of a study into points/<study>/")
    study.add_argument("file", type=Path, help="the YAML file of the study")
    args = parser.parse_args(argv)

    if args.command == "stamp":
        stamp_written = write_stamp(args.submodule)
        print(f"stamp: {stamp_written['commit'][:9]}, dirty: {stamp_written['dirty']}")

    if args.command == "run":
        try:
            folder, outcome = run_file(args.file)
        except (ConfigError, StampError, FileNotFoundError) as error:
            print(f"error: {error}", file=sys.stderr)
            return EXIT_CODES["refused"]

        print(f"{outcome}: {folder}")
        return EXIT_CODES[outcome]

    if args.command == "study":
        try:
            points = write_points(args.file)
        except StudyError as error:
            print(f"error: {error}", file=sys.stderr)
            return EXIT_CODES["refused"]

        print(f"{len(points)} points in {points[0].parent}")

        for point in points:
            print(f"  {point.stem}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
