#  Copyright (c) 2025 Laboratory for Combinatorial Optimization in Real-time Environment
#  and contributors.
#  SPDX-License-Identifier: MIT
"""The stamp of an environment: the commit, the changes since it, and the files installed."""

import json
import subprocess
from pathlib import Path

import pytest

from rcspp_runner.__main__ import main
from rcspp_runner.stamp import (
    STAMP_NAME,
    StampError,
    changes_digest,
    install_digest,
    installed_rcspp,
    read_stamp,
    source_record,
    write_stamp,
)


def git(tree: Path, *arguments: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "-C", str(tree), *arguments],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def tree(tmp_path):
    """A git tree with one commit, a tracked file and an ignored folder."""
    folder = tmp_path / "tree"
    folder.mkdir()
    git(folder, "init", "-q")
    (folder / ".gitignore").write_text("build/\n")
    (folder / "a.txt").write_text("one\n")
    git(folder, "add", ".")
    git(folder, "commit", "-q", "-m", "first")
    return folder


@pytest.fixture
def package(tmp_path):
    """A folder that stands for an installed rcspp."""
    folder = tmp_path / "rcspp"
    (folder / "sub").mkdir(parents=True)
    (folder / "__init__.py").write_text("x = 1\n")
    (folder / "sub" / "module.py").write_text("y = 2\n")
    (folder / "_core.pyd").write_bytes(b"\x00\x01\x02")
    return folder


# MARK: The tree


def test_clean_tree_has_no_digest(tree):
    assert changes_digest(tree) is None


def test_tracked_changes_have_a_digest_that_follows_them(tree):
    (tree / "a.txt").write_text("two\n")
    first = changes_digest(tree)
    (tree / "a.txt").write_text("three\n")
    second = changes_digest(tree)

    assert first is not None and len(first) == 12
    assert second != first

    (tree / "a.txt").write_text("two\n")

    assert changes_digest(tree) == first


def test_untracked_files_count_and_ignored_ones_do_not(tree):
    (tree / "build").mkdir()
    (tree / "build" / "junk.o").write_text("x")

    assert changes_digest(tree) is None

    (tree / "new.py").write_text("a\n")
    first = changes_digest(tree)
    (tree / "new.py").write_text("b\n")

    assert first is not None
    assert changes_digest(tree) != first


# MARK: The install


def test_install_digest_follows_content_and_paths_not_bytecode(package):
    first = install_digest(package)

    assert len(first) == 64
    assert install_digest(package) == first

    (package / "__pycache__").mkdir()
    (package / "__pycache__" / "x.pyc").write_bytes(b"cache")

    assert install_digest(package) == first

    (package / "sub" / "module.py").write_text("y = 3\n")
    second = install_digest(package)

    assert second != first

    (package / "sub" / "module.py").rename(package / "sub" / "other.py")

    assert install_digest(package) != second


def test_this_environments_rcspp_is_inside_it():
    assert (installed_rcspp() / "__init__.py").is_file()


# MARK: The stamp


def test_write_and_read_stamp(tree, package, tmp_path):
    prefix = tmp_path / "venv"
    prefix.mkdir()
    (tree / "a.txt").write_text("changed\n")
    stamp = write_stamp(tree, prefix, package)

    assert read_stamp(prefix) == stamp
    assert json.loads((prefix / STAMP_NAME).read_text()) == stamp
    assert len(stamp["commit"]) == 40
    assert stamp["dirty"] is True
    assert stamp["dirty_digest"] == changes_digest(tree)
    assert stamp["install_digest"] == install_digest(package)
    assert stamp["submodule"] == tree.as_posix()


def test_no_stamp(tmp_path):
    assert read_stamp(tmp_path) is None


def test_source_record(tree, package, tmp_path):
    prefix = tmp_path / "venv"
    prefix.mkdir()
    stamp = write_stamp(tree, prefix, package)
    record = source_record(prefix, package)

    assert record["commit"] == stamp["commit"]
    assert record["uncommitted_changes"] is False
    assert record["changes_digest"] is None
    assert record["install_digest"] == stamp["install_digest"]
    assert record["stamp_matches_install"] is True

    # The install changes after the stamp.
    (package / "__init__.py").write_text("x = 2\n")
    changed = source_record(prefix, package)

    assert changed["stamp_matches_install"] is False
    assert changed["commit"] == stamp["commit"]


def test_source_record_without_a_stamp_or_without_digests(package, tmp_path):
    record = source_record(tmp_path, package)

    assert record["commit"] is None
    assert record["uncommitted_changes"] is None
    assert record["stamp_matches_install"] is None
    assert record["install_digest"] == install_digest(package)

    # A stamp from before the digests existed.
    (tmp_path / STAMP_NAME).write_text(json.dumps({"commit": "a" * 40, "describe": "aaaa", "submodule": "x"}))
    old = source_record(tmp_path, package)

    assert old["commit"] == "a" * 40
    assert old["stamp_matches_install"] is None


def test_stamp_refuses_an_rcspp_outside_the_environment(monkeypatch, tmp_path):
    import rcspp

    outside = tmp_path / "elsewhere" / "rcspp"
    outside.mkdir(parents=True)
    monkeypatch.setattr(rcspp, "__file__", str(outside / "__init__.py"))

    with pytest.raises(StampError, match="outside the environment"):
        installed_rcspp()


def test_stamp_command(tree, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr("sys.prefix", str(tmp_path))
    monkeypatch.setattr("rcspp_runner.stamp.installed_rcspp", lambda: tmp_path)

    assert main(["stamp", str(tree)]) == 0
    assert "dirty: False" in capsys.readouterr().out
    assert (tmp_path / STAMP_NAME).is_file()
