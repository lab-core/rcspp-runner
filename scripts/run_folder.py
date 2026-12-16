#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""Runs the run files of a folder, one subprocess for each run.

``python scripts/run_folder.py FOLDER [--repeats N] [--python PATH ...] [--output OUT] [--timeout SECONDS]
[--retry-timeouts] [--retry-crashes] [--dry-run]``. Every ``.yml`` and ``.yaml`` file of FOLDER (not its subfolders) is
run N times with each interpreter given (``--python`` more than once, one environment each; the interpreter that runs
this script by default), as ``PATH scripts/run_file.py FILE --round K``. The order is the rounds outermost, then the
files, then the interpreters innermost, so the runs of one file on each version are close in time.

The run folders are the runner's own, in ``runs/`` or in OUT, and each round has its name,
``<name>-<commit>-r<k>``: a batch started again over the same OUT does what is left. A round with a ``result.json`` is
done and is skipped; one that was interrupted, or that stopped when the batch did, is run again; one that was killed
(``--timeout``) or that crashed is skipped unless ``--retry-timeouts`` or ``--retry-crashes`` asks for it. The folder
of an attempt that is run again is moved to ``retried/`` in OUT. A folder whose config is not the file's (two files
with one name) stops the batch before it runs anything, and so does a file that is not a run, or whose instance is not
found (a name that is no file, or a git LFS pointer that was not pulled): every such instance is listed at once.

``--dry-run`` does all these checks and prints what would be run, then stops without running anything.

A run that does not finish does not stop the batch: the exit code is 1 if any did not, 2 if nothing was run. A run
still going after SECONDS is killed, for a run that hangs past its own time limit: its folder has no ``result.json``
and its outcome is ``killed``. Ctrl-C stops the batch after the run in progress has written its interrupted record.

To stop a batch without losing the run in progress, create a file named ``STOP`` in OUT (``touch OUT/STOP``): the batch
checks for it before each run, removes it and stops with the exit code 1, the runs not started left for a batch started
again. A ``STOP`` that is there when the batch starts stops it before its first run.
"""

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from run_file import positive_int

from rcspp_runner.config import ConfigError, config_digest, read_config
from rcspp_runner.instance import find_instance
from rcspp_runner.run import EXIT_CODES, METADATA_FILE, RESULT_FILE, RUNS, run_label, write_json
from rcspp_runner.stamp import read_stamp

#: The extensions of a run file.
SUFFIXES = (".yml", ".yaml")

#: The file whose presence in the output folder stops the batch before its next run.
STOP_FILE = "STOP"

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


# MARK: A run folder


def read_state(folder: Path) -> tuple[str, str | None] | None:
    """What a run folder says of its run: ``(outcome, config digest)``, or None when there is no folder.

    The outcome is ``finished`` when the folder has a ``result.json`` (written last), and otherwise the one the
    metadata gives: ``interrupted``, ``crashed``, ``refused``, ``killed`` (by this script) or ``running``, which a
    folder left by a stopped batch still says. A folder without readable metadata is ``running``.
    """
    if not folder.is_dir():
        return None

    try:
        metadata = json.loads((folder / METADATA_FILE).read_text(encoding="utf-8"))
    except OSError, ValueError:
        metadata = {}

    if (folder / RESULT_FILE).is_file():
        return "finished", metadata.get("config_digest")

    outcome = metadata.get("outcome", "running")
    return ("running" if outcome == "finished" else outcome), metadata.get("config_digest")


def mark_killed(folder: Path, timeout: float | None) -> None:
    """Says in a run's metadata that it was killed: otherwise it reads as a run that a stopped batch left going."""
    path = folder / METADATA_FILE

    if path.is_file():
        metadata = json.loads(path.read_text(encoding="utf-8"))
        metadata["outcome"] = "killed"
        metadata["killed_after_seconds"] = timeout
        write_json(path, metadata)


def set_aside(folder: Path, output: Path) -> None:
    """Moves the folder of an attempt that is run again to ``retried/`` in `output`, under a name that is free."""
    retried = output / "retried"
    retried.mkdir(parents=True, exist_ok=True)
    target = retried / folder.name
    number = 2

    while target.exists():
        target = retried / f"{folder.name}-{number}"
        number += 1

    folder.rename(target)


# MARK: The command


def positive_seconds(text: str) -> float:
    """A number of seconds above 0, for an argument's ``type``."""
    seconds = float(text)

    if not seconds > 0:
        raise argparse.ArgumentTypeError(f"expected more than 0, got {text}")

    return seconds


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run_folder.py", description=__doc__)
    parser.add_argument("folder", type=Path, help="the folder of run files")
    parser.add_argument(
        "--repeats",
        type=positive_int,
        default=1,
        help="the rounds each file is run, r1 to rN: a round that is done is skipped (default: 1)",
    )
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
    parser.add_argument(
        "--retry-timeouts", action="store_true", help="run again the runs that were killed by --timeout"
    )
    parser.add_argument("--retry-crashes", action="store_true", help="run again the runs that crashed")
    parser.add_argument(
        "--dry-run", action="store_true", help="check everything and print what would be run, without running it"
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

    # Every file is read first: one that is not a run stops the batch before anything is run, not half-way through.
    configs = {}

    for file in files:
        try:
            configs[file] = read_config(file)
        except ConfigError as error:
            print(f"error: {error}", file=sys.stderr)
            return EXIT_CODES["refused"]

    # So is every instance, all of them listed at once: a missing one found by the run 60 would cost hours.
    missing = []

    for instance in sorted({config.instance for config in configs.values()}):
        try:
            find_instance(instance)
        except FileNotFoundError as error:
            missing.append(str(error))

    if missing:
        print(f"error: {len(missing)} instances cannot be read:", file=sys.stderr)

        for line in missing:
            print(f"  {line}", file=sys.stderr)

        return EXIT_CODES["refused"]

    # The runner's own option, given to each run when it is given here; the runs are looked for where they go.
    output = args.output.resolve() if args.output else RUNS
    option = ["--output", str(output)] if args.output else []

    # A run folder is named after the file's name and the commit of its interpreter's rcspp, which the stamp of the
    # environment says (the same one the run reads), and the round.
    stamps = {}

    for python in pythons:
        stamp = read_stamp(Path(python).absolute().parent.parent) or {}
        stamps[python] = (stamp.get("commit"), stamp.get("dirty"))

    if len(set(stamps.values())) < len(stamps):
        print(
            "error: two of the --python interpreters hold the same rcspp commit: their runs would share folders",
            file=sys.stderr,
        )
        return EXIT_CODES["refused"]

    # The plan: what is done is skipped, what was left half-way is run again, and the rest is run.
    todo = []
    done = 0
    skipped: list[str] = []
    changed: list[str] = []

    for repeat in range(1, args.repeats + 1):
        for file in files:
            for python in pythons:
                config = configs[file]
                folder = output / f"{run_label(config.name, *stamps[python])}-r{repeat}"
                state = read_state(folder)
                what = f"{file.name} with {python}, repeat {repeat}"

                if state is None:
                    todo.append((what, file, python, repeat, folder, False))
                    continue

                outcome, digest = state

                if digest is not None and digest != config_digest(config):
                    changed.append(f"{folder}: its config is not {file.name}'s")
                elif outcome == "finished":
                    done += 1
                elif (
                    outcome == "refused"
                    or (outcome == "killed" and not args.retry_timeouts)
                    or (outcome == "crashed" and not args.retry_crashes)
                ):
                    skipped.append(f"{outcome}: {what}")
                else:
                    todo.append((what, file, python, repeat, folder, True))

    if changed:
        print("error: a run folder holds another config than its file's (two files with one name?):", file=sys.stderr)

        for line in changed:
            print(f"  {line}", file=sys.stderr)

        return EXIT_CODES["refused"]

    print(f"{len(todo)} to run, {done} already done, {len(skipped)} skipped", flush=True)

    for line in skipped:
        print(f"  skipped, {line}")

    if args.dry_run:
        for number, (what, *_) in enumerate(todo, 1):
            print(f"  would run [{number}/{len(todo)}] {what}")

        return 0

    if not todo:
        return 0

    # The batch: a run that does not finish is kept for the summary, and the next one starts.
    total = len(todo)
    started = 0
    failed: list[str] = []

    stop = output / STOP_FILE

    try:
        for what, file, python, repeat, folder, left in todo:
            if stop.exists():
                stop.unlink()
                print(f"stopped: {stop} found, {total - started} runs not started", file=sys.stderr)
                break

            started += 1
            print(f"[{started}/{total}] {what}", flush=True)

            if left:
                set_aside(folder, output)

            command = [python, str(RUN_FILE), str(file.resolve()), "--round", str(repeat), *option]

            try:
                code = run_command(command, args.timeout)
            except KeyboardInterrupt:
                failed.append(f"interrupted: {what}")
                raise
            except subprocess.TimeoutExpired:
                mark_killed(folder, args.timeout)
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
