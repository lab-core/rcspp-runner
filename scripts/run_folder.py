#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""Runs the run files of a folder, one subprocess for each run.

``python scripts/run_folder.py FOLDER [--repeats N] [--python PATH ...] [--output OUT] [--timeout SECONDS]``. Every
``.yml`` and ``.yaml`` file of FOLDER (not its subfolders) is run N times with each interpreter given (``--python`` more
than once, one environment each; the interpreter that runs this script by default), as
``PATH scripts/run_file.py FILE``. The order is the repeats outermost, then the files, then the interpreters
innermost, so the runs of one file on each version are close in time. The run folders are the runner's own, one new
``-r<k>`` each, in ``runs/`` or in OUT.

A run that does not finish does not stop the batch: the exit code is 1 if any did not, 2 if nothing was run. A run
still going after SECONDS is killed, for a run that hangs past its own time limit: its folder has no ``result.json``.
Ctrl-C stops the batch after the run in progress has written its interrupted record.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

from rcspp_runner.run import EXIT_CODES

#: The extensions of a run file.
SUFFIXES = (".yml", ".yaml")

#: The script that runs one file, beside this one.
RUN_FILE = Path(__file__).resolve().with_name("run_file.py")


# MARK: A run


def run_command(command: list[str], timeout: float | None = None) -> int:
    """Runs a command with this terminal's output and returns its exit code. On Ctrl-C it waits for the command, which
    got the same Ctrl-C and writes its interrupted record, and raises the interrupt. Past `timeout` seconds it kills
    the command and raises ``subprocess.TimeoutExpired``: a run killed so has no ``result.json`` and its metadata still
    say it was running."""
    with subprocess.Popen(command) as process:
        try:
            return process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            raise


# MARK: The command


def positive_int(text: str) -> int:
    """A whole number of at least 1, for an argument's ``type``; what is not a number is argparse's own error."""
    number = int(text)

    if number < 1:
        raise argparse.ArgumentTypeError(f"expected at least 1, got {number}")

    return number


def positive_seconds(text: str) -> float:
    """A number of seconds above 0, for an argument's ``type``."""
    seconds = float(text)

    if not seconds > 0:
        raise argparse.ArgumentTypeError(f"expected more than 0, got {text}")

    return seconds


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run_folder.py", description=__doc__)
    parser.add_argument("folder", type=Path, help="the folder of run files")
    parser.add_argument("--repeats", type=positive_int, default=1, help="how many times each file is run (default: 1)")
    parser.add_argument(
        "--python",
        action="append",
        help="an interpreter to run each file with; give it once for each environment (default: this one)",
    )
    parser.add_argument("--output", type=Path, help="the folder that holds the run folders (default: runs/)")
    parser.add_argument(
        "--timeout",
        type=positive_seconds,
        help="kill a run still going after this many seconds (default: never); set it above the run's own limit",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = make_parser().parse_args(argv)

    files = sorted(file for file in args.folder.iterdir() if file.suffix in SUFFIXES) if args.folder.is_dir() else []

    # Everything that can refuse the batch comes first.
    if not files:
        print(f"error: {args.folder}: no .yml or .yaml run file to run", file=sys.stderr)
        return EXIT_CODES["refused"]

    # An interpreter is run by the full path found for it: a relative path with slashes does not start on Windows.
    pythons: list[str] = []

    for given in args.python or [sys.executable]:
        found = shutil.which(given)

        if found is None:
            print(f"error: --python {given}: not found", file=sys.stderr)
            return EXIT_CODES["refused"]

        pythons.append(found)

    # The runner's own option, given to each run when it is given here.
    output = ["--output", str(args.output.resolve())] if args.output else []

    # The batch: a run that does not finish is kept for the summary, and the next one starts.
    total = args.repeats * len(files) * len(pythons)
    started = 0
    failed: list[str] = []

    try:
        for repeat in range(1, args.repeats + 1):
            for file in files:
                for python in pythons:
                    started += 1
                    what = f"{file.name} with {python}, repeat {repeat}"
                    print(f"[{started}/{total}] {what}", flush=True)

                    try:
                        code = run_command([python, str(RUN_FILE), str(file.resolve()), *output], args.timeout)
                    except KeyboardInterrupt:
                        failed.append(f"interrupted: {what}")
                        raise
                    except subprocess.TimeoutExpired:
                        failed.append(f"killed after {args.timeout:g} s: {what}")
                        continue

                    if code != 0:
                        failed.append(f"exit {code}: {what}")
    except KeyboardInterrupt:
        print(f"interrupted: {total - started} runs not started", file=sys.stderr)

    print(f"{started - len(failed)} of {total} runs finished")

    for line in failed:
        print(f"  {line}")

    return 0 if started == total and not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
