"""No runtime import cycle in `src/` beyond today's (COACHING_PLATFORM_RFC §7.3).

The graph is every module of `src/` with an edge for each runtime import of another `src/` module, read with the shared
collector (`tests/support/arch_imports.py`): `TYPE_CHECKING` imports are excluded, as REQ-ARCH excludes them; an import
inside a function counts (it runs when the function runs); `from package import name` is an edge to the submodule when
`name` is one. A cycle group is a strongly connected component of more than one module.

`ALLOWED_CYCLES` was seeded at P1 with the groups that exist today, the four the RFC names (verified on the tree: a
13-module `drive_*` domain group; the `drive_parser` package's `capture`, `child` and `readers`; `fact_search_lists` and
`fact_search_rank`; `complexity_settings` and `user`; three of the four close only through function-level imports).
The list only shrinks: a new group fails, and so does a listed group that is no longer exactly a group (delete it, or
replace it with what is left). The coaching kernel and the type packages are born without cycles.
"""
from pathlib import Path
from typing import Dict, FrozenSet, Iterable, List, Set

import pytest

from tests.support.arch_imports import module_of, py_files, runtime_imports

ROOT = Path(__file__).resolve().parents[3]

ALLOWED_CYCLES: FrozenSet[FrozenSet[str]] = frozenset({
    frozenset({
        "src.domain.drive_access_policy", "src.domain.drive_connection", "src.domain.drive_connection_status",
        "src.domain.drive_line", "src.domain.drive_mount", "src.domain.drive_mount_line",
        "src.domain.drive_mount_table", "src.domain.drive_mounts", "src.domain.drive_path_target",
        "src.domain.drive_search", "src.domain.drive_search_line", "src.domain.drive_selection",
        "src.domain.drive_tier_render",
    }),
    frozenset({
        "src.adapters.drive_parser.capture", "src.adapters.drive_parser.child", "src.adapters.drive_parser.readers",
    }),
    frozenset({"src.domain.fact_search_lists", "src.domain.fact_search_rank"}),
    frozenset({"src.domain.complexity_settings", "src.domain.user"}),
})


# ----------------------------------------------------------------------------- the checker

def import_graph(root: Path, subpath: str = "src") -> Dict[str, Set[str]]:
    modules = {module_of(rel): rel for rel in py_files(root, subpath)}
    graph: Dict[str, Set[str]] = {m: set() for m in modules}
    for module, rel in modules.items():
        for ref in runtime_imports(root, rel):
            if ref.module in modules and ref.module != module:
                graph[module].add(ref.module)
    return graph


def cycle_groups(graph: Dict[str, Set[str]]) -> Set[FrozenSet[str]]:
    """The strongly connected components of more than one module (Tarjan, iterative)."""
    index: Dict[str, int] = {}
    low: Dict[str, int] = {}
    stack: List[str] = []
    on_stack: Set[str] = set()
    groups: Set[FrozenSet[str]] = set()
    counter = 0
    for start in sorted(graph):
        if start in index:
            continue
        work = [(start, iter(sorted(graph[start])))]
        index[start] = low[start] = counter
        counter += 1
        stack.append(start)
        on_stack.add(start)
        while work:
            node, children = work[-1]
            child = next(children, None)
            if child is not None:
                if child not in index:
                    index[child] = low[child] = counter
                    counter += 1
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(sorted(graph[child]))))
                elif child in on_stack:
                    low[node] = min(low[node], index[child])
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                component = set()
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.add(member)
                    if member == node:
                        break
                if len(component) > 1:
                    groups.add(frozenset(component))
    return groups


def _show(group: Iterable[str]) -> str:
    return ", ".join(sorted(group))


def cycle_problems(found: Set[FrozenSet[str]], allowed: FrozenSet[FrozenSet[str]]) -> List[str]:
    problems = []
    for group in sorted(found - allowed, key=_show):
        inside = [a for a in allowed if group < a]
        if inside:
            problems.append(f"  the allowed group [{_show(inside[0])}] shrank to [{_show(group)}]: replace its line "
                            "in ALLOWED_CYCLES with what is left")
        else:
            problems.append(f"  a new import cycle: [{_show(group)}]; break it (move the shared part down, or "
                            "inject it), never allowlist it")
    for group in sorted(allowed - found, key=_show):
        if not any(f < group for f in found):
            problems.append(f"  the allowed group [{_show(group)}] is no longer a cycle: delete its line in "
                            "ALLOWED_CYCLES")
    return problems


# ----------------------------------------------------------------------------- the check on the tree

@pytest.mark.slow
def test_src_has_no_import_cycle_beyond_the_shrinking_allowlist():
    problems = cycle_problems(cycle_groups(import_graph(ROOT)), ALLOWED_CYCLES)
    assert not problems, "import cycles in src/ (COACHING_PLATFORM_RFC §7.3):\n" + "\n".join(problems)


# ----------------------------------------------------------------------------- the checker's own tests

def _tree(root: Path, files: Dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


def test_a_runtime_cycle_is_found_with_relative_and_lazy_imports(tmp_path):
    root = _tree(tmp_path, {
        "src/__init__.py": "", "src/domain/__init__.py": "",
        "src/domain/a.py": "from . import b\n",
        "src/domain/b.py": "def f():\n    from src.domain.c import X\n",
        "src/domain/c.py": "from src.domain import a\nX = 1\n",
        "src/domain/d.py": "from src.domain import a\n",
    })
    assert cycle_groups(import_graph(root)) == {frozenset({"src.domain.a", "src.domain.b", "src.domain.c"})}


def test_a_type_checking_import_closes_no_cycle(tmp_path):
    root = _tree(tmp_path, {
        "src/__init__.py": "", "src/domain/__init__.py": "",
        "src/domain/a.py": "from src.domain import b\n",
        "src/domain/b.py": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from src.domain import a\n",
    })
    assert cycle_groups(import_graph(root)) == set()


def test_two_separate_cycles_are_two_groups(tmp_path):
    graph = {"a": {"b"}, "b": {"a"}, "c": {"d"}, "d": {"c", "a"}, "e": set()}
    assert cycle_groups(graph) == {frozenset({"a", "b"}), frozenset({"c", "d"})}


AB = frozenset({"a", "b"})
ABC = frozenset({"a", "b", "c"})


@pytest.mark.parametrize("found,allowed,expect", [
    ({ABC}, frozenset({ABC}), []),
    ({AB, frozenset({"x", "y"})}, frozenset({AB}), ["a new import cycle: [x, y]"]),
    ({AB}, frozenset({ABC}), ["shrank to [a, b]"]),
    (set(), frozenset({AB}), ["no longer a cycle: delete"]),
    ({ABC}, frozenset({AB}), ["a new import cycle: [a, b, c]", "[a, b] is no longer a cycle"]),
])
def test_the_allowlist_only_shrinks(found, allowed, expect):
    problems = cycle_problems(found, allowed)
    assert len(problems) == len(expect)
    for problem, words in zip(problems, expect):
        assert words in problem
