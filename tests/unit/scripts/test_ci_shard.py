"""scripts/ci/shard.py: a complete, disjoint, deterministic split of the unit test files; durations from junit; verify."""
import json
import random
from pathlib import Path

import pytest

from scripts.ci import shard


def _tree(tmp_path: Path, names, bodies=None) -> Path:
    for name in names:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text((bodies or {}).get(name, "def test_a():\n    pass\n"), encoding="utf-8")
    return tmp_path


NAMES = [f"tests/unit/pkg{i % 3}/test_f{i}.py" for i in range(17)] + ["tests/unit/test_top.py", "tests/unit/x_test.py"]


@pytest.fixture
def tree(tmp_path):
    root = _tree(tmp_path, NAMES + ["tests/unit/pkg0/helper.py", "tests/unit/__pycache__/test_cached.py"])
    return root


def _all(root, n, durations=None):
    return [shard.shard_files(k, n, durations, root) for k in range(1, n + 1)]


def test_the_listing_is_pytests_files_sorted_without_helpers_and_caches(tree):
    assert shard.list_test_files(tree) == sorted(NAMES)


def test_python_files_from_pytest_ini_is_honoured(tmp_path):
    root = _tree(tmp_path, ["tests/unit/check_a.py", "tests/unit/test_b.py"])
    (root / "pytest.ini").write_text("[pytest]\npython_files = check_*.py\n", encoding="utf-8")
    assert shard.list_test_files(root) == ["tests/unit/check_a.py"]


@pytest.mark.parametrize("n", [1, 2, 3, 4, 5])
def test_the_shards_are_a_complete_disjoint_partition(tree, n):
    parts = _all(tree, n)
    flat = [f for part in parts for f in part]
    assert sorted(flat) == sorted(NAMES)
    assert len(flat) == len(set(flat))
    assert shard.verify(parts, shard.list_test_files(tree)) == []


def test_the_split_is_deterministic(tree):
    durations = {f: float(i % 5) for i, f in enumerate(NAMES)}
    assert _all(tree, 4, durations) == _all(tree, 4, durations)
    assert _all(tree, 4) == _all(tree, 4)


def test_files_the_durations_do_not_know_are_still_assigned(tree):
    durations = {NAMES[0]: 100.0, NAMES[1]: 50.0}
    parts = _all(tree, 4, durations)
    assert sorted(f for part in parts for f in part) == sorted(NAMES)


def test_an_unreadable_or_foreign_durations_file_degrades_to_the_fallback(tmp_path):
    bad = tmp_path / "d.json"
    bad.write_text("[1, 2]", encoding="utf-8")
    assert shard.load_durations(str(bad)) == {}
    assert shard.load_durations(str(tmp_path / "none.json")) == {}
    assert shard.load_durations(None) == {}


def test_a_shard_outside_the_range_is_refused(tree):
    with pytest.raises(ValueError):
        shard.shard_files(5, 4, None, tree)
    with pytest.raises(ValueError):
        shard.shard_files(0, 4, None, tree)


JUNIT = """<?xml version="1.0"?>
<testsuites><testsuite>
<testcase classname="tests.unit.pkg0.test_f0" name="test_a" time="1.5"/>
<testcase classname="tests.unit.pkg0.test_f0" name="test_b[a.b-1]" time="0.5"/>
<testcase classname="tests.unit.pkg1.test_f1.TestKlass" name="test_c" time="2.0"/>
<testcase classname="tests.unit.test_top" name="test_d" time="0.25"/>
<testcase classname="tests.other.test_elsewhere" name="test_e" time="9"/>
</testsuite></testsuites>
"""


def test_durations_are_summed_per_file_from_junit(tmp_path):
    junit = tmp_path / "j.xml"
    junit.write_text(JUNIT, encoding="utf-8")
    got = shard.durations_from_junit([str(junit), str(tmp_path / "missing.xml")], sorted(NAMES))
    assert got == {"tests/unit/pkg0/test_f0.py": 2.0, "tests/unit/pkg1/test_f1.py": 2.0, "tests/unit/test_top.py": 0.25}


def test_the_durations_subcommand_prints_json(tree, tmp_path, monkeypatch, capsys):
    junit = tmp_path / "j.xml"
    junit.write_text(JUNIT, encoding="utf-8")
    monkeypatch.setattr(shard, "ROOT", tree)
    monkeypatch.setattr(shard, "list_test_files", lambda root=tree, test_dir=shard.TEST_DIR: sorted(NAMES))
    assert shard.main(["durations", str(junit)]) == 0
    assert json.loads(capsys.readouterr().out)["tests/unit/pkg0/test_f0.py"] == 2.0


def test_verify_catches_a_missing_and_a_duplicated_file(tree, tmp_path, monkeypatch, capsys):
    parts = _all(tree, 2)
    current = shard.list_test_files(tree)
    missing = [parts[0][1:], parts[1]]
    assert shard.verify(missing, current) == [f"missing: {parts[0][0]}"]
    duplicated = [parts[0] + [parts[1][0]], parts[1]]
    assert shard.verify(duplicated, current) == [f"duplicated: {parts[1][0]} (shards 1 and 2)"]
    monkeypatch.setattr(shard, "list_test_files", lambda *a, **k: current)
    lists = []
    for i, part in enumerate(missing):
        path = tmp_path / f"l{i}.txt"
        path.write_text("\n".join(part), encoding="utf-8")
        lists.append(str(path))
    assert shard.main(["verify", "--of", "2", *lists]) == 1
    assert "missing" in capsys.readouterr().out


def test_verify_subcommand_accepts_a_good_split(tree, tmp_path, monkeypatch, capsys):
    current = shard.list_test_files(tree)
    monkeypatch.setattr(shard, "list_test_files", lambda *a, **k: current)
    lists = []
    for i, part in enumerate(_all(tree, 3)):
        path = tmp_path / f"l{i}.txt"
        path.write_text("\n".join(part) + "\n", encoding="utf-8")
        lists.append(str(path))
    assert shard.main(["verify", "--of", "3", *lists]) == 0
    assert "none missing" in capsys.readouterr().out


def test_the_split_is_balanced_on_synthetic_weights():
    rng = random.Random(7)
    weights = {f"tests/unit/f{i:03d}.py": rng.uniform(0.1, 30.0) for i in range(300)}
    weights["tests/unit/heavy.py"] = 120.0
    for n in (2, 4, 5):
        loads = [sum(weights[f] for f in part) for part in shard.assign(weights, n)]
        mean = sum(weights.values()) / n
        assert max(loads) <= max(1.25 * mean, max(weights.values()))


def test_is_test_file_is_the_rule_the_listing_uses(tree):
    patterns = shard.test_file_patterns(tree)
    listed = set(shard.list_test_files(tree))
    for path in (tree / "tests/unit").rglob("*.py"):
        rel = path.relative_to(tree).as_posix()
        assert shard.is_test_file(path, patterns) == (rel in listed)
    assert not shard.is_test_file("tests/unit/__pycache__/test_x.py", patterns)
