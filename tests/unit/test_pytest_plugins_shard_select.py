"""tests/plugins/shard_select.py: SHARD_FILES limits a run to the listed test files; no list means no effect."""
import pytest

from scripts.ci import shard
from tests.support.plugin_runs import isolate_switches, plugin_conftest

pytest_plugins = ["pytester"]

PASSING = "def test_ok():\n    pass\n"


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    isolate_switches(monkeypatch)
    monkeypatch.delenv("SHARD_FILES", raising=False)


def _project(pytester, names=("test_a.py", "test_b.py"), extra_conftest=""):
    pytester.makeconftest(plugin_conftest("shard_select") + extra_conftest)
    for name in names:
        pytester.makepyfile(**{name[:-3]: PASSING})


def _list(pytester, monkeypatch, *lines):
    path = pytester.path / "shard-files.txt"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    monkeypatch.setenv("SHARD_FILES", str(path))


def _collected(pytester):
    result = pytester.runpytest("--collect-only", "-q", "-p", "no:cacheprovider")
    return result, [line for line in result.outlines if "::" in line]


def test_only_listed_test_files_are_collected(pytester, monkeypatch):
    _project(pytester)
    _list(pytester, monkeypatch, "test_a.py")
    _, items = _collected(pytester)
    assert items == ["test_a.py::test_ok"]


def test_a_file_outside_the_list_is_never_imported(pytester, monkeypatch):
    _project(pytester, names=("test_a.py",))
    pytester.makepyfile(test_b="open('imported.marker', 'w').close()\n" + PASSING)
    _list(pytester, monkeypatch, "test_a.py")
    _collected(pytester)
    assert not (pytester.path / "imported.marker").exists()


def test_conftests_and_support_modules_are_untouched(pytester, monkeypatch):
    _project(pytester, names=("test_a.py",), extra_conftest="MARK = 'conftest-loaded'\n")
    pytester.makepyfile(helper="VALUE = 1\n")
    pytester.makepyfile(test_a="import helper\n\ndef test_ok():\n    assert helper.VALUE == 1\n")
    _list(pytester, monkeypatch, "test_a.py")
    result = pytester.runpytest("-p", "no:cacheprovider")
    result.assert_outcomes(passed=1)


def test_without_shard_files_everything_is_collected(pytester):
    _project(pytester)
    _, items = _collected(pytester)
    assert items == ["test_a.py::test_ok", "test_b.py::test_ok"]


def test_a_missing_list_file_is_a_usage_error(pytester, monkeypatch):
    _project(pytester)
    monkeypatch.setenv("SHARD_FILES", str(pytester.path / "absent.txt"))
    result, items = _collected(pytester)
    assert items == []
    result.stderr.fnmatch_lines(["*SHARD_FILES*not readable*"])


def test_an_empty_list_is_a_usage_error(pytester, monkeypatch):
    _project(pytester)
    _list(pytester, monkeypatch)
    result, items = _collected(pytester)
    assert items == []
    result.stderr.fnmatch_lines(["*SHARD_FILES*lists no test files*"])


def test_a_custom_python_files_pattern_is_read_like_shard_py_reads_it(pytester, monkeypatch):
    pytester.makefile(".ini", pytest="[pytest]\npython_files = *_check.py\n")
    pytester.makeconftest(plugin_conftest("shard_select"))
    pytester.makepyfile(a_check=PASSING, b_check=PASSING, test_c=PASSING)
    _list(pytester, monkeypatch, "a_check.py")
    _, items = _collected(pytester)
    assert items == ["a_check.py::test_ok"]
    assert shard.list_test_files(pytester.path, ".") == ["a_check.py", "b_check.py"]
