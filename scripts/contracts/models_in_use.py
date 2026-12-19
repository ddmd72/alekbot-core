"""Models in use: derive from the code every external provider and every model id the system uses.

The monthly provider contract review reads this list instead of a hand-written table (a hand table missed the Gemini
Decisions API ranker and five model env knobs). The script reads the source as text/AST and never imports `src`.

What is collected:
- model ids: string literals shaped like a provider's model id (`gemini-`, `models/gemini-`, `claude-`, `gpt-`,
  `o3`/`o4`, `grok-`, `text-embedding-`, `deep-research-`) in `src/adapters`, `src/composition`, `src/infrastructure`,
  `src/agents`, each with file:line. A bare prefix used for a prefix test (ends with `-`, or just the family word) is not a model.
- billing models: every model-shaped string literal anywhere in `src/domain/billing.py` (dict keys, constants such as
  `IMAGE_GENERATE_MODEL`, sets, tuple keys) counts as priced.
- family prefixes: a literal used only for a prefix test (an argument of `.startswith(`, a tuple/set/list that is a
  `startswith` argument or is iterated by a comprehension that calls it or tests `m in model_name`, or one assigned to a name with PREFIX or FAMIL
  in it) is listed under `family_prefixes`, never as a model or as unpriced.
- rollback targets: model values the Makefile levers set (`*_MODEL=...`, `OPENAI_TIER_OVERRIDES=...`) with
  `Makefile:line`; they count as used, so they never appear in `priced_unused`.
- env knobs: `os.getenv` / `os.environ.get` / `config.get` calls anywhere in `src` whose first argument contains
  `MODEL` or `TIER_OVERRIDES`, with the literal default when there is one.
- providers: model ids grouped by provider (the Decisions API ranker is its own provider), the adapter modules of each,
  and `external_services`: every other module of `src/adapters`, `src/composition` and `src/utils` with an
  `http(s)://` or `wss://` host literal or a third-party import (internal storage modules `firestore_*`, `in_memory_*`,
  `filesystem_*`, `gcs_*` are skipped). A few false positives are expected; a miss is not.
- out of reach: live service env values and per-user Firestore model pins (`src/domain/user.py`) are not in the code.
- cross-checks: `unpriced` (in code, not in billing) and `priced_unused` (in billing, nowhere in code: dead-row candidates).

Usage:
    python -m scripts.contracts.models_in_use [--root .] [--format json|md]

Exit 0; exit 2 when `src/domain/billing.py` or `src/adapters/` is missing under the root.
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable

MODEL_DIRS = ("src/adapters", "src/composition", "src/infrastructure", "src/agents")
SERVICE_DIRS = ("src/adapters", "src/composition", "src/utils")
BILLING = "src/domain/billing.py"
SKIP_MODULE_PREFIXES = ("firestore_", "in_memory_", "filesystem_", "gcs_")
# Third-party packages that are not an external service on their own.
NOT_A_SERVICE = {"pydantic", "typing_extensions", "yaml", "dateutil", "pytest", "attr", "attrs"}
IGNORED_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "example.com", "www.w3.org"}

_ID_BODY = r"(?:gemini-|claude-|gpt-|grok-|text-embedding-|deep-research-)[A-Za-z0-9._/-]*[A-Za-z0-9]"
_ID_RE = re.compile(rf"^(?:models/)?{_ID_BODY}$|^o[34](?:-[A-Za-z0-9._-]*[A-Za-z0-9])?$")
_LEVER_ID_RE = re.compile(rf"(?<![A-Za-z0-9_./-])(?:models/)?{_ID_BODY}")
_LEVER_LINE_RE = re.compile(r"\b[A-Z0-9_]*(?:MODEL|TIER_OVERRIDES)[A-Z0-9_]*=")
_HOST_RE = re.compile(r"(?:https?|wss)://([A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,}|localhost)(/[^\s\"']*)?")
# Imports that make no network call by themselves: crypto and regex libraries, logging and tracing wrappers (the
# exporters, `opentelemetry.exporter.*`, and `logfire` are kept).
NO_NETWORK_IMPORTS = ("cryptography", "re2", "google.cloud.logging", "opentelemetry.sdk", "opentelemetry.trace",
                      "opentelemetry.propagate", "opentelemetry.instrumentation")
_PREFIX_NAME_RE = re.compile(r"PREFIX|FAMIL")
DECISIONS = "Google Gemini - Decisions API"

Trees = dict[str, ast.AST]


def is_model_id(value: str) -> bool:
    """True for a full model id; a bare prefix (`gpt-`, `claude`) is not one."""
    return bool(_ID_RE.match(value))


def is_full_id(value: str) -> bool:
    """A full, versioned id (ends in a digit or a version-like suffix), not a bare family word such as `claude-opus`."""
    return bool(re.search(r"\d$|-(?:latest|preview|pro|edit)$", value))


def provider_of(model_id: str, file: str) -> str:
    """The provider of a model id: the Decisions ranker by file or id, otherwise by id prefix."""
    bare = model_id.removeprefix("models/")
    if "decision_ranker" in file or bare.startswith("gemini-decision"):
        return DECISIONS
    if bare.startswith(("gemini-", "deep-research-", "text-embedding-")):
        return "Google Gemini"
    if bare.startswith("claude-"):
        return "Anthropic"
    if bare.startswith("grok-"):
        return "xAI"
    return "OpenAI"


def provider_of_module(name: str) -> str | None:
    """The provider an adapter module belongs to by its file name, when the name says so."""
    if "decision_ranker" in name:
        return DECISIONS
    for prefix, provider in (("gemini", "Google Gemini"), ("claude", "Anthropic"), ("openai", "OpenAI"),
                             ("xai", "xAI"), ("grok", "xAI")):
        if name.startswith(prefix):
            return provider
    return None


def load_trees(root: Path) -> Trees:
    """Parse every `.py` file under `src/` once: relative posix path -> AST."""
    trees: Trees = {}
    base = root / "src"
    for path in sorted(base.rglob("*.py")) if base.is_dir() else []:
        try:
            trees[path.relative_to(root).as_posix()] = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (SyntaxError, UnicodeDecodeError):
            continue
    return trees


def _under(trees: Trees, dirs: Iterable[str]) -> Iterable[tuple[str, ast.AST]]:
    prefixes = tuple(d.rstrip("/") + "/" for d in dirs)
    return ((rel, tree) for rel, tree in trees.items() if rel.startswith(prefixes))


def _site_key(site: str) -> tuple[str, int]:
    file, _, line = site.rpartition(":")
    return file, int(line)


def _docstring_nodes(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                ids.add(id(body[0].value))
    return ids


def _name_of(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _is_startswith(node: ast.AST) -> bool:
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "startswith"


def _str_constants(node: ast.AST) -> list[ast.Constant]:
    return [n for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


_NOT_A_STR = re.compile(r"list|tuple|set|dict|Iterable|Sequence|Mapping|Collection|Iterator")


def _str_names(func: ast.AST) -> set[str]:
    """String-typed names of `func`: parameters annotated as a string (never a collection), and locals assigned from
    a `.model_name` / `.model` attribute, a string literal or a `str(...)` / `.lower()` call."""
    if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return set()
    out: set[str] = set()
    for arg in (*func.args.posonlyargs, *func.args.args, *func.args.kwonlyargs):
        text = ast.unparse(arg.annotation) if arg.annotation is not None else ""
        if "str" in text and not _NOT_A_STR.search(text):
            out.add(arg.arg)
    for node in ast.walk(func):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            v = node.value
            if ((isinstance(v, ast.Attribute) and v.attr in ("model_name", "model"))
                    or (isinstance(v, ast.Constant) and isinstance(v.value, str)) or isinstance(v, ast.JoinedStr)
                    or (isinstance(v, ast.Call) and _name_of(v.func) in ("str", "lower"))):
                out.add(node.targets[0].id)
    return out


def _is_substring_test(node: ast.AST, str_names: set[str]) -> bool:
    """`m in model_name`: a family word tested as a substring of a string-typed name (never `m in <collection>`)."""
    if not (isinstance(node, ast.Compare) and isinstance(node.left, ast.Name)
            and any(isinstance(op, ast.In) for op in node.ops)):
        return False
    right = node.comparators[0]
    if isinstance(right, ast.BoolOp):  # `m in (model_name or "")`
        right = next((v for v in right.values if isinstance(v, ast.Name)), right)
    return isinstance(right, ast.Name) and right.id in str_names


def _prefix_use_nodes(tree: ast.AST) -> set[int]:
    """ids of the string constants of `tree` that are only used as a prefix (see the module docstring).

    A name is matched per scope: a module-level assignment to a function's `startswith` argument anywhere in the
    file; a class-body or `self.X` assignment to an attribute use; a function-local assignment only inside that function.
    """
    out: set[int] = set()
    used_names: set[tuple[str, int]] = set()  # (name, id of the function using it; 0 = module level)
    used_attrs: set[str] = set()
    assigns: list[tuple[str, str, int, ast.expr]] = []  # (kind "name"|"attr", name, id of the function (0 module), value)

    def note_use(node: ast.AST, func_id: int) -> None:
        for sub in ast.walk(node):
            if isinstance(sub, ast.Name):
                used_names.add((sub.id, func_id))
            elif isinstance(sub, ast.Attribute):
                used_attrs.add(sub.attr)
            elif isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                out.add(id(sub))

    def visit(node: ast.AST, func_id: int, in_class: bool, str_names: set[str]) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            func_id, in_class, str_names = id(node), False, _str_names(node)
        elif isinstance(node, ast.ClassDef):
            in_class = True
        elif _is_startswith(node):
            for arg in node.args:  # type: ignore[attr-defined]
                note_use(arg, func_id)
        elif isinstance(node, (ast.GeneratorExp, ast.ListComp, ast.SetComp)):
            if any(_is_startswith(n) or _is_substring_test(n, str_names)
                   for n in ast.walk(node.elt)):
                for gen in node.generators:
                    note_use(gen.iter, func_id)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            value = node.value
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if value is not None:
                for t in targets:
                    if isinstance(t, ast.Attribute):
                        assigns.append(("attr", t.attr, func_id, value))
                    elif isinstance(t, ast.Name):
                        assigns.append(("attr" if in_class else "name", t.id, func_id, value))
        for child in ast.iter_child_nodes(node):
            visit(child, func_id, in_class, str_names)

    visit(tree, 0, False, set())
    for kind, name, func_id, value in assigns:
        if _PREFIX_NAME_RE.search(name):
            hit = True
        elif kind == "attr":
            hit = name in used_attrs or (name, func_id) in used_names or (name, 0) in used_names
        else:
            hit = (name, func_id) in used_names or (func_id == 0 and any(n == name for n, _ in used_names))
        if hit:
            out.update(id(c) for c in _str_constants(value))
    return out


def collect_model_literals(trees: Trees) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """(models, family_prefixes): id -> `file:line` sites; a prefix-only site goes to the second map."""
    models: dict[str, set[str]] = {}
    prefixes: dict[str, set[str]] = {}
    for rel, tree in _under(trees, MODEL_DIRS):
        doc = _docstring_nodes(tree)
        prefix_use = _prefix_use_nodes(tree)
        for node in ast.walk(tree):
            if (isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in doc
                    and is_model_id(node.value)):
                bucket = prefixes if id(node) in prefix_use else models
                bucket.setdefault(node.value, set()).add(f"{rel}:{node.lineno}")
    def fin(m: dict[str, set[str]]) -> dict[str, list[str]]:
        return {k: sorted(v, key=_site_key) for k, v in sorted(m.items())}
    return fin(models), fin(prefixes)


def collect_billing_models(trees: Trees) -> list[str]:
    """Priced model ids: every model-shaped string literal anywhere in billing.py (docstrings aside)."""
    tree = trees.get(BILLING)
    if tree is None:
        return []
    doc = _docstring_nodes(tree)
    return sorted({n.value for n in ast.walk(tree)
                   if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in doc
                   and is_model_id(n.value)})


def billing_constants_in_use(trees: Trees) -> set[str]:
    """Model ids held by a billing.py constant (`IMAGE_EDIT_MODEL = "..."`) that other `src` code refers to by name."""
    tree = trees.get(BILLING)
    if tree is None:
        return set()
    consts = {}
    for node in tree.body:  # type: ignore[attr-defined]
        if (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
                and is_model_id(node.value.value)):
            consts[node.targets[0].id] = node.value.value
    used: set[str] = set()
    for rel, other in trees.items():
        if rel == BILLING:
            continue
        for node in ast.walk(other):
            for name in ((node.id,) if isinstance(node, ast.Name) else (node.attr,) if isinstance(node, ast.Attribute)
                         else tuple(a.name for a in node.names) if isinstance(node, ast.ImportFrom) else ()):
                if name in consts:
                    used.add(consts[name])
    return used


def collect_rollback_targets(root: Path) -> list[dict[str, str]]:
    """Model ids the Makefile levers set (`*_MODEL=...`, `OPENAI_TIER_OVERRIDES=...`), with `Makefile:line`."""
    path = root / "Makefile"
    if not path.is_file():
        return []
    found: dict[str, set[str]] = {}
    for n, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if line.lstrip().startswith("#") or not _LEVER_LINE_RE.search(line):
            continue
        for m in _LEVER_ID_RE.finditer(line[_LEVER_LINE_RE.search(line).start():]):  # type: ignore[union-attr]
            found.setdefault(m.group(0), set()).add(f"Makefile:{n}")
    return [{"id": i, "where": sorted(w, key=_site_key)} for i, w in sorted(found.items())]  # type: ignore[misc]


def _call_name(func: ast.expr) -> str:
    parts: list[str] = []
    while isinstance(func, ast.Attribute):
        parts.append(func.attr)
        func = func.value
    if isinstance(func, ast.Name):
        parts.append(func.id)
    return ".".join(reversed(parts))


def collect_env_knobs(trees: Trees) -> list[dict[str, Any]]:
    """Every env/config read in `src` whose name mentions MODEL or TIER_OVERRIDES."""
    knobs: list[dict[str, Any]] = []
    for rel, tree in trees.items():
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and node.args):
                continue
            name = _call_name(node.func)
            if not (name.endswith(("os.getenv", "os.environ.get", "config.get")) or name == "getenv"):
                continue
            first = node.args[0]
            if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
                continue
            if "MODEL" not in first.value and "TIER_OVERRIDES" not in first.value:
                continue
            default = None
            if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                default = node.args[1].value
            knobs.append({"name": first.value, "where": f"{rel}:{node.lineno}", "via": name, "default": default})
    return sorted(knobs, key=lambda k: (k["name"], *_site_key(k["where"])))


def _third_party_imports(tree: ast.AST, rel: str = "") -> set[str]:
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            # `from google.cloud import logging` is the module google.cloud.logging
            mods.update(f"{node.module}.{a.name}" if _no_network(f"{node.module}.{a.name}") else node.module
                        for a in node.names)
    own = set(sys.stdlib_module_names) | {"src", "scripts", "tests"} | NOT_A_SERVICE
    return {m for m in mods if m.split(".")[0] not in own and not _no_network(m)
            # composition only SERVES over the `mcp` package (the MCP servers); the MCP clients are adapters
            and not (rel.startswith("src/composition/") and m.split(".")[0] == "mcp")}


def _no_network(module: str) -> bool:
    return any(module == n or module.startswith(n + ".") for n in NO_NETWORK_IMPORTS)


def collect_external_services(trees: Trees) -> list[dict[str, Any]]:
    """Modules of SERVICE_DIRS (recursive) that hold a host literal or a third-party import."""
    out: list[dict[str, Any]] = []
    for rel, tree in _under(trees, SERVICE_DIRS):
        name = rel.rsplit("/", 1)[-1]
        if name.startswith(SKIP_MODULE_PREFIXES) or name == "__init__.py":
            continue
        doc = _docstring_nodes(tree)
        hosts: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in doc:
                # an OAuth scope URL (a path under /auth/) names a permission, not a service we call
                hosts.update(h for h, path in _HOST_RE.findall(node.value)
                             if h not in IGNORED_HOSTS and not path.startswith("/auth/"))
        sdks = _third_party_imports(tree, rel)
        if hosts or sdks:
            out.append({"module": rel, "hosts": sorted(hosts), "sdks": sorted(sdks)})
    return out


def build_report(root: Path) -> dict[str, Any]:
    """The whole report for the repo at `root`."""
    trees = load_trees(root)
    literals, family_prefixes = collect_model_literals(trees)
    billing = collect_billing_models(trees)
    rollback = collect_rollback_targets(root)
    knobs = collect_env_knobs(trees)
    services = collect_external_services(trees)

    providers: dict[str, dict[str, Any]] = {}

    def slot(name: str) -> dict[str, Any]:
        return providers.setdefault(name, {"name": name, "modules": set(), "models": {}})

    for model_id, where in literals.items():
        for site in where:
            file = site.rpartition(":")[0]
            p = slot(provider_of(model_id, file))
            p["models"].setdefault(model_id, []).append(site)
            if file.startswith("src/adapters/"):
                p["modules"].add(file)
    for svc in services:
        if svc["module"].startswith("src/adapters/"):
            provider = provider_of_module(svc["module"].rsplit("/", 1)[-1])
            if provider:
                slot(provider)["modules"].add(svc["module"])
    for model_id in billing:  # a priced provider with no model literal in code still shows up
        slot(provider_of(model_id, ""))
    provider_list = [
        {"name": p["name"], "modules": sorted(p["modules"]),
         "models": [{"id": i, "where": sorted(w, key=_site_key)} for i, w in sorted(p["models"].items())]}
        for _, p in sorted(providers.items())]
    in_providers = {m for p in provider_list for m in p["modules"]}
    used = set(literals) | set(family_prefixes) | {r["id"] for r in rollback} | billing_constants_in_use(trees)
    return {
        "providers": provider_list,
        "external_services": [s for s in services if s["module"] not in in_providers],
        "env_knobs": knobs,
        "rollback_targets": rollback,
        "family_prefixes": [{"id": i, "where": w} for i, w in family_prefixes.items()],
        "billing_models": billing,
        "unpriced": sorted((set(literals) | {r["id"] for r in rollback}
                            | {i for i in family_prefixes if is_full_id(i)}) - set(billing)),
        "priced_unused": sorted(set(billing) - used),
    }


def render_md(report: dict[str, Any]) -> str:
    lines = ["# Providers and models in use", ""]
    for p in report["providers"]:
        lines += [f"## {p['name']}", ""]
        lines.append("Modules: " + (", ".join(f"`{m}`" for m in p["modules"]) or "none"))
        for m in p["models"]:
            lines.append(f"- `{m['id']}`: " + ", ".join(m["where"]))
        lines.append("")
    lines += ["## Other external services", ""]
    for s in report["external_services"]:
        lines.append(f"- `{s['module']}`: hosts {', '.join(s['hosts']) or '-'}; sdks {', '.join(s['sdks']) or '-'}")
    lines += ["", "## Model env knobs", ""]
    for k in report["env_knobs"]:
        lines.append(f"- `{k['name']}` ({k['where']}, default {k['default']!r})")
    lines += ["", "## Rollback targets (Makefile levers)", ""]
    for r in report["rollback_targets"]:
        lines.append(f"- `{r['id']}`: " + ", ".join(r["where"]))
    lines += ["", "## Family prefixes (prefix tests, not models)", ""]
    for f in report["family_prefixes"]:
        lines.append(f"- `{f['id']}`: " + ", ".join(f["where"]))
    lines += ["", "## Cross-checks", "",
              f"Billing models: {len(report['billing_models'])}", "",
              "Unpriced (in code, not in billing): " + (", ".join(f"`{m}`" for m in report["unpriced"]) or "none"), "",
              "Priced but unused (in billing, not in code): "
              + (", ".join(f"`{m}`" for m in report["priced_unused"]) or "none"), ""]
    return "\n".join(lines)


def main(argv: Iterable[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".", help="repository root (default: the current directory)")
    ap.add_argument("--format", choices=("json", "md"), default="json")
    args = ap.parse_args(list(argv) if argv is not None else None)
    root = Path(args.root).resolve()
    if not (root / BILLING).is_file() or not (root / "src/adapters").is_dir():
        print(f"models_in_use: {BILLING} or src/adapters/ is missing under {root}", file=sys.stderr)
        return 2
    report = build_report(root)
    print(render_md(report) if args.format == "md" else json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
