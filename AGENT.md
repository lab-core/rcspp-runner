# AGENT.md - Guide for AI agents working in this repository

This file holds what an agent needs to work here: what the repository is, how it is laid out, and the code style
and working style of its owner. `CLAUDE.md` points here.

## What the repository is

One YAML-driven runner for rcspp column generation runs. One YAML file describes exactly one run, and the runner
records the metadata (rcspp commit, versions, machine, load), the result and a log. It is a runner: it runs one file
in the environment it is started from and reads nothing back. Two versions of rcspp are installed side by side so that
the same file can run on either without a rebuild in between.

The runner is pure Python. rcspp itself is compiled (pybind11, C++23, CMake) and lives in two git submodules:

| Path                | Virtual environment | Role                                          |
| ------------------- | ------------------- | --------------------------------------------- |
| `external/rcspp-1`  | `.venv-1`           | One version of rcspp (the older, by convention) |
| `external/rcspp-2`  | `.venv-2`           | Another version of rcspp (the newer)          |

The names are neutral: any two versions can be installed. Each environment holds its submodule's rcspp, built and
installed, HiGHS, and the runner. The runner imports the rcspp of the environment it runs in and records its commit;
it never imports rcspp by path. `.venv-2` also holds the development tools and is the editor's interpreter.

## Layout

```text
src/rcspp_runner/     the runner package (src layout): the logic, no command line
scripts/              every command: setup_venvs.py (both environments, from a fresh clone), run_file.py (one run),
                      run_folder.py (a folder of run files, with repeats), make_runs.py (a matrix's run files),
                      write_stamp.py (an environment's stamp)
docs/                 usage, the run file and the output (tests check that every command, option, key and field
                      is described)
examples/             an example run file and an example matrix (committed); `generated/` holds the run files made
                      from a matrix (ignored)
tests/                pytest suite
external/             the two rcspp submodules; never edited, never formatted
.vscode/              editor settings, shared
```

Run folders and generated run files stay out of git (see `.gitignore`): the repository is public, and a run records the
hostname and the load of the machine.

## Commands

```sh
py -3.14 scripts/setup_venvs.py        # both environments; --recreate rebuilds, --lfs 1 pulls the instances of rcspp-1
.venv-1/Scripts/python scripts/run_file.py FILE   # one run, with the rcspp of that environment (.venv-2 too);
                                                  # --output FOLDER for the folder of the run folders
.venv-2/Scripts/python scripts/make_runs.py FILE   # the run files of a matrix, into generated/<matrix>/ (--output FOLDER)
.venv-2/Scripts/python scripts/run_folder.py FOLDER   # each run file of a folder; --repeats N, --python PATH (once per version), --output FOLDER, --timeout SECONDS
.venv-2/Scripts/python -m pytest       # tests (bin/python on Linux and macOS)
.venv-2/Scripts/pre-commit run --all-files
.venv-2/Scripts/pyright               # not a hook, but keep it clean
```

The Solomon instances are git LFS files, pulled for one submodule only (the other is checked out with
`GIT_LFS_SKIP_SMUDGE=1`).

## Code style

- **ASCII only** in code, comments, docstrings and tests: `<=`, `->`, never unicode math or box-drawing characters.
- **Section separators** are short `# MARK: Title` comments with nothing after the title (VS Code shows them on the
  minimap).
- **Blank lines** between the logical parts of a function (validation, setup, the loop, the result) and, inside a loop
  body, between steps. A blank line after every `if`/`for`/`try`/`with` block, and before a comment that starts a new
  step. Class bodies stay compact: dataclass fields with `#:` comments, no blank lines between them.
- **Plain, direct code** that the owner could have written: few functions, the flow visible in one place, no helper
  classes or indirection layers. Show a short draft before a large structure.
- 120 columns, formatted by black and isort, linted by flake8. Each source file starts with the licence header (see
  `src/rcspp_runner/__init__.py`).
- **pyright stays clean** on the Python files (configured in `pyproject.toml`), even though it is not a pre-commit
  hook: run it before leaving a change for review.
- Commits follow Conventional Commits (`type(scope): subject`), enforced by a pre-commit hook.

## Working style

- **Multi-commit work.** Write one planned commit at a time and leave it **uncommitted** for review (`git diff`).
  Commit only when told ("commit and do the next"), and run the full checks (pytest and
  `pre-commit run --all-files`) before committing what was approved. **Never push.**
- **Design talks.** Give a recommendation with its reason for every point, not a list of questions.
- Do not edit anything under `external/`.
