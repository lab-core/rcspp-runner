# rcspp-runner

A YAML-driven runner for [rcspp](https://github.com/lab-core/rcspp) column generation runs. One YAML file describes
exactly one run. The runner records the metadata (rcspp commit, versions, machine, load), the result and a log.

The runner runs one file in the environment it is started from. Two versions of rcspp are git submodules,
`external/rcspp-1` and `external/rcspp-2`, each built into its own virtual environment, `.venv-1` and `.venv-2`, so
that the same file can run on either version without a rebuild in between: the interpreter you start decides which.
The runner only writes the run folders; what is done with them is up to whoever reads them.

## Running

```sh
.venv-1/Scripts/python scripts/run_file.py my-run.yaml
.venv-2/Scripts/python scripts/run_file.py my-run.yaml
```

The interpreter decides which rcspp runs. Each run writes a folder in `runs/` (ignored by git; `--output FOLDER` puts it
in another one, which may already hold other runs): the file as it was,
`metadata.json` (commit, versions, machine, load), `result.json`, the iterations, the last solution and a log.
`result.json` comes last: a folder that has one holds a run that finished. The exit code is 0 for a finished run, 1 for
a crash or an interrupt, and 2 for a run this rcspp cannot honour or a file that is not a run.

## Matrices

A matrix is a base run and a few axes, and its runs are the combinations of the axes' values. A matrix file says them
(see `examples/matrix.yaml`); `scripts/make_runs.py` writes one run file for each combination into
`generated/<matrix>/` (ignored by git: it is derived), named after the values of the axes:

```sh
.venv-2/Scripts/python scripts/make_runs.py examples/matrix.yaml
.venv-2/Scripts/python scripts/make_runs.py examples/matrix.yaml --output my-folder   # another folder
```

It runs nothing, and it refuses a folder that holds anything, so a regenerated matrix never keeps runs
that left it. Run each file with the interpreter of the environment whose rcspp is meant, as above, or run the folder
with `scripts/run_folder.py`:

```sh
.venv-2/Scripts/python scripts/run_folder.py generated/matrix --repeats 3 \
    --python .venv-1/Scripts/python.exe --python .venv-2/Scripts/python.exe
```

`--output FOLDER` gives the run folders of the whole batch one place.

Each `.yml` and `.yaml` file of the folder is run once for each repeat and each interpreter, one subprocess each, the
repeats outermost and the interpreters innermost, so the runs of one file on each version are close in time. A run that
does not finish does not stop the batch; the exit code is 1 if any did not.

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
