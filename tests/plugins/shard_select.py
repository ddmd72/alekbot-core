"""Limits a run to one CI shard's test files (`make ci-shard`), by ignoring every other test file at collection.

Enabled by `-p tests.plugins.shard_select`; active only when SHARD_FILES names the shard's list (one repo-relative path per
line, as `scripts/ci/shard.py files` prints it). Without SHARD_FILES it does nothing.

Why a plugin and not the files as arguments: pytest re-creates the sibling nodes of every argument's directory per argument,
so ~800 file arguments make collection quadratic; `pytest tests/unit` with this plugin collects the same items in a
fraction of the time. A test file is recognised by `scripts.ci.shard.is_test_file`, the rule the shard listing uses;
directories, conftests and support modules are never ignored. A missing, unreadable or empty list is a usage error:
a shard that silently ran nothing, or everything, would pass CI by accident.
"""
import os
from pathlib import Path
from typing import Optional, Set

import pytest

from scripts.ci import shard


def _load() -> Optional[Set[str]]:
    name = os.environ.get("SHARD_FILES")
    if not name:
        return None
    try:
        lines = Path(name).read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise pytest.UsageError(f"SHARD_FILES={name!r} is not readable: {exc}")
    listed = {line.strip() for line in lines if line.strip()}
    if not listed:
        raise pytest.UsageError(f"SHARD_FILES={name!r} lists no test files")
    return listed


def pytest_configure(config):
    config._shard_files = _load()
    config._shard_patterns = shard.test_file_patterns(Path(config.rootpath))


def pytest_ignore_collect(collection_path, config):
    listed = getattr(config, "_shard_files", None)
    if listed is None or not shard.is_test_file(collection_path, config._shard_patterns):
        return None
    try:
        rel = Path(collection_path).relative_to(config.rootpath).as_posix()
    except ValueError:
        return None
    return None if rel in listed else True
