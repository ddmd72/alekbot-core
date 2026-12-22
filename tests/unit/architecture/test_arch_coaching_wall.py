"""The coaching import wall (COACHING_PLATFORM_RFC §7.1, rules 1 to 7).

1. The kernel never imports `coaching_types` or a module on the Learning list.
2. A type package imports from the kernel only `src.domain.coaching.api`, and never another type package (the gap
   REQ-ARCH-22 leaves: it compares only the first segment after `services/`).
3. (P8, with nothing allowed: no allowlist exists.) No file outside `src/composition/`, its own type's folders
   (`src/*/coaching_types/<own type>/`) and `tests/` imports a type package or a module on the Learning list. Scanned:
   `src/`, the root entry points and `scripts/` (the rule names every file outside those three places).
4. Inside `src/services/coaching/`, one direction: the engine modules never import the write or sitting service, the
   write service never imports an engine module, and the store is reached only through the port (no adapter, no
   Google client). The rest of rule 4 ("`settle` and the inbound contact are the only writes the reader's callers run
   before it") is an order of calls at run time, not an import, and is left to the engine's behavioural tests (P13).
5. Every kernel name a type package imports is in `api.py`'s `__all__`; `api.py` imports nothing outside the kernel.
6. Outside `src/composition/`, the kernel, the types and `tests/`, a file imports from the kernel only
   `src.domain.coaching_hooks`. Scanned: `src/` and the root entry points (the host); `scripts/` are tools, not host.
7. One plug-in import. A computed import is invisible to the walk, so outside `src/composition/` and the types the host
   holds exactly one `importlib.import_module` / `__import__` whose argument is not a literal: the template loader's
   `importlib.import_module(f"src.domain.coaching_types.{code}.ledger_rules")` (the loader's own tests pin that `code`
   is a bare package name that is a folder under `src/domain/coaching_types/`); and every type's `ledger_rules` module
   imports only stdlib and `src.domain.project_template`, so a type plugs its ledger format in by data and the host
   still depends on no type's code.

Where the kernel and the types live, and the Learning list: `tests/support/coaching_wall.py`. Imports are read with the
shared collector (`tests/support/arch_imports.py`): `TYPE_CHECKING` imports are excluded, as REQ-ARCH excludes them;
in the coaching files (`src/*/coaching*` and the kernel's single files) a literal `importlib.import_module` /
`__import__` counts as an import. The rules hold vacuously until their paths exist, so the checkers' own tests below run
each rule on a small synthetic tree and prove it fails when broken.
"""
import ast
import sys
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Set, Tuple

import pytest

from tests.support.arch_imports import ImportRef, is_module, py_files, resolve_module, runtime_imports
from tests.support.coaching_wall import (
    API_FILE,
    API_MODULE,
    DYNAMIC_SCAN,
    HOOKS_MODULE,
    LEARNING_MODULES,
    is_coaching_types_module,
    is_kernel_file,
    is_kernel_module,
    is_learning_module,
    type_package_of_file,
    type_package_of_module,
)

ROOT = Path(__file__).resolve().parents[3]

ENGINE = ("engine_reader", "day_tick_task", "day_task", "reminder_gate")
WRITERS = ("write_service", "sitting_service")
SERVICES_KERNEL = "src/services/coaching/"


# ----------------------------------------------------------------------------- the checkers

def _host_files(root: Path) -> List[str]:
    """Every file of `src/` and the root entry points (`*.py` directly in the root)."""
    return py_files(root, "src") + sorted(p.name for p in root.glob("*.py"))


def _imports(root: Path, rel: str) -> List[ImportRef]:
    return runtime_imports(root, rel, dynamic=bool(DYNAMIC_SCAN.match(rel)) or is_kernel_file(rel)
                           or type_package_of_file(rel) is not None)


def _under(module: str, prefix: str) -> bool:
    return module == prefix or module.startswith(prefix + ".")


def _say(ref: ImportRef, what: str) -> str:
    how = "loads" if ref.dynamic else "imports"
    return f"  {ref.file}:{ref.lineno} {how} {ref.module} ({what})"


def rule1(root: Path) -> List[str]:
    found = []
    for rel in py_files(root, "src"):
        if not is_kernel_file(rel):
            continue
        for ref in _imports(root, rel):
            if is_coaching_types_module(ref.module):
                found.append(_say(ref, "a type package"))
            elif is_learning_module(ref.module):
                found.append(_say(ref, "a module on the Learning list"))
    return found


def rule2(root: Path) -> List[str]:
    found = []
    for rel in py_files(root, "src"):
        own = type_package_of_file(rel)
        if own is None:
            continue
        for ref in _imports(root, rel):
            other = type_package_of_module(ref.module)
            if is_kernel_module(ref.module) and not _under(ref.module, API_MODULE):
                found.append(_say(ref, f"a type reaches the kernel only through {API_MODULE}"))
            elif other is not None and other != own:
                found.append(_say(ref, f"type package {own!r} imports type package {other!r}"))
    return found


def rule3(root: Path) -> List[str]:
    found = []
    for rel in _host_files(root) + py_files(root, "scripts"):
        if rel.startswith("src/composition/"):
            continue
        own = type_package_of_file(rel)
        for ref in _imports(root, rel):
            other = type_package_of_module(ref.module) if is_coaching_types_module(ref.module) else None
            if is_coaching_types_module(ref.module) and (own is None or other != own):
                found.append(_say(ref, "a type package is imported only by composition and its own folders"))
            elif is_learning_module(ref.module):
                found.append(_say(ref, "a module on the Learning list is imported only by composition"))
    return found


def rule4(root: Path) -> List[str]:
    found = []
    for rel in py_files(root, SERVICES_KERNEL):
        name = rel[len(SERVICES_KERNEL):-3]
        banned: tuple = ()
        if name in ENGINE:
            banned = WRITERS
        elif name == "write_service":
            banned = ENGINE
        for ref in _imports(root, rel):
            for other in banned:
                if _under(ref.module, f"src.services.coaching.{other}"):
                    found.append(_say(ref, f"{name} never imports {other}"))
            if _under(ref.module, "src.adapters") or _under(ref.module, "google.cloud"):
                found.append(_say(ref, "the store is reached only through the port"))
    return found


def api_all(root: Path) -> Optional[Set[str]]:
    """`__all__` of `api.py` when it is a literal list or tuple of strings; None when absent or not literal."""
    names: Optional[Set[str]] = None
    for node in ast.parse((root / API_FILE).read_text(), filename=API_FILE).body:
        targets = node.targets if isinstance(node, ast.Assign) else [getattr(node, "target", None)]
        if not any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets):
            continue
        value = getattr(node, "value", None)
        if not isinstance(value, (ast.List, ast.Tuple)) or not all(
                isinstance(e, ast.Constant) and isinstance(e.value, str) for e in value.elts):
            return None
        literal = {e.value for e in value.elts}
        names = (names or set()) | literal if isinstance(node, ast.AugAssign) else literal
    return names


def api_names_used(root: Path, rel: str) -> Dict[str, int]:
    """The api names one file imports (`from …api import X`) or reads off the api module (`api.X`), with a line."""
    used: Dict[str, int] = {}
    module_exprs: Set[str] = set()
    for ref in runtime_imports(root, rel):
        if ref.module == API_MODULE:
            for name in ref.names:
                if name != "*":
                    used.setdefault(name, ref.lineno)
    tree = ast.parse((root / rel).read_text(), filename=rel)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            module_exprs.update(a.asname or a.name for a in node.names if a.name == API_MODULE)
        elif isinstance(node, ast.ImportFrom):
            base = resolve_module(rel, node.module or "", node.level or 0)
            module_exprs.update(a.asname or a.name for a in node.names if f"{base}.{a.name}" == API_MODULE)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and ast.unparse(node.value) in module_exprs:
            used.setdefault(node.attr, node.lineno)
    return used


def rule5(root: Path) -> List[str]:
    found = []
    type_files = [rel for rel in py_files(root, "src") if type_package_of_file(rel) is not None]
    users = {rel: api_names_used(root, rel) for rel in type_files}
    if not (root / API_FILE).is_file():
        return [f"  {rel}: imports {API_MODULE}, which does not exist" for rel, used in users.items()
                if used or any(ref.module == API_MODULE for ref in runtime_imports(root, rel))]
    exported = api_all(root)
    if exported is None:
        return [f"  {API_FILE}: `__all__` must be a literal list of names (the types' only door to the kernel)"]
    for rel, used in users.items():
        for name, line in sorted(used.items()):
            if name not in exported:
                found.append(f"  {rel}:{line} uses {API_MODULE}.{name}, which is not in __all__")
    for ref in _imports(root, API_FILE):
        if ref.module != "__future__" and not is_kernel_module(ref.module):
            found.append(_say(ref, "api.py imports nothing outside the kernel"))
    return found


def rule6(root: Path) -> List[str]:
    found = []
    for rel in _host_files(root):
        if rel.startswith("src/composition/") or is_kernel_file(rel) or type_package_of_file(rel) is not None:
            continue
        for ref in _imports(root, rel):
            if is_kernel_module(ref.module) and ref.module != HOOKS_MODULE:
                found.append(_say(ref, f"a host file imports from the kernel only {HOOKS_MODULE}"))
    return found


# Rule 7: the host's one computed import, and what a type's ledger rules may import.
PLUG_IN_FILE = "src/adapters/filesystem_project_template_loader.py"
PLUG_IN_CALL = 'importlib.import_module(f"src.domain.coaching_types.{code}.ledger_rules")'
RULES_FILE_NAME = "ledger_rules.py"
RULES_MAY_IMPORT = "src.domain.project_template"


def _import_call_argument(node: ast.Call) -> Optional[ast.expr]:
    """The module-name argument of an `import_module(...)` (any receiver) or `__import__(...)` call; None otherwise."""
    func = node.func
    name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
    if name not in ("import_module", "__import__"):
        return None
    if node.args:
        return node.args[0]
    return next((k.value for k in node.keywords if k.arg == "name"), None)


def computed_imports(root: Path, rel: str) -> Iterator[Tuple[ast.Call, ast.expr]]:
    """Every import call of one file whose module name is not a string literal."""
    for node in ast.walk(ast.parse((root / rel).read_text(), filename=rel)):
        if isinstance(node, ast.Call):
            arg = _import_call_argument(node)
            if arg is not None and not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)):
                yield node, arg


def _is_plug_in(rel: str, call: ast.Call) -> bool:
    return rel == PLUG_IN_FILE and ast.dump(call) == ast.dump(ast.parse(PLUG_IN_CALL, mode="eval").body)


def rule7(root: Path) -> List[str]:
    found = []
    for rel in _host_files(root):
        if rel.startswith("src/composition/") or type_package_of_file(rel) is not None:
            continue
        for call, arg in computed_imports(root, rel):
            if not _is_plug_in(rel, call):
                found.append(f"  {rel}:{call.lineno} imports a computed name ({ast.unparse(arg)}); the host's one "
                             f"computed import is {PLUG_IN_CALL} in {PLUG_IN_FILE}")
    for rel in py_files(root, "src/domain/coaching_types"):
        if Path(rel).name != RULES_FILE_NAME:
            continue
        for ref in runtime_imports(root, rel, dynamic=True):
            if ref.module != RULES_MAY_IMPORT and ref.module.split(".")[0] not in sys.stdlib_module_names:
                found.append(_say(ref, f"a ledger_rules module imports only stdlib and {RULES_MAY_IMPORT}"))
        for call, arg in computed_imports(root, rel):
            found.append(f"  {rel}:{call.lineno} imports a computed name ({ast.unparse(arg)}); a ledger_rules "
                         "module imports only stdlib and " + RULES_MAY_IMPORT)
    return found


RULES = {"rule 1": rule1, "rule 2": rule2, "rule 3": rule3, "rule 4": rule4, "rule 5": rule5, "rule 6": rule6,
         "rule 7": rule7}


# ----------------------------------------------------------------------------- the checks on the tree

@lru_cache(maxsize=None)
def _repo(rule: str) -> tuple:
    return tuple(RULES[rule](ROOT))


@pytest.mark.slow
@pytest.mark.parametrize("rule", sorted(RULES))
def test_the_coaching_wall_holds(rule):
    found = _repo(rule)
    assert not found, (f"coaching wall {rule} (COACHING_PLATFORM_RFC §7.1) is broken; fix the import, never this "
                       "test:\n" + "\n".join(found))


def test_learning_list_names_existing_modules():
    gone = [m for m in LEARNING_MODULES if not is_module(ROOT, m)]
    assert not gone, (
        "modules on the Learning list (tests/support/coaching_wall.py) no longer exist; the PR that deleted or moved "
        "them deletes their lines there (a module moved under src/*/coaching_types/ is covered by the ban on "
        "coaching_types):\n" + "\n".join(f"  {m}" for m in gone))


def test_learning_list_matches_the_rfc_measurement():
    domain = [m for m in LEARNING_MODULES if m.startswith("src.domain.")]
    services = [m for m in LEARNING_MODULES if m.startswith("src.services.")]
    assert len(set(LEARNING_MODULES)) == len(LEARNING_MODULES) == len(domain) + len(services)
    # RFC §6.1 at 0483c37: 39 modules, 30 domain and 9 services. P5a-P7 shrink the list; it never grows.
    assert len(domain) <= 30 and len(services) <= 9


# ----------------------------------------------------------------------------- the checkers' own tests

def _tree(root: Path, files: Dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


# A small invented layout: the kernel, three type packages (Learning's with one module), one host file.
BASE = {
    "src/__init__.py": "",
    "src/domain/__init__.py": "",
    "src/domain/coaching_types/learning/word_schedule.py": "STEP_DAYS = (1, 4)\n",
    "src/domain/coaching/__init__.py": "",
    "src/domain/coaching/records.py": "class Record: ...\n",
    "src/domain/coaching/api.py": "from .records import Record\n\n__all__ = [\"Record\"]\n",
    "src/domain/coaching_hooks.py": "class RunStart: ...\n",
    "src/domain/coaching_types/__init__.py": "",
    "src/domain/coaching_types/toy/__init__.py": "",
    "src/domain/coaching_types/toy/vocabulary.py": "from src.domain.coaching.api import Record\n",
    "src/domain/coaching_types/other/__init__.py": "",
    "src/domain/coaching_types/other/vocabulary.py": "",
    "src/services/__init__.py": "",
    "src/services/coaching/__init__.py": "",
    "src/services/coaching/write_service.py": "from src.domain.coaching import records\n",
    "src/services/coaching/sitting_service.py": "",
    "src/services/coaching/contact_service.py": "",
    "src/services/coaching/engine_reader.py": "from . import contact_service\n",
    "src/services/project_command_service.py": "from src.domain.coaching_hooks import RunStart\n",
    "src/composition/coaching_setup.py": "from src.domain.coaching_types.toy import vocabulary\n"
                                         "from src.services.coaching import write_service\n",
}


def _with(tmp_path: Path, extra: Dict[str, str]) -> Path:
    return _tree(tmp_path, {**BASE, **extra})


@pytest.mark.parametrize("rule", sorted(RULES))
def test_a_clean_synthetic_tree_passes_every_rule(tmp_path, rule):
    assert RULES[rule](_tree(tmp_path, BASE)) == []


@pytest.mark.parametrize("rel,text", [
    ("src/domain/coaching/merge.py", "from src.domain.coaching_types.learning import word_schedule\n"),
    ("src/domain/coaching/merge.py", "from src.domain.coaching_types.learning.word_schedule import STEP_DAYS\n"),
    ("src/domain/coaching/merge.py", "from src.domain.coaching_types.toy import vocabulary\n"),
    ("src/domain/coaching/merge.py", "import src.domain.coaching_types\n"),
    ("src/domain/coaching/merge.py", "def f():\n    from src.domain.coaching_types.learning import word_schedule\n"),
    ("src/domain/coaching/merge.py",
     "import importlib\nM = importlib.import_module('src.domain.coaching_types.learning.word_schedule')\n"),
    ("src/domain/coaching/merge.py", "M = __import__('src.domain.coaching_types.toy')\n"),
    ("src/services/coaching/day_task.py",
     "from src.services.coaching_types.learning.tutor_call_service import TutorCallService\n"),
    ("src/infrastructure/coaching/coaching_tool.py",
     "from src.domain.coaching_types.learning.course_map import CourseMap\n"),
    ("src/ports/coaching_store_port.py",
     "from src.domain.coaching_types.learning.learning_silence import QUIET_DAYS\n"),
    ("src/adapters/firestore_coaching_store.py", "from src.domain.coaching_types.toy import vocabulary\n"),
    ("src/domain/coaching_hooks.py", "from src.domain.coaching_types.learning import word_schedule\n"),
    ("src/agents/coaching_plan_checker_agent.py", "from src.domain.coaching_types.toy import vocabulary\n"),
])
def test_rule1_fails_when_the_kernel_imports_a_type_or_learning(tmp_path, rel, text):
    found = rule1(_with(tmp_path, {rel: text}))
    assert len(found) == 1 and found[0].startswith(f"  {rel}:")


def test_rule1_skips_type_checking_imports_and_reads_their_else(tmp_path):
    guarded = ("from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n"
               "    from src.domain.coaching_types.learning import word_schedule\n")
    assert rule1(_with(tmp_path, {"src/domain/coaching/merge.py": guarded})) == []
    with_else = guarded + "else:\n    from src.domain.coaching_types.toy import vocabulary\n"
    assert len(rule1(_with(tmp_path, {"src/domain/coaching/merge.py": with_else}))) == 1


def test_rule1_ignores_files_outside_the_kernel(tmp_path):
    root = _with(tmp_path, {
        "src/domain/coaching_extra.py": "from src.domain.coaching_types.learning import word_schedule\n",
        "src/services/coaching_types/toy/words.py": "from src.domain.coaching_types.learning import word_schedule\n"})
    assert rule1(root) == []


# Rule 1's Learning-list branch, through a module on a synthetic list (P7 emptied the real one, the RFC keeps the list in
# rules 1 and 3), by every import form and kernel place the moved domain modules exercised it through before P6. The
# reason is asserted, so each case hits that branch.
LISTED = {"src/services/tutor_call_service.py": "class TutorCallService: ...\n"}
ON_THE_LIST = "(a module on the Learning list)"


@pytest.fixture
def listed(monkeypatch):
    import tests.support.coaching_wall as wall
    monkeypatch.setattr(wall, "LEARNING_MODULES", ("src.services.lesson_call_item_type",
                                                   "src.services.tutor_binding_service",
                                                   "src.services.tutor_call_service"))


@pytest.mark.parametrize("rel,text", [
    ("src/domain/coaching/merge.py", "from src.services import tutor_call_service\n"),
    ("src/domain/coaching/merge.py", "from src.services.tutor_call_service import TutorCallService\n"),
    ("src/domain/coaching/merge.py", "def f():\n    from src.services import tutor_call_service\n"),
    ("src/domain/coaching/merge.py",
     "import importlib\nM = importlib.import_module('src.services.tutor_call_service')\n"),
    ("src/infrastructure/coaching/coaching_tool.py", "from src.services.tutor_binding_service import TutorBinder\n"),
    ("src/ports/coaching_store_port.py", "from src.services.lesson_call_item_type import LessonCallItem\n"),
    ("src/domain/coaching_hooks.py", "from src.services import tutor_call_service\n"),
])
def test_rule1_fails_when_the_kernel_imports_a_module_on_the_learning_list(tmp_path, listed, rel, text):
    found = rule1(_with(tmp_path, {**LISTED, rel: text}))
    assert len(found) == 1 and found[0].startswith(f"  {rel}:") and found[0].endswith(ON_THE_LIST)


def test_rule1_skips_a_type_checking_import_of_the_learning_list_and_reads_its_else(tmp_path, listed):
    guarded = "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from src.services import tutor_call_service\n"
    assert rule1(_with(tmp_path, {**LISTED, "src/domain/coaching/merge.py": guarded})) == []
    with_else = guarded + "else:\n    from src.services.tutor_binding_service import TutorBinder\n"
    found = rule1(_with(tmp_path, {**LISTED, "src/domain/coaching/merge.py": with_else}))
    assert len(found) == 1 and found[0].endswith(ON_THE_LIST)


def test_rule1_ignores_learning_list_imports_outside_the_kernel(tmp_path, listed):
    root = _with(tmp_path, {**LISTED,
                            "src/domain/coaching_extra.py": "from src.services import tutor_call_service\n",
                            "src/services/coaching_types/toy/words.py":
                                "from src.services import tutor_call_service\n"})
    assert rule1(root) == []


@pytest.mark.parametrize("rel,text,why", [
    ("src/domain/coaching_types/toy/steps.py", "from src.domain.coaching.records import Record\n", "kernel"),
    ("src/domain/coaching_types/toy/steps.py", "from src.domain.coaching import records\n", "kernel"),
    ("src/domain/coaching_types/toy/steps.py", "import src.domain.coaching\n", "kernel"),
    ("src/domain/coaching_types/toy/steps.py", "from src.domain.coaching_hooks import RunStart\n", "kernel"),
    ("src/services/coaching_types/toy/svc.py", "from src.services.coaching import write_service\n", "kernel"),
    ("src/services/coaching_types/toy/svc.py", "from src.ports.coaching_store_port import CoachingStorePort\n",
     "kernel"),
    ("src/infrastructure/coaching_types/toy/tools.py", "from src.domain.coaching_types.other import vocabulary\n",
     "other"),
    ("src/services/coaching_types/toy/svc.py", "import src.services.coaching_types.other.x\n", "other"),
    ("src/domain/coaching_types/toy/steps.py", "import importlib\nimportlib.import_module('src.domain.coaching.records')\n",
     "kernel"),
])
def test_rule2_fails_when_a_type_reaches_past_the_api_or_into_another_type(tmp_path, rel, text, why):
    found = rule2(_with(tmp_path, {rel: text}))
    assert len(found) == 1 and found[0].startswith(f"  {rel}:")
    assert ("only through" in found[0]) == (why == "kernel")


def test_rule2_lets_a_type_import_the_api_and_its_own_folders_across_layers(tmp_path):
    root = _with(tmp_path, {
        "src/services/coaching_types/toy/svc.py": ("from src.domain.coaching import api\n"
                                                   "from src.domain.coaching_types.toy import vocabulary\n"
                                                   "from src.domain.coaching.api import Record\n"),
        "src/infrastructure/coaching_types/toy/tools.py": "from src.services.coaching_types.toy import svc\n",
    })
    assert rule2(root) == []


@pytest.mark.parametrize("rel,text", [
    ("src/services/project_command_service.py", "from src.domain.coaching_types.toy import vocabulary\n"),
    ("src/agents/core/smart_response_agent.py", "from src.domain.coaching_types.toy.vocabulary import Word\n"),
    ("src/services/workspace_service.py", "import src.domain.coaching_types\n"),
    ("src/infrastructure/playbook_pilot.py", "def f():\n    from src.domain.coaching_types.toy import vocabulary\n"),
    ("src/infrastructure/coaching/coaching_tool.py",   # a literal load counts in a coaching file (§7.1)
     "import importlib\nM = importlib.import_module('src.domain.coaching_types.toy.vocabulary')\n"),
    ("src/services/coaching_types/toy/svc.py", "from src.domain.coaching_types.other import vocabulary\n"),
    ("src/domain/coaching_types/toy/steps.py", "from src.domain.coaching_types import other\n"),
    ("main.py", "from src.services.coaching_types.toy.svc import Svc\n"),
    ("scripts/rehearsal.py", "from src.domain.coaching_types.toy import vocabulary\n"),
])
def test_rule3_fails_when_a_file_outside_composition_and_the_types_own_folders_imports_a_type(tmp_path, rel, text):
    found = rule3(_with(tmp_path, {rel: text}))
    assert len(found) == 1 and found[0].startswith(f"  {rel}:")


def test_rule3_lets_composition_a_types_own_folders_tests_and_type_checking_imports_through(tmp_path):
    guarded = ("from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n"
               "    from src.domain.coaching_types.toy import vocabulary\n")
    root = _with(tmp_path, {
        "src/composition/coaching_setup.py": "from src.services.coaching_types.toy.svc import Svc\n",
        "src/services/coaching_types/toy/svc.py": "from src.domain.coaching_types.toy import vocabulary\n",
        "src/infrastructure/coaching_types/toy/tools.py": "from src.services.coaching_types.toy import svc\n",
        "tests/unit/coaching_types/toy/test_svc.py": "from src.services.coaching_types.toy.svc import Svc\n",
        "src/services/project_command_service.py": guarded,
    })
    assert rule3(root) == []


def test_rule3_fails_on_a_module_on_the_learning_list_outside_composition(tmp_path, listed):
    found = rule3(_with(tmp_path / "host", {**LISTED, "src/agents/core/smart_response_agent.py":
                                            "from src.services.tutor_call_service import TutorCallService\n"}))
    assert len(found) == 1 and found[0].endswith("(a module on the Learning list is imported only by composition)")
    wired = {**LISTED, "src/composition/tutor_call_setup.py":
             "from src.services.tutor_call_service import TutorCallService\n"}
    assert rule3(_with(tmp_path / "composition", wired)) == []


@pytest.mark.parametrize("rel,text", [
    ("src/services/coaching/engine_reader.py", "from src.services.coaching import write_service\n"),
    ("src/services/coaching/day_tick_task.py", "from src.services.coaching.sitting_service import X\n"),
    ("src/services/coaching/day_task.py", "from . import sitting_service\n"),
    ("src/services/coaching/reminder_gate.py", "def f():\n    from .write_service import W\n"),
    ("src/services/coaching/write_service.py", "from src.services.coaching import engine_reader\n"),
    ("src/services/coaching/write_service.py", "from .day_task import DayTask\n"),
    ("src/services/coaching/root_service.py", "from src.adapters.firestore_coaching_store import Store\n"),
    ("src/services/coaching/contact_service.py", "from google.cloud import firestore\n"),
])
def test_rule4_fails_on_a_wrong_direction_inside_the_kernel_services(tmp_path, rel, text):
    found = rule4(_with(tmp_path, {rel: text}))
    assert len(found) == 1 and found[0].startswith(f"  {rel}:")


def test_rule4_lets_the_engine_read_through_the_port_and_the_contact_service(tmp_path):
    root = _with(tmp_path, {
        "src/ports/coaching_store_port.py": "class CoachingStorePort: ...\n",
        "src/services/coaching/day_task.py": ("from src.ports.coaching_store_port import CoachingStorePort\n"
                                              "from . import contact_service, engine_reader\n"),
        "src/services/coaching/sitting_service.py": "from . import write_service\n",
    })
    assert rule4(root) == []


@pytest.mark.parametrize("extra", [
    {"src/domain/coaching_types/toy/steps.py": "from src.domain.coaching.api import Hidden\n"},
    {"src/domain/coaching_types/toy/steps.py": "from src.domain.coaching import api\n\nX = api.Hidden\n"},
    {"src/domain/coaching_types/toy/steps.py": "from src.domain.coaching import api as k\n\nX = k.Hidden\n"},
    {"src/domain/coaching_types/toy/steps.py": "import src.domain.coaching.api\n\nX = src.domain.coaching.api.Hidden\n"},
    {"src/domain/coaching/api.py": ("from .records import Record\n"
                                    "from src.domain.coaching_types.learning.word_schedule import STEP_DAYS\n\n"
                                    "__all__ = [\"Record\", \"STEP_DAYS\"]\n")},
    {"src/domain/coaching/api.py": "from .records import Record\n"},
    {"src/domain/coaching/api.py": "from .records import Record\n\n__all__ = sorted([\"Record\"])\n"},
])
def test_rule5_fails_on_a_name_outside_all_or_an_api_import_outside_the_kernel(tmp_path, extra):
    assert len(rule5(_with(tmp_path, extra))) == 1


def test_rule5_fails_when_a_type_imports_an_api_that_does_not_exist(tmp_path):
    root = _with(tmp_path, {})
    (root / API_FILE).unlink()
    assert len(rule5(root)) == 1


def test_rule5_accepts_listed_names_by_any_import_form(tmp_path):
    root = _with(tmp_path, {
        "src/domain/coaching/api.py": ("from __future__ import annotations\nfrom .records import Record\n"
                                       "__all__ = [\"Record\"]\n__all__ += [\"Other\"]\nOther = Record\n"),
        "src/domain/coaching_types/toy/steps.py": ("from src.domain.coaching import api\n"
                                                   "from src.domain.coaching.api import *\n"
                                                   "from src.domain.coaching.api import Other\nX = api.Record\n"),
    })
    assert rule5(root) == []


@pytest.mark.parametrize("rel,text", [
    ("src/services/project_command_service.py", "from src.domain.coaching.records import Record\n"),
    ("src/services/project_command_service.py", "from src.domain import coaching\n"),
    ("src/agents/core/smart_response_agent.py", "from src.services.coaching import write_service\n"),
    ("src/web/main_service_routes.py", "from src.infrastructure.coaching.client_root import ClientRoot\n"),
    ("main.py", "from src.ports.coaching_store_port import CoachingStorePort\n"),
])
def test_rule6_fails_when_a_host_file_imports_past_the_hooks(tmp_path, rel, text):
    found = rule6(_with(tmp_path, {rel: text}))
    assert len(found) == 1 and found[0].startswith(f"  {rel}:")


def test_rule6_lets_composition_the_kernel_the_types_and_tests_import_the_kernel(tmp_path):
    root = _with(tmp_path, {
        "src/composition/coaching_setup.py": "from src.services.coaching import write_service\n",
        "src/domain/coaching/merge.py": "from .records import Record\n",
        "tests/unit/coaching/test_merge.py": "from src.domain.coaching.records import Record\n",
        "scripts/coaching_rehearsal.py": "from src.services.coaching import write_service\n",
    })
    assert rule6(root) == []


def test_the_template_loader_holds_the_hosts_one_plug_in_import():
    # Rule 7 lets the loader's call through; this pins that it is there, once, in that shape.
    plug_ins = [call for call, _ in computed_imports(ROOT, PLUG_IN_FILE) if _is_plug_in(PLUG_IN_FILE, call)]
    assert len(plug_ins) == 1


PLUG_IN_LOADER = ("import importlib\n\n\ndef rules_of(code):\n"
                  "    return importlib.import_module(f\"src.domain.coaching_types.{code}.ledger_rules\")\n")
TOY_RULES = ("from __future__ import annotations\nfrom datetime import date\n"
             "from ...project_template import FieldKind\nfrom src.domain import project_template\n")


@pytest.mark.parametrize("rel,text", [
    ("src/services/project_command_service.py", "import importlib\nM = importlib.import_module(NAME)\n"),
    ("src/services/project_command_service.py", "from importlib import import_module\nM = import_module(f'src.{x}')\n"),
    ("src/agents/core/smart_response_agent.py", "M = __import__('src.' + name)\n"),
    ("src/infrastructure/tools.py", "import importlib as il\nM = il.import_module(name=NAME)\n"),
    ("main.py", "import importlib\nM = importlib.import_module(NAME)\n"),
    (PLUG_IN_FILE, PLUG_IN_LOADER.replace(".ledger_rules", ".views")),
    (PLUG_IN_FILE, PLUG_IN_LOADER + "M = importlib.import_module(NAME)\n"),
    ("src/adapters/other_loader.py", PLUG_IN_LOADER),
    ("src/domain/coaching_types/toy/ledger_rules.py",
     TOY_RULES + "from src.domain.coaching_types.learning import word_schedule\n"),
    ("src/domain/coaching_types/toy/ledger_rules.py", TOY_RULES + "import yaml\n"),
    ("src/domain/coaching_types/toy/ledger_rules.py", TOY_RULES + "from src.domain.coaching.api import Record\n"),
    ("src/domain/coaching_types/toy/ledger_rules.py", TOY_RULES + "import importlib\nM = importlib.import_module(N)\n"),
])
def test_rule7_fails_on_a_second_computed_import_or_a_rules_module_that_imports_more(tmp_path, rel, text):
    root = _with(tmp_path, {PLUG_IN_FILE: PLUG_IN_LOADER, "src/domain/coaching_types/toy/ledger_rules.py": TOY_RULES,
                            "src/domain/project_template.py": ""})
    assert rule7(root) == []
    found = rule7(_tree(root, {rel: text}))
    assert len(found) == 1 and found[0].startswith(f"  {rel}:")


def test_rule7_lets_composition_the_types_tests_and_literal_imports_compute_or_name_modules(tmp_path):
    computed = "import importlib\nM = importlib.import_module(NAME)\n"
    root = _with(tmp_path, {
        PLUG_IN_FILE: PLUG_IN_LOADER,
        "src/composition/coaching_setup.py": computed,
        "src/domain/coaching_types/toy/steps.py": computed,
        "src/services/coaching_types/toy/svc.py": computed,
        "tests/unit/test_loader.py": computed,
        "scripts/rehearsal.py": computed,
        "src/services/project_command_service.py": "import importlib\nM = importlib.import_module('src.domain.x')\n",
        "src/domain/coaching_types/toy/ledger_rules.py": TOY_RULES,
        "src/domain/project_template.py": "",
    })
    assert rule7(root) == []
