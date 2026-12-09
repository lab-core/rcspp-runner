#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""Build the two virtual environments from a fresh clone.

For each submodule external/rcspp-N: .venv-N holds that submodule's rcspp (built from source, with
HiGHS) and the runner itself. .venv-2 also holds the development tools and the pre-commit hooks.
Safe to re-run; --recreate rebuilds the environments from scratch.

Run it with Python 3.14:  py -3.14 scripts/setup_venvs.py
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSIONS = (1, 2)

# What each environment reports about its own rcspp, run by the environment's own interpreter.
PROBE = """
import json
import rcspp
import rcspp.column_generation as cg

names = lambda module: sorted(n for n in dir(module) if not n.startswith("_"))
print(json.dumps({"file": rcspp.__file__, "rcspp": names(rcspp), "column_generation": names(cg)}))
"""


def run(command, cwd=ROOT, env=None):
    """Run a command, echo it, and stop the script if it fails."""
    print("  $ " + " ".join(str(part) for part in command), flush=True)
    subprocess.run([str(part) for part in command], cwd=cwd, env=env, check=True)


def main():
    # MARK: Arguments
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--lfs", type=int, choices=VERSIONS, default=2, help="the submodule whose LFS files are pulled")
    parser.add_argument("--recreate", action="store_true", help="delete and rebuild the environments")
    args = parser.parse_args()

    # MARK: Preflight
    if sys.version_info < (3, 14):
        sys.exit("Python 3.14 is required to build the environments, this is " + sys.version.split()[0])

    for tool in ("git", "git-lfs"):
        if shutil.which(tool) is None:
            sys.exit(tool + " was not found on PATH")

    # MARK: Submodules
    # LFS files are skipped at checkout, and pulled for one submodule only. The nested pybind11 submodule
    # is not needed: the build gets pybind11 from its own build requirements.
    print("\n==> Submodules")
    skip_lfs = {**os.environ, "GIT_LFS_SKIP_SMUDGE": "1"}
    if os.name == "nt":
        run(["git", "config", "core.longpaths", "true"])

    run(["git", "submodule", "update", "--init"], env=skip_lfs)

    run(["git", "lfs", "pull"], cwd=ROOT / "external" / f"rcspp-{args.lfs}")

    # MARK: Environments
    commits = {}
    exposed = {}
    for version in VERSIONS:
        print(f"\n==> .venv-{version}")
        source = ROOT / "external" / f"rcspp-{version}"
        venv = ROOT / f".venv-{version}"
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

        if args.recreate and venv.exists():
            shutil.rmtree(venv)

        if not python.exists():
            run([sys.executable, "-m", "venv", venv])

        run([python, "-m", "pip", "install", "--quiet", "--upgrade", "pip"])

        # The submodule's rcspp is compiled here (pybind11, C++23, CMake), with its HiGHS extra.
        run([python, "-m", "pip", "install", f"{source}[highspy]"])

        # The runner is installed in every environment; the tools and the hooks only in the last one.
        extra = "[dev]" if version == VERSIONS[-1] else ""
        run([python, "-m", "pip", "install", "-e", f"{ROOT}{extra}"])

        # MARK: Check
        # rcspp does not carry its commit, so the build records it next to the environment.
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=source, capture_output=True, text=True, check=True
        ).stdout.strip()
        describe = subprocess.run(
            ["git", "describe", "--tags", "--always"], cwd=source, capture_output=True, text=True, check=True
        ).stdout.strip()
        (venv / "rcspp-commit.json").write_text(
            json.dumps({"commit": commit, "describe": describe, "submodule": f"external/rcspp-{version}"}, indent=2)
            + "\n"
        )

        probe = subprocess.run([str(python), "-I", "-c", PROBE], capture_output=True, text=True)
        if probe.returncode != 0:
            sys.exit(f".venv-{version} cannot import rcspp and rcspp.column_generation:\n{probe.stderr}")

        report = json.loads(probe.stdout.strip().splitlines()[-1])
        if venv.resolve() not in Path(report["file"]).resolve().parents:
            sys.exit(f".venv-{version} imports rcspp from {report['file']}, outside the environment")

        commits[version] = commit
        exposed[version] = report

    # MARK: Hooks
    print("\n==> Hooks")
    run([ROOT / ".venv-2" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"), "-m", "pre_commit", "install"])

    # MARK: Report
    print("\n==> Report")
    for version in VERSIONS:
        print(f".venv-{version}: rcspp {commits[version][:9]}  {exposed[version]['file']}")
        print(f"  rcspp: {' '.join(exposed[version]['rcspp'])}")
        print(f"  rcspp.column_generation: {' '.join(exposed[version]['column_generation'])}")

    first, second = exposed[VERSIONS[0]], exposed[VERSIONS[1]]
    for key in ("rcspp", "column_generation"):
        only_first = sorted(set(first[key]) - set(second[key]))
        only_second = sorted(set(second[key]) - set(first[key]))
        print(f"{key}: only in rcspp-1: {only_first or 'nothing'}; only in rcspp-2: {only_second or 'nothing'}")

    if commits[1] == commits[2]:
        print("warning: both environments report the same rcspp commit, so they do not compare two versions")

    print("\nDone. Activate one with .venv-1 or .venv-2 (Scripts/activate on Windows, bin/activate elsewhere).")


if __name__ == "__main__":
    main()
