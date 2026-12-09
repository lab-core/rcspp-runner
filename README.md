# rcspp-runner

A YAML-driven runner for [rcspp](https://github.com/lab-core/rcspp) column generation runs. One YAML file describes
exactly one run. The runner records the metadata (rcspp commit, versions, machine, load), the result and a log.

Its first job is to run the same runs on two versions of rcspp and compare them on the same machine: equal iterations
and LP values. The two versions are git submodules, `external/rcspp-1` and `external/rcspp-2`, each built into its own
virtual environment, `.venv-1` and `.venv-2`.

The runner itself is not written yet: for now the repository holds the setup.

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
