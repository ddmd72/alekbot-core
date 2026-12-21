"""No type-certain name in the kernel (COACHING_PLATFORM_RFC §7.2).

In the kernel's files (`tests/support/coaching_wall.py`: the paths of wall rule 1, and the plan checker agent) this
bans only forms that are certainly a type's:
- the type package's `ProjectType` member (`ProjectType.LEARNING`, `ProjectType["LEARNING"]`);
- a string literal that starts with a package id and a colon (`"learning:…"`, an f-string included); a type's step
  ids carry that prefix (§5.2.9), so this also bans them;
- an import of the type package (`src.*.coaching_types.<package>`), literal dynamic imports included.

It never bans a bare word: `"learning"` is also the general module's name, `LEARNING_TOOL` and a memory domain.
The host's per-type tables (§6.4) are outside its scope.

The package ids are Learning (a type by decision D1, before its folders exist), every folder under
`src/*/coaching_types/`, and every type template under `src/skills/projects/types/` that says `coaching: true`.
"""
import ast
import re
from pathlib import Path
from typing import Dict, Iterable, List, Set

import pytest
import yaml

from tests.support.arch_imports import py_files, runtime_imports
from tests.support.coaching_wall import SEED_TYPE_PACKAGES, is_kernel_file, type_package_of_module

ROOT = Path(__file__).resolve().parents[3]
PROJECT_TEMPLATE = "src/domain/project_template.py"
TEMPLATES = "src/skills/projects/types"
TYPE_FOLDER = re.compile(r"^src/[^/]+/coaching_types/([a-z_][a-z0-9_]*)/")


# ----------------------------------------------------------------------------- the checker

def type_package_ids(root: Path) -> Set[str]:
    ids = set(SEED_TYPE_PACKAGES)
    for rel in py_files(root, "src"):
        m = TYPE_FOLDER.match(rel)
        if m:
            ids.add(m.group(1))
    for template in sorted((root / TEMPLATES).glob("*/template.yaml")):
        data = yaml.safe_load(template.read_text()) or {}
        if isinstance(data, dict) and data.get("coaching") is True:
            ids.add(str(data.get("type") or template.parent.name))
    return ids


def project_type_members(root: Path, ids: Iterable[str]) -> Dict[str, str]:
    """package id -> `ProjectType` member name, for the ids that are members (a test-only type is not one)."""
    wanted = set(ids)
    members: Dict[str, str] = {}
    path = root / PROJECT_TEMPLATE
    if not path.is_file():
        return members
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.ClassDef) and node.name == "ProjectType":
            for stmt in node.body:
                if (isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Constant)
                        and stmt.value.value in wanted and isinstance(stmt.targets[0], ast.Name)):
                    members[stmt.value.value] = stmt.targets[0].id
    return members


def _is_project_type(node: ast.AST) -> bool:
    return (isinstance(node, ast.Name) and node.id == "ProjectType") or (
        isinstance(node, ast.Attribute) and node.attr == "ProjectType")


def literal_violations(root: Path, ids: Iterable[str], members: Dict[str, str]) -> List[str]:
    prefixes = tuple(f"{i}:" for i in sorted(ids))
    names = set(members.values())
    found: Set[str] = set()
    for rel in py_files(root, "src"):
        if not is_kernel_file(rel):
            continue
        for node in ast.walk(ast.parse((root / rel).read_text(), filename=rel)):
            line = getattr(node, "lineno", 0)
            if isinstance(node, ast.Attribute) and node.attr in names and _is_project_type(node.value):
                found.add(f"  {rel}:{line} names ProjectType.{node.attr}")
            elif (isinstance(node, ast.Subscript) and _is_project_type(node.value)
                  and isinstance(node.slice, ast.Constant) and node.slice.value in names):
                found.add(f"  {rel}:{line} names ProjectType[{node.slice.value!r}]")
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith(prefixes):
                found.add(f"  {rel}:{line} has the type-certain literal {node.value[:40]!r}")
        for ref in runtime_imports(root, rel, dynamic=True):
            package = type_package_of_module(ref.module)
            if package in ids:
                found.add(f"  {rel}:{ref.lineno} imports type package {package!r} ({ref.module})")
    return sorted(found)


# ----------------------------------------------------------------------------- the check on the tree

def test_the_kernel_names_no_type():
    ids = type_package_ids(ROOT)
    found = literal_violations(ROOT, ids, project_type_members(ROOT, ids))
    assert not found, ("the kernel names a type (COACHING_PLATFORM_RFC §7.2); a type's names reach the kernel only "
                       "through its descriptor:\n" + "\n".join(found))


def test_learning_is_a_type_package_and_its_project_type_member_is_found():
    ids = type_package_ids(ROOT)
    assert "learning" in ids
    # A rename of the member would silently stop the member check: pin it.
    assert project_type_members(ROOT, ids)["learning"] == "LEARNING"


# ----------------------------------------------------------------------------- the checker's own tests

def _tree(root: Path, files: Dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


BASE = {
    PROJECT_TEMPLATE: "from enum import Enum\n\n\nclass ProjectType(str, Enum):\n    GOAL = 'goal'\n"
                      "    LEARNING = 'learning'\n",
    "src/domain/coaching/__init__.py": "",
    "src/domain/coaching_types/__init__.py": "",
    "src/domain/coaching_types/learning/__init__.py": "",
    "src/domain/coaching_types/learning/vocabulary.py": "KIND = 'learning:sample'\n",
}


def _check(tmp_path: Path, extra: Dict[str, str]) -> List[str]:
    root = _tree(tmp_path, {**BASE, **extra})
    ids = type_package_ids(root)
    return literal_violations(root, ids, project_type_members(root, ids))


@pytest.mark.parametrize("rel,text", [
    ("src/domain/coaching/status.py", "from src.domain.project_template import ProjectType\nT = ProjectType.LEARNING\n"),
    ("src/domain/coaching/status.py", "import src.domain.project_template as pt\nT = pt.ProjectType.LEARNING\n"),
    ("src/domain/coaching/status.py", "from src.domain.project_template import ProjectType\nT = ProjectType['LEARNING']\n"),
    ("src/domain/coaching/due_kinds.py", "KIND = 'learning:sample'\n"),
    ("src/services/coaching/day_task.py", "def f(x):\n    return f'learning:{x}'\n"),
    ("src/domain/coaching/steps.py", "STEP = 'learning:early_check'\n"),
    ("src/domain/coaching/steps.py", "from src.domain.coaching_types.learning import vocabulary\n"),
    ("src/domain/coaching/steps.py", "import importlib\nM = importlib.import_module('src.domain.coaching_types.learning')\n"),
    ("src/domain/coaching_hooks.py", "ORIGIN = 'learning:sent_call'\n"),
    ("src/adapters/firestore_coaching_store.py", "KIND = 'learning:verdict'\n"),
    ("src/domain/coaching/steps.py", "KIND = 'toy:thing'\n"),
])
def test_each_type_certain_form_in_the_kernel_is_flagged(tmp_path, rel, text):
    extra = {rel: text, "src/domain/coaching_types/toy/__init__.py": ""}
    found = _check(tmp_path, extra)
    assert len(found) == 1 and found[0].startswith(f"  {rel}:")


@pytest.mark.parametrize("text", [
    "NAME = 'learning'\n",
    "from src.domain.project_catalogue_texts import LEARNING_TOOL\n",
    "from src.domain import fact_domains\nD = fact_domains.LEARNING\n",
    "NOTE = 'the learning module'\n",
    "KIND = 'xlearning:sample'\n",
    "from src.domain.project_template import ProjectType\nT = ProjectType.GOAL\n",
    "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from src.domain.coaching_types.learning import vocabulary\n",
])
def test_bare_words_and_other_names_are_not_flagged(tmp_path, text):
    assert _check(tmp_path, {"src/domain/coaching/merge.py": text}) == []


def test_files_outside_the_kernel_are_out_of_scope(tmp_path):
    found = _check(tmp_path, {
        "src/domain/project_registry.py": "from src.domain.project_template import ProjectType\n"
                                          "T = ProjectType.LEARNING\nK = 'learning:sample'\n",
        "src/composition/coaching_setup.py": "from src.domain.coaching_types.learning import vocabulary\n",
    })
    assert found == []


def test_package_ids_come_from_type_folders_and_coaching_templates(tmp_path):
    root = _tree(tmp_path, {
        "src/services/coaching_types/toy/__init__.py": "",
        f"{TEMPLATES}/fitness/template.yaml": "type: fitness\ncoaching: true\n",
        f"{TEMPLATES}/goal/template.yaml": "type: goal\n",
    })
    assert type_package_ids(root) == {"learning", "toy", "fitness"}
