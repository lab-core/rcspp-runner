#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""Runs one run file with the rcspp of the environment whose interpreter runs this script.

``python scripts/run_file.py FILE [--output FOLDER] [--round K]``. The run is written in a new folder of ``runs/`` (or
of FOLDER, which may already hold other runs), named ``<name>-<commit>-r<k>``: ``k`` is the first free number, or K
when it is given (a folder that exists is then an error). The exit code is 0 for a finished run, 1 for a crash or an
interrupt, and 2 for a run this rcspp cannot honour, a file that is not a run or a round that exists.
"""

import argparse
import sys
from pathlib import Path

from rcspp_runner.config import ConfigError
from rcspp_runner.run import EXIT_CODES, RUNS, run_file
from rcspp_runner.stamp import StampError

# MARK: The command


def positive_int(text: str) -> int:
    """A whole number of at least 1, for an argument's ``type``; what is not a number is argparse's own error."""
    number = int(text)

    if number < 1:
        raise argparse.ArgumentTypeError(f"expected at least 1, got {number}")

    return number


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run_file.py", description=__doc__)
    parser.add_argument("file", type=Path, help="the YAML file of one run")
    parser.add_argument("--output", type=Path, help="the folder that holds the run folders (default: runs/)")
    parser.add_argument("--round", type=positive_int, help="the number of the run's folder (default: the first free)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)

    try:
        folder, outcome = run_file(args.file, args.output or RUNS, args.round)
    except (ConfigError, StampError, FileNotFoundError, FileExistsError) as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_CODES["refused"]

    print(f"{outcome}: {folder}")
    return EXIT_CODES[outcome]


if __name__ == "__main__":
    raise SystemExit(main())
