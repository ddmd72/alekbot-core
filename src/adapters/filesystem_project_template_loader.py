"""Project type and module packages (PROJECT_CHANNELS_RFC §5.7, "Packages"): read-only data shipped in git under
`src/skills/projects/`, loaded once at startup and never shown in the skills catalog.

Layout::

    types/<type>/      template.yaml (required), SKILL.md, FOLD.md, skeleton/ (holding state.md, required),
                       packs/ and coaching/ (data the type's own code reads: carried as plain text, never parsed here)
    modules/<module>/  module.yaml (required), AGENT.md, FOLD.md, skeleton/
    common/            SKILL.md: the procedure every type carries after its own SKILL.md
    coaching/          SKILL.md: what every step of a coaching type shares, carried between the two by a registered one

A package that cannot be used fails startup, naming the file and the reason (`TemplateError`): a YAML file that does
not parse (a key written twice included) or does not describe a pack or module, a folder whose name differs from the
`type` or `name` it declares, an unknown file at a package's top, a symlink, a file that is not UTF-8 text, a type
without `skeleton/state.md` or whose skeleton `state.md` does not pass the structural check under its own template,
and any composition that does not compose. A type's `packs/` and `coaching/` folders are read as plain text into
`TypePackage.pack_files` and `coaching_files` (COACHING_PLATFORM_RFC §6.2 row 1): the type's own code parses them,
with `load_yaml_text`, the same strict YAML reader: `coaching/` in composition, which refuses to start on one that does
not parse, `packs/` in the upload command and in a graph built without the packs of the store (Learning's:
`course_pack.parse_packs`; decisions/coaching_packs_in_firestore.md). Every type is composed bare, with each module alone, with every module at
once and with the modules it starts a new project with; a module is attached with its required parameters filled with
their own names (a list parameter with one value, its name), and a module taking a `kind` also once per catalogue kind
the type suggests or keeps the prefix of. The real parameters are
checked again when a project is created or a module attached. A text file a package does not ship reads as empty:
there is no fallback text.

A type's ledger rules (COACHING_PLATFORM_RFC §6.2 row 11, §7.1 wall rule 7). A type whose `template.yaml` names its
code (`code: <package>`, a folder under `src/domain/coaching_types/`) may give a ledger `rules: <name>`: the loader
imports that type's `ledger_rules` module, takes `LEDGER_RULES[<name>]` and puts the rules on the ledger before the pack
is parsed (`project_template.LedgerRules`, checked there). The module's name is computed from the package's data, so
the host names no type and imports none: this is the one computed import outside composition, and wall rule 7 pins its
shape. A `code` that is not a bare package name or names no such folder, a module that does not import or holds no
`LEDGER_RULES`, a name it does not hold, `rules` without `code`, and rules that do not follow the protocol refuse
startup, so no reader runs on a ledger whose rules were lost.

A type's own record tools (`tools:`, COACHING_PLATFORM_RFC §6.2 row 9) are taken off its `template.yaml` into
`TypePackage.tool_roles` (`project_packages.parse_tool_roles`); every type's declaration is checked against the others
and the host's general tools once all are loaded (`ProjectPackages.type_tool_roles`), refusing startup on a clash.
"""
import importlib
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Sequence, Tuple

import yaml

from ..domain.project_composition import ModuleSpec, ParamValue, module_refused, parse_module_spec, parse_type_pack
from ..domain.project_fold import check_state
from ..domain.project_packages import ModulePackage, ProjectPackages, TypePackage, parse_tool_roles
from ..domain.project_template import STATE_FILE, TemplateError

PROJECT_PACKAGES_ROOT = Path(__file__).resolve().parent.parent / "skills" / "projects"
# Where a type's own domain code lives (`code:` of its template.yaml names a folder here).
COACHING_TYPES_ROOT = Path(__file__).resolve().parent.parent / "domain" / "coaching_types"
CODE_KEY = "code"
RULES_KEY = "rules"
TOOLS_KEY = "tools"
_CODE = re.compile(r"[a-z_]+")
TYPES_FOLDER = "types"
MODULES_FOLDER = "modules"
COMMON_FOLDER = "common"
TEMPLATE_FILE = "template.yaml"
MODULE_FILE = "module.yaml"
SKILL_FILE = "SKILL.md"
FOLD_FILE = "FOLD.md"
AGENT_FILE = "AGENT.md"
SKELETON_FOLDER = "skeleton"
PACKS_FOLDER = "packs"
COACHING_FOLDER = "coaching"           # a type's own data, and at the root the coaching types' common text
_KIND_PARAM = "kind"


class _StrictLoader(yaml.SafeLoader):
    """A safe loader that refuses a mapping key written twice (the plain loader keeps the last one silently)."""


def _mapping_without_repeats(loader: _StrictLoader, node: yaml.MappingNode) -> Dict[Any, Any]:
    seen = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node)
        if key in seen:
            raise yaml.constructor.ConstructorError(None, None, f"key {key!r} is written twice", key_node.start_mark)
        seen.add(key)
    return loader.construct_mapping(node)


_StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping_without_repeats)


def load_project_packages(root: Path) -> ProjectPackages:
    """Every type and module package under `root`, validated; raises TemplateError naming the file at fault."""
    types: Dict[Any, TypePackage] = {}
    type_files: Dict[Any, Path] = {}
    for folder in _package_folders(root / TYPES_FOLDER):
        template_file = folder / TEMPLATE_FILE
        _only_known(folder, (TEMPLATE_FILE, SKILL_FILE, FOLD_FILE, SKELETON_FOLDER, PACKS_FOLDER, COACHING_FOLDER))
        pack, tool_roles = _parsed(template_file, _type_pack)
        if pack.project_type.value != folder.name:
            raise TemplateError(f"{template_file}: type {pack.project_type.value!r} must equal its folder "
                                f"{folder.name!r}")
        skeleton = _skeleton(folder / SKELETON_FOLDER)
        if STATE_FILE not in skeleton:
            raise TemplateError(f"{folder / SKELETON_FOLDER / STATE_FILE}: a type's skeleton needs its {STATE_FILE}")
        types[pack.project_type] = TypePackage(pack=pack, skill_text=_text(folder / SKILL_FILE),
                                               fold_text=_text(folder / FOLD_FILE), skeleton=skeleton,
                                               pack_files=_skeleton(folder / PACKS_FOLDER),
                                               coaching_files=_skeleton(folder / COACHING_FOLDER),
                                               tool_roles=tool_roles)
        type_files[pack.project_type] = template_file
    modules: Dict[str, ModulePackage] = {}
    module_files: Dict[str, Path] = {}
    for folder in _package_folders(root / MODULES_FOLDER, allow_none=True):
        module_file = folder / MODULE_FILE
        _only_known(folder, (MODULE_FILE, AGENT_FILE, FOLD_FILE, SKELETON_FOLDER))
        spec = _parsed(module_file, parse_module_spec)
        if spec.name != folder.name:
            raise TemplateError(f"{module_file}: name {spec.name!r} must equal its folder {folder.name!r}")
        modules[spec.name] = ModulePackage(spec=spec, agent_text=_text(folder / AGENT_FILE),
                                           fold_text=_text(folder / FOLD_FILE), skeleton=_skeleton(folder / SKELETON_FOLDER))
        module_files[spec.name] = module_file
    common, coaching = root / COMMON_FOLDER, root / COACHING_FOLDER
    for shared in (common, coaching):
        if shared.is_dir():
            _only_known(shared, (SKILL_FILE,))
    packages = ProjectPackages(types=types, modules=modules, common_text=_text(common / SKILL_FILE),
                               coaching_text=_text(coaching / SKILL_FILE))
    try:
        packages.type_tool_roles()
    except TemplateError as e:
        raise TemplateError(f"{root / TYPES_FOLDER}: {e}") from e
    for project_type, template_file in type_files.items():
        _validate_type(packages, project_type, template_file, module_files)
    return packages


def _validate_type(packages: ProjectPackages, project_type: Any, template_file: Path,
                   module_files: Mapping[str, Path]) -> None:
    """The type composes bare, with each module alone, with every module at once and with the modules a new project
    of it starts with, and its skeleton `state.md` passes the structural check under its bare template. A module the
    type refuses (`project_composition.REFUSED_MODULES`) is left out: its composition is refused on purpose."""
    package = packages.types[project_type]
    kinds = {**package.pack.catalogues, **package.pack.retired_catalogues}
    samples = {name: _samples(module.spec, kinds) for name, module in packages.modules.items()
               if not module_refused(project_type, name)}
    combos: List[List[Tuple[str, Mapping[str, ParamValue]]]] = [[]]
    if package.pack.start_modules:
        combos.append(list(package.pack.start_modules))
    combos.extend([(name, params)] for name, group in samples.items() for params in group)
    if len(samples) > 1:
        combos.append([(name, params) for name, group in samples.items() for params in group])
    for combo in combos:
        try:
            template = packages.compose(project_type.value, project_type, combo)
        except TemplateError as e:
            files = ", ".join(str(path) for path in [template_file, *(module_files[name] for name, _ in combo
                                                                       if name in module_files)])
            attached = ", ".join(f"{name} {dict(params)}" for name, params in combo) or "no module"
            raise TemplateError(f"{files}: does not compose with {attached}: {e}") from e
        if not combo:
            violations = check_state(package.skeleton[STATE_FILE], template)
            if violations:
                state_file = template_file.parent / SKELETON_FOLDER / STATE_FILE
                raise TemplateError(f"{state_file}: does not pass under its template: "
                                    + "; ".join(v.detail for v in violations))


def _type_pack(raw: Any) -> Tuple[Any, Mapping[str, Any]]:
    """A type's pack and its own record tools (`tools:`, taken off before the pack is parsed: the pack refuses an
    unknown key; `project_packages.parse_tool_roles`)."""
    tools = parse_tool_roles(raw.get(TOOLS_KEY)) if isinstance(raw, Mapping) else {}
    rest = {key: value for key, value in raw.items() if key != TOOLS_KEY} if isinstance(raw, Mapping) else raw
    return parse_type_pack(with_ledger_rules(rest)), tools


def with_ledger_rules(raw: Any, types_root: Path = COACHING_TYPES_ROOT) -> Any:
    """A type's loaded `template.yaml` with its `code` taken off and each ledger's `rules` name replaced by the rules
    the type's `ledger_rules` module holds under it (module docstring); a mapping without `code` or `rules` comes back
    as it is (the parser refuses anything else). Raises TemplateError naming the field."""
    if not isinstance(raw, Mapping):
        return raw
    ledgers = raw.get("ledgers")
    named = [i for i, entry in enumerate(ledgers) if isinstance(entry, Mapping) and RULES_KEY in entry] \
        if isinstance(ledgers, list) else []
    if CODE_KEY not in raw:
        if named:
            raise TemplateError(f"pack.ledgers[{named[0]}].{RULES_KEY}: names rules, and the pack names no {CODE_KEY} "
                                "to find them in")
        return raw
    table = _ledger_rules_of(raw[CODE_KEY], types_root)
    out = {key: value for key, value in raw.items() if key != CODE_KEY}
    if named:
        resolved = list(ledgers)
        for index in named:
            name = ledgers[index][RULES_KEY]
            if not isinstance(name, str) or name not in table:
                raise TemplateError(f"pack.ledgers[{index}].{RULES_KEY}: {name!r} is not one of the rules of "
                                    f"{raw[CODE_KEY]!r}: {sorted(table)}")
            resolved[index] = {**ledgers[index], RULES_KEY: table[name]}
        out["ledgers"] = resolved
    return out


def _ledger_rules_of(code: Any, types_root: Path) -> Mapping[str, Any]:
    """`LEDGER_RULES` of the type package `code`: a bare package name (`[a-z_]+`) that is a folder under
    `types_root`; TemplateError otherwise."""
    where = f"pack.{CODE_KEY}"
    if not isinstance(code, str) or not _CODE.fullmatch(code) or not (types_root / code).is_dir():
        raise TemplateError(f"{where}: {code!r} is not a type package (a folder under {types_root.name}/ named in "
                            "lower-case letters and '_')")
    try:
        module = importlib.import_module(f"src.domain.coaching_types.{code}.ledger_rules")
    except ImportError as e:
        raise TemplateError(f"{where}: the type's ledger_rules module does not import: {e}") from e
    table = getattr(module, "LEDGER_RULES", None)
    if not isinstance(table, Mapping):
        raise TemplateError(f"{where}: the type's ledger_rules module holds no LEDGER_RULES mapping")
    return table


def _samples(spec: ModuleSpec, catalogues: Mapping[str, str]) -> List[Mapping[str, ParamValue]]:
    """The parameter sets a module is validated with: its required parameters filled with their own names, and when
    it takes a `kind`, one set per catalogue kind the type expects."""
    base: Dict[str, ParamValue] = {p.name: ((p.name,) if p.is_list else p.name) for p in spec.parameters if p.required}
    samples: List[Mapping[str, ParamValue]] = [base]
    if any(p.name == _KIND_PARAM for p in spec.parameters):
        samples.extend({**base, _KIND_PARAM: kind} for kind in catalogues)
    return samples


def _package_folders(folder: Path, allow_none: bool = False) -> List[Path]:
    """The package folders under `folder`; a plain or dot-named entry is not a package."""
    if not folder.is_dir():
        raise TemplateError(f"{folder}: the project packages folder is missing")
    found = sorted(p for p in folder.iterdir() if p.is_dir() and not p.name.startswith("."))
    if not found and not allow_none:
        raise TemplateError(f"{folder}: no package was found")
    return found


def _only_known(folder: Path, names: Sequence[str]) -> None:
    for entry in sorted(folder.iterdir()):
        if entry.is_symlink():
            raise TemplateError(f"{entry}: symlinks are not allowed in a project package")
        if not entry.name.startswith(".") and entry.name not in names:
            raise TemplateError(f"{entry}: unknown file in a project package; known: {list(names)}")


def load_yaml_text(text: str, where: str) -> Any:
    """`text` read as YAML by the package loader's strict safe reader (a key written twice is refused); TemplateError
    naming `where` when it does not parse. Composition reads a type's own YAML files with it (module docstring)."""
    try:
        return yaml.load(text, Loader=_StrictLoader)  # a SafeLoader subclass: no arbitrary objects
    except yaml.YAMLError as e:
        raise TemplateError(f"{where}: not valid YAML: {e}") from e


def _parsed(path: Path, parse: Callable[[Any], Any]) -> Any:
    if not path.is_file():
        raise TemplateError(f"{path}: missing")
    raw = load_yaml_text(_read(path), str(path))
    try:
        return parse(raw)
    except TemplateError as e:
        raise TemplateError(f"{path}: {e}") from e


def _text(path: Path) -> str:
    """The text of an optional package file; empty when the package does not ship it."""
    return _read(path) if path.is_file() else ""


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as e:
        raise TemplateError(f"{path}: not UTF-8 text: {e}") from e


def load_text_folder(folder: Path) -> Dict[str, str]:
    """The text files under `folder` by relative POSIX path, read as a type's `packs/` folder is: a language pack that
    lies outside the packages (`composition/language_pack_setup.py`). TemplateError when there is no such folder."""
    if not folder.is_dir():
        raise TemplateError(f"{folder}: no such folder")
    return _skeleton(folder)


def _skeleton(folder: Path) -> Dict[str, str]:
    """The text files under `folder` by relative POSIX path (dot-named entries skipped; a symlink or a file that is not
    UTF-8 text refused): a skeleton's starting files, a type's `packs/` and `coaching/` data; empty when absent."""
    files: Dict[str, str] = {}
    if not folder.is_dir():
        return files
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            raise TemplateError(f"{path}: symlinks are not allowed in a project package")
        rel_parts = path.relative_to(folder).parts
        if any(part.startswith(".") for part in rel_parts) or path.is_dir():
            continue
        files[path.relative_to(folder).as_posix()] = _read(path)
    return files
