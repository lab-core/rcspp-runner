# The output of a run

A run writes one folder, `runs/<name>-<commit>-r<k>/` (see [usage.md](usage.md) for where and how it is named). This
document says what is in it and what every field means. The numbers are the same kind of quantity whichever version of
rcspp ran, and where a version cannot give one the field is `null`, never absent: a reader of two versions' folders
meets the same keys. Times are in seconds, memory in bytes, and every file is JSON (one object per line for the
iterations), written in UTF-8.

**The repository is public and the runs are not committed.** `metadata.json` records the machine's hostname and the
load it had, and `argv` records the command line; share a run folder knowingly.

- [The folder](#the-folder)
- [How a run ends](#how-a-run-ends)
- [result.json](#resultjson)
- [Three clocks](#three-clocks)
- [iterations.jsonl](#iterationsjsonl)
- [solution.json](#solutionjson)
- [log.txt](#logtxt)
- [metadata.json](#metadatajson)
- [What differs between the versions](#what-differs-between-the-versions)
- [Reading the runs](#reading-the-runs)

## The folder

| File               | Holds                                                                                          | When it is there                         |
| ------------------ | ---------------------------------------------------------------------------------------------- | ---------------------------------------- |
| `run.yaml`         | the run file, byte for byte                                                                    | always                                   |
| `metadata.json`    | what ran, where, when, and how it ended                                                        | always                                   |
| `log.txt`          | the log of the column generation and of the runner                                             | always                                   |
| `iterations.jsonl` | one line for each iteration of the loop                                                        | unless `record.iterations` is `false`    |
| `solution.json`    | the last LP's solution, and the integer one when it was solved                                 | when `record.solution` is true           |
| `result.json`      | the totals of the run                                                                          | only for a run that finished             |

`result.json` is written last and whole, so **a folder that has one holds a run that finished.** Every other file is
written as the run goes (`iterations.jsonl` line by line, flushed), so a run that was killed half-way keeps the
iterations it did. A batch may also leave a `retried/` folder beside the run folders: the attempts it ran again.

## How a run ends

`metadata.json` says how in `outcome`, and the command's exit code is `exit_code`.

| `outcome`     | Exit code | Meaning                                                                                       | `result.json` |
| ------------- | --------- | --------------------------------------------------------------------------------------------- | ------------- |
| `finished`    | 0         | the loop ended, for any reason: its `status` says which (`Optimal`, `TimeLimit`, ...)         | yes           |
| `crashed`     | 1         | an error in the driver or in rcspp; `error` and the traceback in `log.txt` say what           | no            |
| `interrupted` | 1         | Ctrl-C; what the run had written stays                                                        | no            |
| `refused`     | 2         | this version of rcspp cannot honour the run (a key, a solver it lacks); `error` says what     | no            |
| `killed`      | -         | the batch killed it after `--timeout`; `killed_after_seconds` says when. No exit code is kept | no            |
| `running`     | -         | the run never wrote its end: the machine stopped, or the process was killed from outside      | no            |

**A run that stops at a limit has finished.** The library stops at `limits.timeout_s` or `limits.max_iterations` and
reports it in `status` (`TimeLimit`, `IterationLimit`); the totals are those of what it did, and the LP value is not the
optimum then.

## result.json

The totals of the run. Every field down to `gap` is always there, and `null` marks what a version cannot give or what
was not asked; the last three are written when their `record` option is on.

| Field                       | Meaning                                                                                       |
| --------------------------- | --------------------------------------------------------------------------------------------- |
| `status`                    | how the loop ended, by the library's name: `Optimal`, `NotProven`, `TimeLimit`, `IterationLimit`, `Stopped`, `Unbounded`, `RestrictedMasterInfeasible`, `SolverError` (and, in rcspp-1, a few more) |
| `objective`                 | the LP value of the last iteration; the optimum of the LP when `status` is `Optimal`          |
| `lower_bound`               | a lower bound the loop proved, when the version reports one (rcspp-1; `null` in rcspp-2)      |
| `iterations`                | the number of iterations                                                                      |
| `columns`                   | the columns generated by pricing (the starting routes are not counted)                        |
| `artificial_columns`        | the artificial columns the master needed (rcspp-1; 0 in rcspp-2, which has none)              |
| `master_seconds`            | the LP solves alone                                                                           |
| `column_add_seconds`        | adding the new columns to the master alone                                                    |
| `master_and_add_seconds`    | the two above together                                                                        |
| `pricer_call_seconds`       | the pricers' calls alone, the search and what the pricer does around it                       |
| `pricing_seconds`           | the pricers' calls and the columns added: `pricer_call_seconds + column_add_seconds`          |
| `search_seconds`            | the engine's searches (the shortest path algorithms) alone, inside the pricers' calls         |
| `overhead_seconds`          | the loop's time outside the LP solves and the searches: `solve_seconds - master_seconds - search_seconds` |
| `other_seconds`             | `solve_seconds - master_seconds - pricing_seconds`: what is left of the loop's own seconds    |
| `solve_seconds`             | the loop's own seconds (see [three clocks](#three-clocks)); the integer solve is not in it    |
| `integer_status`            | the integer solve's status, when `solve_integer` was true                                     |
| `integer_objective`         | its objective; `null` when it found no solution                                               |
| `integer_seconds`           | its seconds                                                                                   |
| `gap`                       | `(integer_objective - objective) / abs(integer_objective)`; `null` unless `status` is `Optimal`, as only then the LP is a lower bound |
| `process_peak_memory_bytes` | the process's peak memory, the runner's and the library's together; when `record.process` is true |
| `process_processor_seconds` | the processor time the process used (user and system, summed over its threads); same condition |
| `solution_columns`          | the columns with a value in the last LP's solution; `null` when there is no LP solution to count; when `record.solution` is true |

Two identities hold to the last digit, and each version fills the fields so that they do:

```text
solve_seconds = master_seconds + search_seconds + overhead_seconds
solve_seconds = master_seconds + pricing_seconds + other_seconds
```

and `pricing_seconds` counts the column adds because the older library's field did. To compare the parts of the time
across runs, `master_seconds`, `search_seconds` and `overhead_seconds` are the three that add up to the loop.

## Three clocks

A run has three measures of how long it took, and they are not the same.

| Clock                                   | Where        | Starts and stops                                                                          |
| --------------------------------------- | ------------ | ----------------------------------------------------------------------------------------- |
| `solve_seconds`                         | `result`     | the library's own total of the loop: from the first iteration to the end of the last. It is the library's clock, so it is the same quantity in both versions. The integer solve is not in it |
| `call_seconds`                          | `metadata`   | the runner's wall clock around the library call: the loop and, when asked, the integer solve. A little above `solve_seconds` |
| `wall_seconds`                          | `metadata`   | the whole run from the runner's start: the call, and the runner's building of the master and the graph, and writing the files |

So `solve_seconds <= call_seconds <= wall_seconds`. Use `solve_seconds` to compare the loop, `call_seconds` for the
library's whole work. What `wall_seconds` adds on top of the call depends on the driver and on the size of the solution
(reading the columns out of the master, writing the files) and grows with the columns: on one machine, 0.6 s at 14,000
columns and 3.4 s at 60,000 with rcspp-1, against 0.14 s and 0.65 s with rcspp-2. `metadata.processor_seconds` is the
processor time of the whole run, the load sampler's thread included.

## iterations.jsonl

One JSON object per line, one line per iteration, written as the loop goes. `record.iterations` chooses what each line
holds beyond the core fields: a list of groups among `times`, `pricers` and `duals`, `[]` for the core fields only, or
`false` for no file.

**Core fields**, always:

| Field           | Meaning                                                                                      |
| --------------- | -------------------------------------------------------------------------------------------- |
| `iteration`     | 1, 2, 3, ...                                                                                 |
| `objective`     | the LP value after this iteration's solve                                                    |
| `lower_bound`   | the bound the loop knew then, or `null` (as in `result`)                                     |
| `new_columns`   | the columns this iteration's pricing added to the master                                     |
| `total_columns` | the master's columns after it, the starting routes (one for each customer) included          |
| `elapsed_seconds` | the seconds since the loop started, up to the end of this iteration (cumulative)           |

**`times`** adds the seconds this iteration alone took (not cumulative); the sum over the lines is the matching field of
`result.json`:

| Field                    | Meaning, and the `result` field it sums to                                              |
| ------------------------ | --------------------------------------------------------------------------------------- |
| `relaxation_seconds`     | the LP solve: `master_seconds` (this is the older name of the master's time)             |
| `column_add_seconds`     | adding the columns: `column_add_seconds`                                                |
| `master_and_add_seconds` | the two above together: `master_and_add_seconds`                                        |
| `pricer_call_seconds`    | the pricers' calls alone: `pricer_call_seconds`                                         |
| `pricing_seconds`        | the pricers' calls and the adds: `pricing_seconds`                                      |
| `search_seconds`         | the searches: `search_seconds`                                                          |

**`pricers`** adds `pricers`, a list with one entry for each pricer (one, here): its `status`
(`Optimal`, `SolverLimit`, `Infeasible`, `NotApplicable`, `Unknown`), `new_columns`, `min_reduced_cost` (the most
negative reduced cost it found), `seconds`, and `stages`, a list with one entry for each stage it tried, in order, each
with the `stage` number (the position in `pricing.stages`, from 0), its `status` (the library's: `Optimal`,
`MaxSolutions`, `TimeLimit`, ...), `new_columns`, `seconds` and `extended_labels` (the labels the search extended).
A pricer stops at the first stage that finds columns, so a later stage appears only when the earlier ones found nothing.

**`duals`** adds `duals`, the master's dual values for this iteration's solve: a list, the value for customer `i` at
position `i - 1` (the same rows as `rows` in the solution).

## solution.json

The last LP's solution and, when the integer solve ran, the integer one.

```json
{
  "lp": {"objective": 191.81, "columns": [{"id": 123, "value": 1.0, "cost": 36.44, "path": [0, 20, 24, 26], "rows": [[19, 1.0]]}], "duals": [37.36, 41.23]},
  "integer": {"objective": 191.81, "columns": ["..."]}
}
```

- **`lp`** has the `objective` of the last LP, `columns` and `duals` (as in the iterations). It is `null`, with
  `lp_missing` saying why, when the run ended in a status after which there is no LP solution to read.
- **A column** is a route with a value in the solution: `id` (its number in the master; the starting routes first, then
  the generated ones), `value`, `cost`, `path` (the nodes of the route, the depot 0 first, the sink last: the sink is
  numbered after the last customer), and `rows`: the master's rows it covers, as `[row, coefficient]`, row `i - 1`
  for customer `i`, the coefficient counting the visits.
- **`integer`** is there when `solve_integer` was true and the solve found a solution.
- **After an integer solve, rcspp-2's `lp` has `columns: null`** and `lp_missing` says the integer solve replaced the
  LP's values in the model; its objective and duals are those of the last iteration. rcspp-1 keeps the LP's columns.

## log.txt

The lines of the column generation's logger and of the runner's, with the time: one line when the loop starts, one every
`record.log_frequency` iterations, and one at the end with the totals; a crash adds its traceback. **The format is the
library's, and it differs between versions** (rcspp-1 prints `LP`, `bound` and `gap`, rcspp-2 `master`, `adds` and the
columns counted without the starting routes): read it, do not parse it. Everything a program needs is in the other
files.

## metadata.json

Written when the run starts (with `outcome: running`), and again when it ends.

| Key                   | Meaning                                                                                          |
| --------------------- | ------------------------------------------------------------------------------------------------ |
| `outcome`             | how the run ended (see above)                                                                    |
| `exit_code`           | the command's exit code                                                                          |
| `error`               | for a `crashed` or `refused` run: what went wrong                                                |
| `killed_after_seconds` | for a `killed` run: the `--timeout`                                                             |
| `start`, `end`        | the times of the start and the end, ISO 8601 in UTC, to the millisecond                          |
| `wall_seconds`        | the whole run's seconds ([three clocks](#three-clocks))                                          |
| `call_seconds`        | the library call's seconds (absent for a run that crashed before it ended)                       |
| `processor_seconds`   | the processor time of the whole run                                                              |
| `config`              | the run file as the runner read it: every key, with the defaults filled in                       |
| `config_digest`       | the sha256 of the config without its `name`: two runs with the same digest asked the same question |
| `instance`            | `path` of the file read and its `sha256`: two runs with the same digest read the same instance   |
| `source`              | which rcspp ran, below                                                                           |
| `runner`              | the runner's own `commit`, `uncommitted_changes` and `changes_digest` (`null` outside a git tree) |
| `versions`            | `python`, `rcspp`, `numpy`, and `highspy`, `highspy_highs` and `highs` (the solver's own version) or `gurobipy` and `gurobi`, for what the run imported |
| `machine`             | `hostname`, `system`, `processor`, `physical_cores`, `logical_cores`, `memory_bytes`             |
| `load`                | the machine's load during the run, below                                                         |
| `argv`                | the command line of the run                                                                      |

**`source`** is what the environment's stamp says of its rcspp, checked against the files installed:

| Key                      | Meaning                                                                                       |
| ------------------------ | --------------------------------------------------------------------------------------------- |
| `commit`, `describe`     | the git commit rcspp was built from, and its `git describe`; `null` for an environment without a stamp |
| `uncommitted_changes`    | whether the tree had changes then (the folder's name then ends in `-dirty` before the round)   |
| `changes_digest`         | a digest of those changes, `null` when there were none                                         |
| `install_digest`         | the digest of the files installed now                                                          |
| `stamp_matches_install`  | whether it is the stamp's digest: `false` means the environment was changed after the stamp was written, and the commit may not be what runs; `null` without a digest |

**`load`** is sampled once a second while the run goes (and at its start and end, so a short run has two samples).
"Other processes" is what the machine's processors did that the run's own process did not, so a quiet machine reads
near 0:

| Key                                                  | Meaning                                                        |
| ---------------------------------------------------- | -------------------------------------------------------------- |
| `interval_seconds`, `samples`                        | the sampling interval and how many samples                     |
| `other_processor_percent_mean`, `other_processor_percent_max` | other processes' use of all the processors, in percent: over the whole run, and the largest of the intervals |
| `memory_used_bytes_mean`, `memory_used_bytes_max`    | the memory in use on the machine                               |
| `frequency_mhz_mean`, `frequency_mhz_min`            | the processor's frequency, when the system gives it            |
| `on_battery`                                         | whether the machine ran on its battery, when it has one        |

## What differs between the versions

The fields are the same; their content is not always.

| Where                              | rcspp-1 (`MasterProblem` API)                          | rcspp-2 (`ColumnGeneration(model, params)`)                    |
| ---------------------------------- | ------------------------------------------------------ | -------------------------------------------------------------- |
| `result.lower_bound`               | the bound the loop proved, when it has one             | `null`                                                         |
| `result.artificial_columns`        | the artificial columns used                            | 0                                                              |
| `result.status`                    | more names (`Cutoff`, `Infeasible`, gap limits)        | the eight of the library's status                              |
| `solution.json` after an integer solve | the LP's columns are kept                          | `lp.columns` is `null`, `lp_missing` says why                  |
| `result.solution_columns`          | counts the LP's columns                                | `null` when the LP's columns are gone                          |
| `log.txt`                          | `LP`, `bound`, `gap`; the total counts the starting routes | `master`, `adds`; the total counts the generated columns      |
| `wall_seconds - call_seconds`      | longer on runs with many columns                       | shorter                                                        |

The totals of the loop (`status`, `objective`, `iterations`, `columns`, and the iteration lines' `objective`,
`new_columns` and `total_columns`) are what a comparison reads: for the same run file the two versions give the same
values.

## Reading the runs

A small reader of a folder of run folders: it keeps the runs that finished, with their commit and round. A run
folder's name is `<name>-<commit>-r<k>`, with `-dirty` after the commit when rcspp had changes.

```python
import json
import re
from pathlib import Path

NAME = re.compile(r"(.*)-([0-9a-f]{9}|nocommit)(?:-dirty)?-r(\d+)")


def read_runs(folder):
    """The runs of a folder that finished: name, commit, round, result and metadata."""
    runs = []

    for path in sorted(Path(folder).iterdir()):
        match = NAME.fullmatch(path.name)

        if match is None or not (path / "result.json").is_file():
            continue

        name, commit, round_number = match.groups()
        runs.append(
            {
                "name": name,
                "commit": commit,
                "round": int(round_number),
                "result": json.loads((path / "result.json").read_text(encoding="utf-8")),
                "metadata": json.loads((path / "metadata.json").read_text(encoding="utf-8")),
            }
        )

    return runs
```

The median seconds of each run file for each version, over its rounds:

```python
from statistics import median

seconds = {}

for run in read_runs("runs"):
    seconds.setdefault((run["name"], run["commit"]), []).append(run["result"]["solve_seconds"])

for (name, commit), values in sorted(seconds.items()):
    print(f"{name} {commit} {len(values)} rounds, median {median(values):.3f} s")
```

To know whether two versions took the same path, compare `iterations`, `columns` and `objective` of the runs of one
file; to see where the time went, `master_seconds`, `search_seconds` and `overhead_seconds`. A run of a few seconds is
within a few percent of its own repeats, so compare medians over rounds, not single runs.
