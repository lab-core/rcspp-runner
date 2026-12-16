# Using the runner

The runner has one job: run a YAML file with the rcspp of the environment it is started in, and write down what
happened. Three commands cover the work, and two more set the environments up. They are scripts in `scripts/`, run with
the interpreter of an environment: **the interpreter you start decides which version of rcspp runs.** What a run writes
is described in [output.md](output.md), and what a run file says in [run-file.md](run-file.md).

| Command                  | What it does                                                                         |
| ------------------------ | ------------------------------------------------------------------------------------ |
| `scripts/run_file.py`    | runs one run file, into one new run folder                                           |
| `scripts/make_runs.py`   | writes the run files of a matrix: every combination of a few values                  |
| `scripts/run_folder.py`  | runs every run file of a folder, with repeats, on one or several environments        |
| `scripts/setup_venvs.py` | builds the two environments from a fresh clone                                       |
| `scripts/write_stamp.py` | writes the stamp that says which rcspp commit an environment holds                   |

The examples use the interpreter of Linux and macOS, `.venv-2/bin/python`; on Windows it is
`.venv-2/Scripts/python.exe`. `.venv-1` and `.venv-2` hold the two versions of rcspp (see the README for the setup).

## One run: `run_file.py`

```sh
.venv-2/bin/python scripts/run_file.py examples/run.yaml
```

The run is written in a new folder of `runs/` (ignored by git), named `<name>-<commit>-r<k>`: the run's name, the first
nine characters of the rcspp commit the environment holds (`nocommit` without a stamp, and `-dirty` after the commit
when that rcspp had uncommitted changes), and the round `k`.

| Option          | What it does                                                                                     |
| --------------- | ------------------------------------------------------------------------------------------------ |
| `--output FOLDER` | the folder that holds the run folders instead of `runs/`; it may already hold other runs         |
| `--round K`     | names the round `-r<K>` instead of taking the first free number, and refuses a round that exists |

The instance is a name (`C101_25`) or a path. A name is looked up as `instances/<name>.txt` in the submodules under
`external/`, and the first file that is not an unpulled git LFS pointer is the one, so that both environments read the
same file.

**Exit code.** 0 for a run that finished; 1 for a run that crashed or was interrupted (Ctrl-C ends the run, which
writes what it has and is recorded as `interrupted`); 2 for a run that cannot start: a file that is not a run (an
unknown key, a wrong type), an instance that is not found, an rcspp that cannot be identified, a round that exists, or
a run that this version of rcspp cannot honour (recorded as `refused`). A run that stops at its time limit has
finished: its `status` says `TimeLimit`.

## Many runs from a few values: `make_runs.py`

A matrix file is a base run and a few axes; its runs are the combinations of the values of the axes. The example
`examples/matrix.yaml` makes eleven runs (twelve combinations, one left out):

```yaml
base:
  master: {solver: highspy, threads: 1}
  solve_integer: true
  record: {iterations: [times], log_frequency: 10}

axes:
  instance: [C101_25, R201_25, RC201_25]
  graph.ng_size: [0, 8]
  pricing:
    exact:
      stages: [{algorithm: simple}]
    tabu-first:
      stages:
        - {algorithm: tabu, max_solutions: 20, max_iterations: 1000}
        - {algorithm: simple}

# One combination left out, by label: eleven runs.
exclude:
  - {instance: RC201_25, graph.ng_size: 0, pricing: tabu-first}
```

```sh
.venv-2/bin/python scripts/make_runs.py examples/matrix.yaml
.venv-2/bin/python scripts/make_runs.py examples/matrix.yaml --output my-folder
```

It writes one run file for each combination into `generated/<matrix>/` (ignored by git: it is derived), or into the
folder `--output` gives, and prints their names. It runs nothing.

- **`base`** is a mapping, or the path of a run file relative to the matrix file.
- **An axis** is a key of the run file, dotted for a nested one (`graph.ng_size`), and its values. A list of scalars
  gives each value its own label; a mapping of labels to values names a block of any kind (the pricing above). Two
  axes cannot overlap (`graph` and `graph.ng_size`).
- **The name** of a run is `key-label` for each axis, in the order of the axes (the first varies slowest), joined by
  `__`: `instance-C101_25__graph.ng_size-0__pricing-exact`. It is the file's name too, and at most 100 characters: give
  long values a short label.
- **`exclude`** is a list of partial combinations to leave out, by label:
  the example leaves out the one run with `RC201_25`, `graph.ng_size: 0` and `tabu-first`, and
  `exclude: [{instance: C101_25, pricing: tabu-first}]` would leave out every run with both. A label is the value of
  a scalar axis or the name of a block, and each key of an entry must be an axis.
- Every run is checked as `run_file.py` checks a file, and nothing is written unless all of them pass. A folder that
  holds anything is refused (regenerating into it would leave runs that no longer belong); an empty or missing one is
  used. To change a matrix, remove the folder, or write into another one and move the files.

The exit code is 0, or 2 for a matrix that is not one (an unknown key, a bad label, a run that is not valid).

## A folder of runs: `run_folder.py`

```sh
.venv-2/bin/python scripts/run_folder.py generated/matrix --repeats 3 \
    --python .venv-1/bin/python --python .venv-2/bin/python
```

It runs each `.yml` and `.yaml` file of the folder (not its subfolders), once for each round and each interpreter, one
subprocess each (`PATH scripts/run_file.py FILE --round K`). The order is the rounds outermost, then the files in the
order of their names, then the interpreters innermost, so the runs of one file on each version are close in time.

| Option               | What it does                                                                               |
| -------------------- | ------------------------------------------------------------------------------------------ |
| `--repeats N`        | the rounds `r1` to `rN` (default 1): the total, not the number to add                      |
| `--python PATH`      | an interpreter to run each file with; once for each environment (default: the one running) |
| `--output FOLDER`    | the folder that holds the run folders instead of `runs/`                                   |
| `--timeout SECONDS`  | kills a run still going after that long (default: never)                                   |
| `--retry-timeouts`   | runs again the runs that were killed by `--timeout`                                        |
| `--retry-crashes`    | runs again the runs that crashed                                                           |
| `--dry-run`          | does every check, prints what would be run, and runs nothing                               |

**What is run.** Each run has its own folder, named by its file, the commit of its interpreter's rcspp and its round,
so the batch knows before it starts what is done. It reads the commit from the stamp next to the interpreter (the
`rcspp-commit.json` of the environment). A batch started again over the same `--output` does what is left:

| A round that is...                             | The batch...                                                                        |
| ---------------------------------------------- | ----------------------------------------------------------------------------------- |
| finished (its folder has a `result.json`)      | skips it                                                                            |
| interrupted, or left going by a batch that died | runs it again; the old folder moves to `retried/` in the output                    |
| killed by `--timeout`                          | skips it, unless `--retry-timeouts`                                                 |
| crashed                                        | skips it, unless `--retry-crashes`                                                  |
| refused (this version cannot honour it)        | skips it, always                                                                    |

To add rounds, give the new total to `--repeats`. The batch prints `N to run, M already done, K skipped` before it
starts, then `[i/N]` for each run, then how many finished and which did not.

**What stops it before anything runs** (exit code 2): no run file in the folder; an interpreter that is not found; two
interpreters that hold the same rcspp commit (their runs would share folders); a file that is not a run; a run folder
that holds another config than its file's (two files with one name); an instance that is not found (a name that is
no file, or an LFS pointer that was not pulled: all of them are listed at once).

`--dry-run` does these checks and prints the plan, then each run that would be started (`would run [3/101] ...`), and
exits with 0: run it before a long batch, and again after a `git pull` or `git lfs pull`.

**Stopping.** `Ctrl-C` ends the run in progress, which is recorded as interrupted, and stops the batch. To stop without
losing the run in progress, create a file named `STOP` in the output folder (`touch runs/STOP`): the batch removes it
and stops before its next run. Either way the same command again goes on where it left off. A `STOP` that is there when
the batch starts stops it before its first run.

**`--timeout`** is for a run that hangs. A run has its own limit, `limits.timeout_s`, which the library enforces even
inside a pricing call; the kill is a margin above it. A killed run has no `result.json`, and its outcome says `killed`.

**Exit code.** 0 when every run that was started finished (or nothing was left to run); 1 when a run did not finish or
the batch stopped before the end; 2 when it was refused before starting.

## Recipes

**Compare two versions of rcspp.** Make the runs of a matrix, run them with both interpreters, and read the run
folders: the same file gives two folders, named by the two commits.

```sh
.venv-2/bin/python scripts/make_runs.py matrix.yaml --output generated/cmp
.venv-2/bin/python scripts/run_folder.py generated/cmp --output runs/cmp --repeats 5 --timeout 2100 \
    --python .venv-1/bin/python --python .venv-2/bin/python
```

**A long batch, unattended.** Start it in `tmux` or `screen` (closing an ssh session stops a plain command), give it its
own `--output`, and put the log in a file:

```sh
tmux new -s runs
.venv-2/bin/python scripts/run_folder.py generated/big --output runs/big --timeout 900 2>&1 | tee big.log
```

Detach with `Ctrl-b d`. To stop cleanly, `touch runs/big/STOP` from any shell; to go on, run the same command.
After a crash of the machine the same command is enough too: the interrupted runs are run again.

**Run again what failed.** After fixing a cause, `--retry-crashes` runs the crashed runs again, and `--retry-timeouts`
the killed ones; their old folders are kept in `retried/`.

## The other commands

`setup_venvs.py` builds `.venv-1` and `.venv-2` from a fresh clone, with Python 3.14 (see the README). `--lfs N` (1 or
2, default 2) chooses the submodule whose git LFS files, the instances, are pulled, and `--recreate` deletes and
rebuilds the environments.

`write_stamp.py SUBMODULE` writes the stamp of the environment of the interpreter that runs it: the commit of the git
tree the rcspp was built from (`external/rcspp-1`), the changes since it, and a digest of the files installed. The setup
runs it after each build; run it again after reinstalling rcspp in an environment by hand, or the runs will say the
stamp does not match the install.
