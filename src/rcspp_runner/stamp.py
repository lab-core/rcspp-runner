#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""Which rcspp an environment holds: the commit it was built from, and what was really installed.

rcspp carries neither its commit nor a build stamp, and the install is a copy of a submodule's tree made at build time:
git at run time would describe the tree, not the code that runs. So the setup writes a stamp next to the environment
(``rcspp-commit.json``, by ``python -m rcspp_runner stamp``), and a run checks the stamp against the files installed.
"""

import hashlib
import json
import subprocess  # nosec B404: git only, with fixed arguments
import sys
from pathlib import Path
from typing import Any

#: The stamp's file name, in the environment's root.
STAMP_NAME = "rcspp-commit.json"


class StampError(RuntimeError):
    """An environment whose rcspp cannot be identified."""


# MARK: The tree


def git(arguments: list[str], tree: Path) -> bytes:
    """The output of a git command in `tree`; an error when it fails."""
    completed = subprocess.run(  # nosec B603 B607: git, found on the path, fixed arguments
        ["git", "-C", str(tree), *arguments], capture_output=True, check=True
    )
    return completed.stdout


def changes_digest(tree: Path) -> str | None:
    """A digest of what differs from the commit in `tree`, or None when nothing does.

    It covers the tracked files' changes and the contents of the untracked files git does not ignore: the build copies
    them too. It tells one set of changes from another, so that a tree changed, built, then changed again is not
    mistaken for the first.
    """
    if not git(["status", "--porcelain", "--untracked-files=all"], tree).strip():
        return None

    digest = hashlib.sha256(git(["diff", "HEAD"], tree))
    untracked = git(["ls-files", "--others", "--exclude-standard", "-z"], tree).split(b"\0")

    for name in sorted(name for name in untracked if name):
        digest.update(name + b"\0")
        digest.update((tree / name.decode("utf-8")).read_bytes())

    return digest.hexdigest()[:12]


# MARK: The install


def installed_rcspp() -> Path:
    """The folder of the rcspp this environment imports; an error unless it lies inside the environment: the runner
    never uses an rcspp found by path."""
    import rcspp

    folder = Path(rcspp.__file__).resolve().parent

    if Path(sys.prefix).resolve() not in folder.parents:
        raise StampError(f"rcspp is imported from {folder}, outside the environment {sys.prefix}")

    return folder


def install_digest(folder: Path) -> str:
    """The sha256 of the files in `folder` (relative paths and bytes, in order), the compiled module included. The
    bytecode caches are left out: importing writes them."""
    digest = hashlib.sha256()

    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)

        if not path.is_file() or "__pycache__" in relative.parts:
            continue

        data = path.read_bytes()
        digest.update(f"{relative.as_posix()}\0{len(data)}\0".encode("utf-8"))
        digest.update(data)

    return digest.hexdigest()


# MARK: The stamp


def write_stamp(submodule: Path, prefix: Path | None = None, folder: Path | None = None) -> dict[str, Any]:
    """Writes the stamp of the environment `prefix` (this one by default), built from the git tree `submodule`, and
    returns it. Run it once the install is done."""
    folder = installed_rcspp() if folder is None else folder
    changes = changes_digest(submodule)
    stamp = {
        "commit": git(["rev-parse", "HEAD"], submodule).decode().strip(),
        "describe": git(["describe", "--tags", "--always"], submodule).decode().strip(),
        "submodule": submodule.as_posix(),
        "dirty": changes is not None,
        "dirty_digest": changes,
        "install_digest": install_digest(folder),
    }
    (Path(sys.prefix) if prefix is None else prefix).joinpath(STAMP_NAME).write_text(
        json.dumps(stamp, indent=2) + "\n", encoding="utf-8"
    )
    return stamp


def read_stamp(prefix: Path | None = None) -> dict[str, Any] | None:
    """The stamp of the environment `prefix` (this one by default), or None when it has none."""
    path = (Path(sys.prefix) if prefix is None else prefix) / STAMP_NAME

    if not path.is_file():
        return None

    return json.loads(path.read_text(encoding="utf-8"))


def source_record(prefix: Path | None = None, folder: Path | None = None) -> dict[str, Any]:
    """What a run records of its rcspp: the stamp's commit and changes, the digest of the files installed now, and
    whether it is the stamp's.

    Without a stamp the commit and the changes are None, and so is the match: the run goes on, and a reader cannot
    tell which code it was. A stamp written before the digests existed has no digest to match.
    """
    stamp = read_stamp(prefix) or {}
    current = install_digest(installed_rcspp() if folder is None else folder)
    stamped = stamp.get("install_digest")
    return {
        "commit": stamp.get("commit"),
        "describe": stamp.get("describe"),
        "uncommitted_changes": stamp.get("dirty"),
        "changes_digest": stamp.get("dirty_digest"),
        "install_digest": current,
        "stamp_matches_install": None if stamped is None else stamped == current,
    }
