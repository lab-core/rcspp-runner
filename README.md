# rcspp-runner

A YAML-driven runner for [rcspp](https://github.com/lab-core/rcspp) column generation runs. One YAML file describes
exactly one run. The runner records the metadata (rcspp commit, versions, machine, load), the result and a log.

The runner runs one file in the environment it is started from. Two versions of rcspp are git submodules,
`external/rcspp-1` and `external/rcspp-2`, each built into its own virtual environment, `.venv-1` and `.venv-2`, so
that the same file can run on either version without a rebuild in between: the interpreter you start decides which.
The runner only writes the run folders; what is done with them is up to whoever reads them.

Documentation:

- [docs/usage.md](docs/usage.md): the commands, their options, and recipes (one run, a matrix, a folder of runs, a
  long batch that can be stopped and resumed);
- [docs/run-file.md](docs/run-file.md): every key of a run file and what it means;
- [docs/output.md](docs/output.md): what a run writes, every field and its meaning, and how to read the runs.

## Quickstart

After the setup below, both environments exist. The interpreter you start decides which rcspp runs.

**One run.** `examples/run.yaml` shows every key of a run file, each commented with its default. Copy it and edit it,
then run it with either version:

```sh
.venv-1/Scripts/python scripts/run_file.py examples/run.yaml
.venv-2/Scripts/python scripts/run_file.py examples/run.yaml
```

The run is written in a new folder of `runs/` (ignored by git). `--output FOLDER` puts it in another one, which may
already hold other runs. `--round K` names the folder's round (`-r<K>`) instead of taking the first free one, and refuses
a round that exists. The exit code is 0 for a finished run, 1 for a crash or an interrupt, and 2 for a run this
rcspp cannot honour or a file that is not a run.

**A matrix.** A matrix is a base run and a few axes, and its runs are the combinations of the axes' values
(`examples/matrix.yaml`). `scripts/make_runs.py` writes one run file for each combination into `generated/<matrix>/`
(ignored by git: it is derived), named after the values of the axes:

```sh
.venv-2/Scripts/python scripts/make_runs.py examples/matrix.yaml
.venv-2/Scripts/python scripts/make_runs.py examples/matrix.yaml --output my-folder   # another folder
```

It runs nothing, and it refuses a folder that holds anything, so a regenerated matrix never keeps runs that left it.

**A batch.** `scripts/run_folder.py` runs each `.yml` and `.yaml` file of a folder, once for each repeat and each
interpreter, one subprocess each:

```sh
.venv-2/Scripts/python scripts/run_folder.py generated/matrix --repeats 3 \
    --python .venv-1/Scripts/python.exe --python .venv-2/Scripts/python.exe
```

The rounds are outermost and the interpreters innermost, so the runs of one file on each version are close in time.
Each run folder is named after its round (`<name>-<commit>-r<k>`, `--repeats N` is `r1` to `rN`), so a batch started
again over the same output does what is left: a round with a `result.json` is skipped, one that was interrupted or
left going by a stopped batch is run again (its old folder goes to `retried/`), and one that was killed or that
crashed is skipped unless `--retry-timeouts` or `--retry-crashes` asks for it. To add rounds, give the new total to
`--repeats`. A run that does not finish does not stop the batch; the exit code is 1 if any did not. `--output FOLDER`
gives the run folders of the whole batch one place, and `--timeout SECONDS` kills a run that is still going after that
long (set it above the run's own `limits.timeout_s`), which leaves a folder without a `result.json` that says it was
killed. A file that is not a run, or a folder that holds another config than its file's, stops the batch before it runs
anything.

To stop a batch without losing the run in progress, create a file named `STOP` in the output folder (`touch
runs/STOP`): the batch removes it and stops before its next run, with the exit code 1, and the same command picks up
where it left off.

**A run folder** is named `<name>-<commit>-r<k>` and holds:

| File               | What                                                                                  |
| ------------------ | ------------------------------------------------------------------------------------- |
| `run.yaml`         | the file as it was                                                                    |
| `metadata.json`    | the rcspp commit, the versions, the machine and its load, the config and its digest, the run's `wall_seconds` and the library call's `call_seconds` |
| `iterations.jsonl` | one line per iteration, as `record.iterations` asks                                   |
| `solution.json`    | the last LP's solution, and the integer one when it was solved                        |
| `log.txt`          | the log                                                                               |
| `result.json`      | the result; written last, so a folder that has one holds a run that finished          |

## Setup

You need Python 3.14, git, git-lfs, and a C++23 toolchain for the CMake build of rcspp (on Windows, Visual Studio or
LLVM clang).

```sh
git clone https://github.com/lab-core/rcspp-runner.git
cd rcspp-runner
py -3.14 scripts/setup_venvs.py
```

The script initializes the submodules, creates `.venv-1` and `.venv-2`, builds and installs each submodule's rcspp
with HiGHS and the runner, installs the development tools and the pre-commit hooks in `.venv-2`, and checks that each
environment imports its own rcspp and reports a different commit. The Solomon instances (git LFS) are pulled for one
submodule only, `external/rcspp-2` by default: `--lfs 1` chooses the other. `--recreate` rebuilds the environments.

## Development

```sh
.venv-2/Scripts/python -m pytest
.venv-2/Scripts/pre-commit run --all-files
```

Use `bin` instead of `Scripts` on Linux and macOS. Commits follow
[Conventional Commits](https://www.conventionalcommits.org/).

## Contributing

The repository is maintained by the lab's maintainers only: nobody else can push. Issues are welcome for bugs and
requests. A pull request from a fork is read, but not expected. Vulnerabilities go through the private channel in
[SECURITY.md](SECURITY.md).

## Licence

MIT, see [LICENSE](LICENSE).
