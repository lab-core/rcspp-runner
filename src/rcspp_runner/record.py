#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""What a run records besides its result: the machine, the versions of what it imported, this repository's own commit,
the process's peak memory and processor time, and the machine's load while it went.

The machine is known by its hostname (the repository is public, and the runs are not committed: ``/runs/`` is
ignored).
"""

import importlib.metadata
import os
import platform
import subprocess  # nosec B404: git only, with fixed arguments
import sys
import threading
from dataclasses import dataclass
from typing import Any

import psutil

from rcspp_runner.instance import ROOT
from rcspp_runner.stamp import changes_digest, git

#: The seconds between two load samples while a run goes.
INTERVAL_SECONDS = 1.0


# MARK: The machine


def processor_name() -> str:
    """The processor's model name, as the system gives it."""
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as handle:
                return str(winreg.QueryValueEx(handle, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    elif sys.platform == "darwin":
        name = subprocess.run(  # nosec B603 B607: sysctl, fixed arguments
            ["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True, check=False
        ).stdout.strip()

        if name:
            return name
    elif os.path.isfile("/proc/cpuinfo"):
        with open("/proc/cpuinfo", encoding="utf-8") as file:
            for line in file:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()

    return platform.processor()


def machine_record() -> dict[str, Any]:
    """The machine: its hostname, system, processor, cores and memory."""
    return {
        "hostname": platform.node(),
        "system": platform.platform(),
        "processor": processor_name(),
        "physical_cores": psutil.cpu_count(logical=False),
        "logical_cores": psutil.cpu_count(logical=True),
        "memory_bytes": psutil.virtual_memory().total,
    }


# MARK: The versions


def package_version(name: str) -> str | None:
    """The version of an installed package, or None."""
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def version_record() -> dict[str, Any]:
    """Python's, rcspp's and numpy's versions, and the solvers' of the packages the run imported: call it once the run
    is over. ``highs`` is the HiGHS that solves, ``highspy`` the package's version."""
    versions: dict[str, Any] = {
        "python": platform.python_version(),
        "rcspp": package_version("rcspp"),
        "numpy": package_version("numpy"),
    }

    if "highspy" in sys.modules:
        versions["highspy"] = package_version("highspy")
        versions["highspy_highs"] = sys.modules["highspy"].Highs().version()
        versions["highs"] = versions["highspy_highs"]

    if "gurobipy" in sys.modules:
        versions["gurobipy"] = package_version("gurobipy")
        versions["gurobi"] = ".".join(str(part) for part in sys.modules["gurobipy"].gurobi.version())

    return versions


def runner_record() -> dict[str, Any]:
    """This repository's commit, whether it has changes and a digest of them; None for each outside a git tree."""
    try:
        commit = git(["rev-parse", "HEAD"], ROOT).decode().strip()
        digest = changes_digest(ROOT)
    except OSError, subprocess.CalledProcessError:
        return {"commit": None, "uncommitted_changes": None, "changes_digest": None}

    return {"commit": commit, "uncommitted_changes": digest is not None, "changes_digest": digest}


# MARK: The process


def measure_process() -> dict[str, Any]:
    """This process's peak memory and the processor time it used."""
    process = psutil.Process()
    memory = process.memory_info()
    peak = getattr(memory, "peak_wset", None)

    if peak is None:
        if sys.platform == "win32":
            raise RuntimeError("psutil gave no peak memory on Windows")

        import resource

        # Kibibytes on Linux, bytes on macOS.
        maximum = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        peak = maximum if sys.platform == "darwin" else maximum * 1024

    times = process.cpu_times()
    return {"process_peak_memory_bytes": int(peak), "process_processor_seconds": times.user + times.system}


# MARK: The load


@dataclass(frozen=True)
class Sample:
    """The machine at one time, and the run's own processor time then: processor times are summed over every logical
    processor."""

    busy_seconds: float
    total_seconds: float
    own_seconds: float
    memory_used_bytes: int
    frequency_mhz: float | None
    on_battery: bool | None


def take_sample(process: psutil.Process) -> Sample:
    """The machine now, and the processor time of `process`."""
    times = psutil.cpu_times()
    total = sum(times)
    # As psutil counts it: what is not idle, nor waiting for a disk.
    busy = total - times.idle - getattr(times, "iowait", 0.0)
    memory = psutil.virtual_memory()
    own = process.cpu_times()

    # Some systems give no frequency, or none of a battery.
    try:
        frequency = getattr(psutil.cpu_freq(), "current", None)
    except AttributeError, NotImplementedError, OSError:
        frequency = None

    try:
        battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    except NotImplementedError, OSError:
        battery = None

    return Sample(
        busy_seconds=busy,
        total_seconds=total,
        own_seconds=own.user + own.system,
        memory_used_bytes=memory.total - memory.available,
        frequency_mhz=None if frequency is None else float(frequency),
        on_battery=None if battery is None or battery.power_plugged is None else not battery.power_plugged,
    )


def other_percent(earlier: Sample, later: Sample) -> float:
    """What the other processes used of every processor between two samples, in percent."""
    total = later.total_seconds - earlier.total_seconds

    if total <= 0.0:
        return 0.0

    busy = later.busy_seconds - earlier.busy_seconds - (later.own_seconds - earlier.own_seconds)
    return 100.0 * min(max(busy, 0.0), total) / total


def load_summary(samples: list[Sample]) -> dict[str, Any]:
    """The run's ``load``: means over the whole run, maxima and minima over its intervals or samples; None for what the
    system did not give. The processor's figures need two samples."""
    others = [other_percent(earlier, later) for earlier, later in zip(samples, samples[1:], strict=False)]
    memory = [sample.memory_used_bytes for sample in samples]
    frequencies = [sample.frequency_mhz for sample in samples if sample.frequency_mhz is not None]
    batteries = [sample.on_battery for sample in samples if sample.on_battery is not None]
    return {
        "interval_seconds": INTERVAL_SECONDS,
        "samples": len(samples),
        "other_processor_percent_mean": other_percent(samples[0], samples[-1]) if others else None,
        "other_processor_percent_max": max(others, default=None),
        "memory_used_bytes_mean": round(sum(memory) / len(memory)) if memory else None,
        "memory_used_bytes_max": max(memory, default=None),
        "frequency_mhz_mean": sum(frequencies) / len(frequencies) if frequencies else None,
        "frequency_mhz_min": min(frequencies, default=None),
        "on_battery": any(batteries) if batteries else None,
    }


class LoadSampler:
    """Samples the machine's load in a thread while a run goes: once when it starts, every `interval` seconds, and once
    when it ends, so that a run shorter than the interval still has a start and an end."""

    def __init__(self, interval: float = INTERVAL_SECONDS) -> None:
        self.interval = interval
        self.samples: list[Sample] = []
        self.process = psutil.Process()
        self.stopped = threading.Event()
        self.thread = threading.Thread(target=self.sample_until_stopped, name="load", daemon=True)

    def start(self) -> None:
        self.samples.append(take_sample(self.process))
        self.thread.start()

    def sample_until_stopped(self) -> None:
        while not self.stopped.wait(self.interval):
            self.samples.append(take_sample(self.process))

    def stop(self) -> dict[str, Any]:
        """Stops the thread, takes the last sample and returns the summary."""
        self.stopped.set()
        self.thread.join()
        self.samples.append(take_sample(self.process))
        return load_summary(self.samples)
