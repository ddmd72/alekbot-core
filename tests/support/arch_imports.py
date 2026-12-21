"""The AST import collector and resolver shared by the import-rule tests.

Moved here unchanged from `tests/unit/test_req_arch_01_hexagonal_isolation.py` so that REQ-ARCH and the coaching
wall (`tests/unit/architecture/test_arch_coaching_wall.py`, COACHING_PLATFORM_RFC §7.1) read imports through one
resolver. Paths are taken as given (relative to the working directory, as the REQ-ARCH tests pass them); nothing is
imported, every file is parsed with `ast`.
"""
import ast
import os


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
