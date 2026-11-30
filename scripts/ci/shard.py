"""Splits the unit test files into balanced shards for parallel CI jobs (.github/workflows/ci.yml, job `unit`).

Stdlib only; run as `python scripts/ci/shard.py ...`.

  files --shard K --of N [--durations P]   shard K (1-based) of N: its test files, one per line
  durations JUNIT...                        per-file seconds as JSON, summed from pytest junit XML files
  verify --of N LISTFILE...                 the per-shard lists are disjoint and together equal the current listing

The split is by file (never by test), greedy longest-processing-time first: files by weight descending (ties by path)
onto the currently lightest shard (ties by shard index). The weight of a file is its recorded duration when a durations
JSON names it; a file the JSON does not know (a new file) gets the median of the known weights. With no JSON at all the
weight is the file's count of `def test_` lines plus one. Correctness never depends on the JSON, only balance: every
listed file lands in exactly one shard whatever the weights are, and `verify` proves it on the real lists.
"""
from __future__ import annotations

import argparse
import configparser
import fnmatch
import json
import statistics
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Union

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = "tests/unit"
DEFAULT_PATTERNS = ["test_*.py", "*_test.py"]


def test_file_patterns(root: Path) -> List[str]:
    """`python_files` from pytest.ini when set, else pytest's defaults."""
    ini = root / "pytest.ini"
    if ini.is_file():
        parser = configparser.ConfigParser()
        parser.read(ini, encoding="utf-8")
        found = parser.get("pytest", "python_files", fallback="").split()
        if found:
            return found
    return DEFAULT_PATTERNS


def is_test_file(path: Union[str, Path], patterns: List[str]) -> bool:
    """True for a file pytest collects as a test module: its name matches `patterns`, and it is not a bytecode cache entry.

    The one definition of "test file": the shard listing and the `tests.plugins.shard_select` plugin both use it.
    """
    parts = Path(path).parts
    if not parts or "__pycache__" in parts:
        return False
    return any(fnmatch.fnmatch(parts[-1], pattern) for pattern in patterns)


def list_test_files(root: Path = ROOT, test_dir: str = TEST_DIR) -> List[str]:
    """Repo-relative, sorted paths of the test files under `test_dir`, as pytest would collect them."""
    patterns = test_file_patterns(root)
    return sorted(
        path.relative_to(root).as_posix() for path in (root / test_dir).rglob("*.py") if is_test_file(path, patterns)
    )


def load_durations(path: Optional[str]) -> Dict[str, float]:
    """The durations JSON, or {} when absent or unreadable: balance degrades, correctness does not."""
    if not path:
        return {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: float(v) for k, v in data.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}


def _count_tests(root: Path, rel: str) -> int:
    try:
        text = (root / rel).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0
    return sum(1 for line in text.splitlines() if "def test_" in line)


def weigh(files: Iterable[str], durations: Dict[str, float], root: Path = ROOT) -> Dict[str, float]:
    files = list(files)
    known = [durations[f] for f in files if f in durations]
    if known:
        fallback = float(statistics.median(known))
        return {f: durations.get(f, fallback) for f in files}
    return {f: float(_count_tests(root, f) + 1) for f in files}


def assign(weights: Dict[str, float], shards: int) -> List[List[str]]:
    """Greedy LPT. Deterministic: weight descending then path; lightest shard then lowest index."""
    buckets: List[List[str]] = [[] for _ in range(shards)]
    loads = [0.0] * shards
    for rel in sorted(weights, key=lambda f: (-weights[f], f)):
        target = min(range(shards), key=lambda i: (loads[i], i))
        buckets[target].append(rel)
        loads[target] += weights[rel]
    return [sorted(b) for b in buckets]


def shard_files(shard: int, shards: int, durations: Optional[Dict[str, float]] = None, root: Path = ROOT) -> List[str]:
    if shards < 1 or not 1 <= shard <= shards:
        raise ValueError(f"shard {shard} is outside 1..{shards}")
    files = list_test_files(root)
    return assign(weigh(files, durations or {}, root), shards)[shard - 1]


def _module_of(rel: str) -> str:
    return rel[:-3].replace("/", ".") if rel.endswith(".py") else rel.replace("/", ".")


def durations_from_junit(junit_paths: Iterable[str], files: List[str]) -> Dict[str, float]:
    """Seconds per test file, summed over every testcase; the classname maps to the longest matching module."""
    modules = {_module_of(f): f for f in files}
    totals: Dict[str, float] = {}
    for junit in junit_paths:
        try:
            tree = ET.parse(junit)
        except (OSError, ET.ParseError):
            continue
        for case in tree.iter("testcase"):
            parts = case.get("classname", "").split(".")
            for cut in range(len(parts), 0, -1):
                rel = modules.get(".".join(parts[:cut]))
                if rel:
                    try:
                        seconds = float(case.get("time", "0") or 0)
                    except ValueError:
                        seconds = 0.0
                    totals[rel] = totals.get(rel, 0.0) + seconds
                    break
    return {k: round(v, 3) for k, v in sorted(totals.items())}


def verify(lists: List[List[str]], current: List[str]) -> List[str]:
    """Problems found (empty when the lists are pairwise disjoint and their union is the current listing)."""
    problems: List[str] = []
    seen: Dict[str, int] = {}
    for index, files in enumerate(lists, start=1):
        for rel in files:
            if rel in seen:
                problems.append(f"duplicated: {rel} (shards {seen[rel]} and {index})")
            else:
                seen[rel] = index
    for rel in sorted(set(current) - set(seen)):
        problems.append(f"missing: {rel}")
    for rel in sorted(set(seen) - set(current)):
        problems.append(f"unknown: {rel} (not in the current listing)")
    return problems


def main(argv: List[str]) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_files = sub.add_parser("files")
    p_files.add_argument("--shard", type=int, required=True)
    p_files.add_argument("--of", type=int, required=True)
    p_files.add_argument("--durations")
    p_dur = sub.add_parser("durations")
    p_dur.add_argument("junit", nargs="+")
    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--of", type=int, required=True)
    p_ver.add_argument("lists", nargs="+")
    args = parser.parse_args(argv)

    if args.cmd == "files":
        try:
            files = shard_files(args.shard, args.of, load_durations(args.durations))
        except ValueError as exc:
            print(f"shard: {exc}", file=sys.stderr)
            return 2
        print("\n".join(files))
        return 0
    if args.cmd == "durations":
        print(json.dumps(durations_from_junit(args.junit, list_test_files()), indent=1, sort_keys=True))
        return 0
    if len(args.lists) != args.of:
        print(f"verify: {len(args.lists)} lists given, --of says {args.of}", file=sys.stderr)
        return 1
    lists = [[ln.strip() for ln in Path(p).read_text(encoding="utf-8").splitlines() if ln.strip()] for p in args.lists]
    problems = verify(lists, list_test_files())
    for line in problems:
        print(line)
    if problems:
        return 1
    print(f"verify: {sum(len(x) for x in lists)} files in {len(lists)} disjoint shards, none missing")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
