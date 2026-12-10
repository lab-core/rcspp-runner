#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""Runs one run file with the rcspp of the environment whose interpreter runs this script.

``python scripts/run_file.py FILE [--output FOLDER]``. The run is written in a new folder of ``runs/`` (or of FOLDER,
which may already hold other runs). The exit code is 0 for a finished run, 1 for a crash or an interrupt, and 2 for a
run this rcspp cannot honour or a file that is not a run.
"""

import argparse
import sys
from pathlib import Path

from rcspp_runner.config import ConfigError
from rcspp_runner.run import EXIT_CODES, RUNS, run_file
from rcspp_runner.stamp import StampError

# MARK: The command


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run_file.py", description=__doc__)
    parser.add_argument("file", type=Path, help="the YAML file of one run")
    parser.add_argument("--output", type=Path, help="the folder that holds the run folders (default: runs/)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)

    try:
        folder, outcome = run_file(args.file, args.output or RUNS)
    except (ConfigError, StampError, FileNotFoundError) as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_CODES["refused"]

    print(f"{outcome}: {folder}")
    return EXIT_CODES[outcome]


if __name__ == "__main__":
    raise SystemExit(main())
