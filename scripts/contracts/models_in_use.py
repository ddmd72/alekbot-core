"""Models in use: derive from the code every external provider and every model id the system uses.

The monthly provider contract review reads this list instead of a hand-written table (a hand table missed the Gemini
Decisions API ranker and five model env knobs). The script reads the source as text/AST and never imports `src`.

What is collected:
- model ids: string literals shaped like a provider's model id (`gemini-`, `models/gemini-`, `claude-`, `gpt-`,
  `o3`/`o4`, `grok-`, `text-embedding-`, `deep-research-`) in `src/adapters`, `src/composition`, `src/infrastructure`,
  `src/agents`, each with file:line. A bare prefix used for a prefix test (ends with `-`, or just the family word) is not a model.
- billing models: the keys of every module-level dict in `src/domain/billing.py` whose keys look like model ids, and the
  members of `EMBEDDING_MODELS`.
- env knobs: `os.getenv` / `os.environ.get` / `config.get` calls anywhere in `src` whose first argument contains
  `MODEL` or `TIER_OVERRIDES`, with the literal default when there is one.
- providers: model ids grouped by provider (the Decisions API ranker is its own provider), the adapter modules of each,
  and `external_services`: every other adapter module with an `https://` host literal or a third-party import
  (internal storage adapters `firestore_*`, `in_memory_*`, `filesystem_*`, `gcs_*` are skipped). A few false positives are
  expected; a miss is not.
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
BILLING = "src/domain/billing.py"
SKIP_ADAPTER_PREFIXES = ("firestore_", "in_memory_", "filesystem_", "gcs_")
# Third-party packages that are not an external service on their own.
NOT_A_SERVICE = {"pydantic", "typing_extensions", "yaml", "dateutil", "pytest", "attr", "attrs"}
IGNORED_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "example.com", "www.w3.org"}

_ID_RE = re.compile(
    r"^(?:models/)?(?:gemini-|claude-|gpt-|grok-|text-embedding-|deep-research-)[A-Za-z0-9._/-]*[A-Za-z0-9]$"
    r"|^o[34](?:-[A-Za-z0-9._-]*[A-Za-z0-9])?$")
_HOST_RE = re.compile(r"https?://([A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,}|localhost)")
DECISIONS = "Google Gemini - Decisions API"


def is_model_id(value: str) -> bool:
    """True for a full model id; a bare prefix (`gpt-`, `claude`) is not one."""
    return bool(_ID_RE.match(value))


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


def _parse(path: Path) -> ast.AST | None:
    try:
        return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (SyntaxError, UnicodeDecodeError):
        return None


def _py_files(root: Path, rel: str) -> list[Path]:
    base = root / rel
    return sorted(base.rglob("*.py")) if base.is_dir() else []


def _rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _docstring_nodes(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                ids.add(id(body[0].value))
    return ids


def collect_model_literals(root: Path) -> dict[str, list[str]]:
    """Model id -> sorted `file:line` list, from the string literals of MODEL_DIRS."""
    found: dict[str, set[str]] = {}
    for rel in MODEL_DIRS:
        for path in _py_files(root, rel):
            tree = _parse(path)
            if tree is None:
                continue
            doc = _docstring_nodes(tree)
            for node in ast.walk(tree):
                if (isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in doc
                        and is_model_id(node.value)):
                    found.setdefault(node.value, set()).add(f"{_rel(root, path)}:{node.lineno}")
    return {k: sorted(v) for k, v in sorted(found.items())}


def collect_billing_models(root: Path) -> list[str]:
    """Model ids priced in billing: keys of module-level dicts shaped by model ids, plus EMBEDDING_MODELS members."""
    tree = _parse(root / BILLING)
    if tree is None:
        return []
    consts: dict[str, str] = {}
    for node in tree.body:  # type: ignore[attr-defined]
        target, value = _assign(node)
        if target and isinstance(value, ast.Constant) and isinstance(value.value, str):
            consts[target] = value.value
    ids: set[str] = set()
    for node in tree.body:  # type: ignore[attr-defined]
        target, value = _assign(node)
        if value is None:
            continue
        if isinstance(value, ast.Dict):
            keys = [_key_str(k, consts) for k in value.keys]
            ids.update(k for k in keys if k and is_model_id(k))
        elif target == "EMBEDDING_MODELS":
            for sub in ast.walk(value):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and is_model_id(sub.value):
                    ids.add(sub.value)
    return sorted(ids)


def _assign(node: ast.stmt) -> tuple[str | None, ast.expr | None]:
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return node.target.id, node.value
    if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
        return node.targets[0].id, node.value
    return None, None


def _key_str(key: ast.expr | None, consts: dict[str, str]) -> str | None:
    if isinstance(key, ast.Constant) and isinstance(key.value, str):
        return key.value
    if isinstance(key, ast.Name):
        return consts.get(key.id)
    return None


def _call_name(func: ast.expr) -> str:
    parts: list[str] = []
    while isinstance(func, ast.Attribute):
        parts.append(func.attr)
        func = func.value
    if isinstance(func, ast.Name):
        parts.append(func.id)
    return ".".join(reversed(parts))


def collect_env_knobs(root: Path) -> list[dict[str, Any]]:
    """Every env/config read in `src` whose name mentions MODEL or TIER_OVERRIDES."""
    knobs: list[dict[str, Any]] = []
    for path in _py_files(root, "src"):
        tree = _parse(path)
        if tree is None:
            continue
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
            knobs.append({"name": first.value, "where": f"{_rel(root, path)}:{node.lineno}",
                          "via": name, "default": default})
    return sorted(knobs, key=lambda k: (k["name"], k["where"]))


def _third_party_imports(tree: ast.AST) -> set[str]:
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            mods.add(node.module)
    tops = {m.split(".")[0] for m in mods}
    return {m for m in mods if m.split(".")[0] in tops - set(sys.stdlib_module_names) - {"src", "scripts", "tests"}
            and m.split(".")[0] not in NOT_A_SERVICE}


def collect_adapter_services(root: Path) -> list[dict[str, Any]]:
    """Adapter modules (recursive) that hold an https host literal or a third-party import."""
    out: list[dict[str, Any]] = []
    for path in _py_files(root, "src/adapters"):
        if path.name.startswith(SKIP_ADAPTER_PREFIXES) or path.name == "__init__.py":
            continue
        tree = _parse(path)
        if tree is None:
            continue
        doc = _docstring_nodes(tree)
        hosts: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in doc:
                hosts.update(h for h in _HOST_RE.findall(node.value) if h not in IGNORED_HOSTS)
        sdks = _third_party_imports(tree)
        if hosts or sdks:
            out.append({"module": _rel(root, path), "hosts": sorted(hosts), "sdks": sorted(sdks)})
    return out


def build_report(root: Path) -> dict[str, Any]:
    """The whole report for the repo at `root`."""
    literals = collect_model_literals(root)
    billing = collect_billing_models(root)
    knobs = collect_env_knobs(root)
    services = collect_adapter_services(root)

    providers: dict[str, dict[str, Any]] = {}

    def slot(name: str) -> dict[str, Any]:
        return providers.setdefault(name, {"name": name, "modules": set(), "models": {}})

    for model_id, where in literals.items():
        for site in where:
            file = site.rsplit(":", 1)[0]
            p = slot(provider_of(model_id, file))
            p["models"].setdefault(model_id, []).append(site)
            if file.startswith("src/adapters/"):
                p["modules"].add(file)
    for svc in services:
        provider = provider_of_module(Path(svc["module"]).name)
        if provider:
            slot(provider)["modules"].add(svc["module"])
    for model_id in billing:  # a priced provider with no model literal in code still shows up
        slot(provider_of(model_id, ""))
    provider_list = [
        {"name": p["name"], "modules": sorted(p["modules"]),
         "models": [{"id": i, "where": sorted(w)} for i, w in sorted(p["models"].items())]}
        for _, p in sorted(providers.items())]
    in_providers = {m for p in provider_list for m in p["modules"]}
    return {
        "providers": provider_list,
        "external_services": [s for s in services if s["module"] not in in_providers],
        "env_knobs": knobs,
        "billing_models": billing,
        "unpriced": sorted(set(literals) - set(billing)),
        "priced_unused": sorted(set(billing) - set(literals)),
    }


def render_md(report: dict[str, Any]) -> str:
    lines = ["# Providers and models in use", ""]
    for p in report["providers"]:
        lines += [f"## {p['name']}", ""]
        lines.append("Modules: " + (", ".join(f"`{m}`" for m in p["modules"]) or "none"))
        for m in p["models"]:
            lines.append(f"- `{m['id']}`: " + ", ".join(m["where"]))
        lines.append("")
    lines += ["## Other external services (adapters)", ""]
    for s in report["external_services"]:
        lines.append(f"- `{s['module']}`: hosts {', '.join(s['hosts']) or '-'}; sdks {', '.join(s['sdks']) or '-'}")
    lines += ["", "## Model env knobs", ""]
    for k in report["env_knobs"]:
        lines.append(f"- `{k['name']}` ({k['where']}, default {k['default']!r})")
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
