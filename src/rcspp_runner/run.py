#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""From a run file to a run folder.

The folder ``runs/<name>-<commit>-r<k>/`` holds ``run.yaml`` (the file, as it was), ``metadata.json``,
``iterations.jsonl`` and ``solution.json`` when the config asks for them, ``log.txt``, and ``result.json``, written
last and whole: a folder that has one holds a run that finished.
"""

import dataclasses
import json
import logging
import os
import sys
import time
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO

import psutil

from rcspp_runner.config import config_digest, read_config
from rcspp_runner.drivers import load_driver
from rcspp_runner.graph import pricing_graph
from rcspp_runner.instance import ROOT, file_digest, find_instance, read_solomon
from rcspp_runner.record import (
    LoadSampler,
    machine_record,
    measure_process,
    runner_record,
    version_record,
)
from rcspp_runner.result import RunError
from rcspp_runner.stamp import source_record

#: The files of a run folder.
RUN_FILE = "run.yaml"
METADATA_FILE = "metadata.json"
ITERATIONS_FILE = "iterations.jsonl"
SOLUTION_FILE = "solution.json"
LOG_FILE = "log.txt"
RESULT_FILE = "result.json"

#: Where the run folders go unless told otherwise.
RUNS = ROOT / "runs"

#: How a run ends, and the exit code of the command that ran it.
EXIT_CODES = {"finished": 0, "crashed": 1, "interrupted": 1, "refused": 2}

#: How often, and how far apart, a file is put in place before giving up: a virus scanner or an indexer can hold it.
REPLACE_ATTEMPTS = 5
REPLACE_PAUSE_SECONDS = 0.1

#: The loggers whose lines go to the log: the column generation's, and the runner's own.
LOGGERS = ("rcspp.column_generation", "rcspp_runner")


# MARK: The files


def write_json(path: Path, data: Any) -> None:
    """Writes `data` as JSON, whole or not at all: a file that exists is a complete one. Infinite numbers are written
    as JSON's ``Infinity``, which Python reads back."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    for attempt in range(REPLACE_ATTEMPTS):
        try:
            os.replace(temporary, path)
            return
        except PermissionError:
            if attempt == REPLACE_ATTEMPTS - 1:
                raise

            time.sleep(REPLACE_PAUSE_SECONDS)


def run_label(name: str, commit: str | None, dirty: bool | None) -> str:
    """What a run folder is named before its round: ``<name>-<commit>`` (the first 9 characters, or ``nocommit``), and
    ``-dirty`` after it when rcspp had uncommitted changes."""
    return f"{name}-{commit[:9] if commit else 'nocommit'}{'-dirty' if dirty else ''}"


def new_folder(runs: Path, name: str, commit: str | None, dirty: bool | None, round_number: int | None = None) -> Path:
    """A new folder ``<name>-<commit>-r<k>`` in `runs`: ``k`` is `round_number` when it is given, and a folder that
    exists is an error; otherwise it is the first free ``k``. A run never overwrites another.
    """
    runs.mkdir(parents=True, exist_ok=True)
    label = run_label(name, commit, dirty)

    if round_number is not None:
        folder = runs / f"{label}-r{round_number}"

        try:
            folder.mkdir()
        except FileExistsError:
            raise FileExistsError(f"{folder} already exists") from None

        return folder

    number = 1

    while True:
        folder = runs / f"{label}-r{number}"

        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            number += 1


# MARK: Running


def run_file(path: Path, runs: Path = RUNS, round_number: int | None = None) -> tuple[Path, str]:
    """Runs the file `path` with the rcspp of this environment, in a new folder of `runs`: the round `round_number`
    when it is given (see :func:`new_folder`), otherwise the first free one.

    Returns the folder and how the run ended (a key of :data:`EXIT_CODES`). A file that is not a run, an instance that
    is not found, an rcspp that cannot be identified or a round that exists raise before the run starts.
    """
    # Everything that can refuse the run comes first: no folder is made for it.
    config = read_config(path)
    source = source_record()
    instance_path = find_instance(config.instance)
    instance = read_solomon(instance_path)
    driver = load_driver()

    folder = new_folder(runs, config.name, source["commit"], source["uncommitted_changes"], round_number)
    (folder / RUN_FILE).write_bytes(path.read_bytes())
    metadata: dict[str, Any] = {
        "outcome": "running",
        "start": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "config_digest": config_digest(config),
        "config": dataclasses.asdict(config),
        "instance": {"path": str(instance_path), "sha256": file_digest(instance_path)},
        "runner": runner_record(),
        "source": source,
        "machine": machine_record(),
        "argv": sys.argv,
    }
    write_json(folder / METADATA_FILE, metadata)

    # The log: the column generation's lines and the runner's own, from the first one.
    handler = logging.FileHandler(folder / LOG_FILE, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(name)s %(levelname)s %(message)s"))
    previous = {}

    for name in LOGGERS:
        logger = logging.getLogger(name)
        previous[name] = logger.level
        logger.setLevel(logging.INFO)
        logger.addHandler(handler)

    iterations: TextIO | None = None

    if config.record.iterations is not None:
        iterations = (folder / ITERATIONS_FILE).open("w", encoding="utf-8", newline="\n")

    def emit(line: dict[str, Any]) -> None:
        """One iteration, written and flushed as the run goes: a run killed half-way keeps the ones it did."""
        assert iterations is not None
        iterations.write(json.dumps(line) + "\n")
        iterations.flush()

    sampler = LoadSampler()
    started = time.perf_counter()
    outcome = "finished"
    result: dict[str, Any] = {}
    sampler.start()

    try:
        graph = pricing_graph(instance, config.graph.ng_size)
        given = driver.run(config, instance, graph, emit)
        result = given["result"]
        solution = given["solution"]
        metadata["call_seconds"] = given["call_seconds"]

        if config.record.process:
            result.update(measure_process())

        if config.record.solution:
            columns = (solution.get("lp") or {}).get("columns")
            result["solution_columns"] = None if columns is None else len(columns)
            write_json(folder / SOLUTION_FILE, solution)
    except KeyboardInterrupt:
        outcome = "interrupted"
        logging.getLogger("rcspp_runner").error("interrupted")
    except RunError as error:
        outcome = "refused"
        metadata["error"] = str(error)
        logging.getLogger("rcspp_runner").error("refused: %s", error)
    except Exception as error:  # a crash in a driver or in rcspp is the run's outcome, with its traceback in the log
        outcome = "crashed"
        metadata["error"] = f"{type(error).__name__}: {error}"
        logging.getLogger("rcspp_runner").error("crashed:\n%s", traceback.format_exc())
    finally:
        # The versions of what the run imported, the load, and the end; result.json last.
        metadata["load"] = sampler.stop()
        metadata["end"] = datetime.now(UTC).isoformat(timespec="milliseconds")
        metadata["wall_seconds"] = time.perf_counter() - started
        metadata["processor_seconds"] = sum(psutil.Process().cpu_times()[:2])
        metadata["versions"] = version_record()
        metadata["outcome"] = outcome
        metadata["exit_code"] = EXIT_CODES[outcome]

        if iterations is not None:
            iterations.close()

        for name in LOGGERS:
            logger = logging.getLogger(name)
            logger.removeHandler(handler)
            logger.setLevel(previous[name])

        handler.close()
        write_json(folder / METADATA_FILE, metadata)

        if outcome == "finished":
            write_json(folder / RESULT_FILE, result)

    return folder, outcome
