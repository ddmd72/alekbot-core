"""The AST import collector and resolver shared by the import-rule tests.

The first five functions moved here unchanged from `tests/unit/test_req_arch_01_hexagonal_isolation.py` so that
REQ-ARCH, the coaching wall and the import-cycle test (COACHING_PLATFORM_RFC §7.1, §7.3) read imports through one
resolver; they take paths as given (relative to the working directory, as the REQ-ARCH tests pass them). The ones
below them work from a root and resolve submodules. Nothing is imported: every file is parsed with `ast`.
"""
import ast
import os
from pathlib import Path
from typing import List, NamedTuple, Optional, Tuple


def iter_py_files(path: str):
    for root, _, files in os.walk(path):
        for file in files:
            if file.endswith(".py"):
                yield os.path.join(root, file)


def parse_file(file_path: str) -> ast.Module:
    with open(file_path, "r") as f:
        return ast.parse(f.read(), filename=file_path)


def resolve_module(file_path: str, module: str, level: int) -> str:
    """Resolve a relative import to an absolute dotted module path.

    Handles both absolute (level=0) and relative (level>0) imports so that
    all import-rule checks work correctly regardless of import style.
    """
    if level == 0:
        return module
    parts = file_path.replace(os.sep, "/").split("/")
    pkg = parts[:-1]  # drop filename, keep directory components
    for _ in range(level - 1):
        if pkg:
            pkg.pop()
    base = ".".join(pkg)
    return f"{base}.{module}" if module else base


def is_type_checking_guard(node: ast.If) -> bool:
    """Return True if the node is an ``if TYPE_CHECKING:`` block."""
    test = node.test
    if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
        return True
    if (
        isinstance(test, ast.Attribute)
        and test.attr == "TYPE_CHECKING"
        and isinstance(test.value, ast.Name)
        and test.value.id == "typing"
    ):
        return True
    return False


def collect_imports(layer_path: str) -> list[tuple[str, str, int]]:
    """Return (file_path, resolved_module, lineno) for every runtime ImportFrom in a layer.

    Relative imports are resolved to their absolute dotted path so that all
    downstream checks work uniformly regardless of import style.

    Imports inside ``if TYPE_CHECKING:`` blocks are **excluded** — they are
    type-only and do not create runtime dependencies.
    """
    results = []
    for fp in iter_py_files(layer_path):
        tree = parse_file(fp)
        # Collect line numbers that belong to TYPE_CHECKING guard bodies
        tc_lines: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.If) and is_type_checking_guard(node):
                for child in ast.walk(node):
                    if hasattr(child, "lineno"):
                        tc_lines.add(child.lineno)

        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.lineno in tc_lines:
                    continue
                resolved = resolve_module(fp, node.module, node.level or 0)
                results.append((fp, resolved, node.lineno))
            elif isinstance(node, ast.Import):
                if node.lineno in tc_lines:
                    continue
                for alias in node.names:
                    results.append((fp, alias.name, node.lineno))
    return results


# ----------------------------------------------------------------------------- module-level resolution
# Added for the coaching wall and the import-cycle test (COACHING_PLATFORM_RFC §7.1, §7.3). The functions above stay
# as REQ-ARCH uses them; the ones below work from a root (the repository, or a synthetic tree in a test of a checker)
# and resolve `from package import name` to the submodule when `name` is one, so `from src.domain import x` is an
# import of `src.domain.x`, not of `src.domain`.

class ImportRef(NamedTuple):
    """One runtime import: the file (root-relative POSIX path), the module it loads, its line, the names it binds from
    that module (empty when the import names the module itself), whether it is an `importlib.import_module` /
    `__import__` call with a literal, and whether it sits inside a function (a lazy import)."""
    file: str
    module: str
    lineno: int
    names: Tuple[str, ...]
    dynamic: bool
    lazy: bool


def py_files(root: Path, *subpaths: str) -> List[str]:
    """Root-relative POSIX paths of every `.py` file under each subpath (a subpath may be one file), sorted; a missing
    subpath gives nothing."""
    found = set()
    for sub in subpaths:
        path = root / sub
        if path.is_file() and path.suffix == ".py":
            found.add(path.relative_to(root).as_posix())
        elif path.is_dir():
            found.update(p.relative_to(root).as_posix() for p in path.rglob("*.py"))
    return sorted(found)


def module_of(rel: str) -> str:
    """`src/domain/x.py` -> `src.domain.x`; `src/domain/pkg/__init__.py` -> `src.domain.pkg`."""
    parts = rel[:-3].split("/")
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def is_module(root: Path, dotted: str) -> bool:
    """True when `dotted` names a module or a package that exists under `root`."""
    base = root.joinpath(*dotted.split("."))
    return base.with_suffix(".py").is_file() or (base / "__init__.py").is_file()


def _dynamic_literal(node: ast.Call) -> Optional[str]:
    """The literal module name of `importlib.import_module("x")`, `import_module("x")` or `__import__("x")`."""
    func = node.func
    named = (isinstance(func, ast.Attribute) and func.attr == "import_module"
             and isinstance(func.value, ast.Name) and func.value.id == "importlib")
    named = named or (isinstance(func, ast.Name) and func.id in ("import_module", "__import__"))
    if not named or not node.args:
        return None
    arg = node.args[0]
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and not arg.value.startswith("."):
        return arg.value
    return None


def runtime_imports(root: Path, rel: str, *, dynamic: bool = False) -> List[ImportRef]:
    """Every runtime import of one file. Imports in an `if TYPE_CHECKING:` body are excluded (its `else:` is
    runtime), as REQ-ARCH excludes them. With `dynamic`, literal `importlib.import_module` / `__import__` calls count
    as imports too."""
    tree = ast.parse((root / rel).read_text(), filename=rel)
    found: List[ImportRef] = []

    def from_import(node: ast.ImportFrom, lazy: bool) -> None:
        base = resolve_module(rel, node.module or "", node.level or 0)
        for alias in node.names:
            sub = f"{base}.{alias.name}"
            if alias.name != "*" and is_module(root, sub):
                found.append(ImportRef(rel, sub, node.lineno, (), False, lazy))
            else:
                found.append(ImportRef(rel, base, node.lineno, (alias.name,), False, lazy))

    def visit(node: ast.AST, lazy: bool) -> None:
        if isinstance(node, ast.If) and is_type_checking_guard(node):
            for child in node.orelse:
                visit(child, lazy)
            return
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.append(ImportRef(rel, alias.name, node.lineno, (), False, lazy))
        elif isinstance(node, ast.ImportFrom):
            from_import(node, lazy)
        elif dynamic and isinstance(node, ast.Call):
            literal = _dynamic_literal(node)
            if literal:
                found.append(ImportRef(rel, literal, node.lineno, (), True, lazy))
        inner = lazy or isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
        for child in ast.iter_child_nodes(node):
            visit(child, inner)

    visit(tree, False)
    return found
