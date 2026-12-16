#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""What a run records besides its result."""

import time

import pytest

from rcspp_runner.record import (
    LoadSampler,
    Sample,
    load_summary,
    machine_record,
    measure_process,
    other_percent,
    runner_record,
    version_record,
)


def sample(busy: float, total: float, own: float, memory: int = 100, frequency=None, battery=None) -> Sample:
    return Sample(busy, total, own, memory, frequency, battery)


def test_machine_record():
    machine = machine_record()

    assert machine["hostname"]
    assert machine["logical_cores"] >= 1
    assert machine["memory_bytes"] > 0
    assert machine["processor"]


def test_version_record_names_what_was_imported():
    import highspy  # noqa: F401

    versions = version_record()

    assert versions["python"].startswith("3.")
    assert versions["numpy"]
    assert versions["highspy"]
    assert versions["highs"] == versions["highspy_highs"]


def test_runner_record_has_this_repositorys_commit():
    record = runner_record()

    assert len(record["commit"]) == 40
    assert isinstance(record["uncommitted_changes"], bool)


def test_measure_process():
    measured = measure_process()

    assert measured["process_peak_memory_bytes"] > 0
    assert measured["process_processor_seconds"] > 0


def test_the_others_are_what_the_run_did_not_use():
    # Over 10 s on 8 processors (80 s in all), 40 s busy, of which the run used 8: the others 32 s, 40 %.
    assert other_percent(sample(0, 0, 0), sample(40, 80, 8)) == pytest.approx(40.0)
    # A run that used more than the machine's busy time (clock noise) leaves no negative share.
    assert other_percent(sample(0, 0, 0), sample(5, 80, 9)) == 0.0
    assert other_percent(sample(0, 0, 0), sample(0, 0, 0)) == 0.0


def test_load_summary():
    samples = [
        sample(0, 0, 0, memory=100, frequency=2000.0, battery=False),
        sample(10, 80, 2, memory=300, frequency=3000.0, battery=False),
        sample(30, 160, 4, memory=200, frequency=None, battery=True),
    ]
    summary = load_summary(samples)

    assert summary["samples"] == 3
    assert summary["memory_used_bytes_max"] == 300
    assert summary["memory_used_bytes_mean"] == 200
    assert summary["frequency_mhz_min"] == 2000.0
    assert summary["frequency_mhz_mean"] == 2500.0
    assert summary["on_battery"] is True
    assert summary["other_processor_percent_max"] == pytest.approx(100.0 * 18 / 80)


def test_load_summary_of_one_sample_has_no_processor_figures():
    summary = load_summary([sample(0, 0, 0)])

    assert summary["other_processor_percent_mean"] is None
    assert summary["other_processor_percent_max"] is None
    assert summary["on_battery"] is None


def test_the_sampler_has_a_start_a_sample_every_interval_and_an_end():
    sampler = LoadSampler(interval=0.05)
    sampler.start()
    time.sleep(0.3)
    summary = sampler.stop()

    assert summary["samples"] >= 4
    assert not sampler.thread.is_alive()
