"""The files a project starts with and the files a module adds (docs/10_rfcs/PROJECT_CHANNELS_RFC.md §5.6, §5.7
"Attaching"). Pure: stdlib only, no I/O; `$project` writes what these return.

Creation copies the type's skeleton into `projects/<slug>/` except the owner-only `rules.md` (no background write may
create it), with the attached modules' `state.md` sections inserted before Handoff and their skeleton files added. A
module attached later adds its skeleton files and inserts its sections into the live `state.md` the same way.

A new project starts with the modules its type names (`TypePack.start_modules`: a Goal and an Area keep a materials
catalogue from the first session), ahead of the modules the owner chose; a module of the same name and kind that the
owner chose is not added twice (`creation_modules`). This is the one place they are added, for `$project` and for a
proposal alike; a project created before its type named them keeps the modules it has.

A project created from a proposal starts with the proposed Brief as the body of its owner-only section (`with_brief`):
the owner saw it word for word and saved it, so it is his text, the one write of that section outside his own save.

A module skeleton's placeholders are filled from the attach parameters: `{kind}` in a file name; `{prefix}` in a
registry's heading line takes the prefix the composed template gave that registry; `{fields}` takes the module's own
field names joined with ` · `, and with no own field ` · {fields}` is dropped with its separator. A placeholder left
after filling is refused. `<n>` is not a placeholder: the heading shows where a record's number goes.

The text a section is inserted with is read by Smart (in the generation-0 snapshot, and in the live `state.md` after an
attach) and by the next fold, which replaces it: a code view says the next fold writes it, which holds at creation and
after an attach alike (the type skeletons' "at the first fold" would be false after an attach).
"""
import re
from typing import Dict, List, Mapping, Sequence, Union

from .project import AttachedModule
from .project_composition import HANDOFF_HEADING
from .project_fold import check_state, replace_section_body
from .project_packages import ModulePackage, ProjectPackages
from .project_template import (
    FIELD_SEPARATOR,
    SECTION_HEADING_PREFIX,
    STATE_FILE,
    ProjectTemplate,
    SectionClass,
    StateSection,
    TemplateError,
    parse_field_spec,
)
from .subproject import subproject_state_path
from .workspace import is_owner_only_path

CREATE_ORIGIN = "background:project_create"
ATTACH_ORIGIN = "background:project_attach"
CLOSE_ORIGIN = "background:project_close"      # the Passport's status line on a close or a reopen
CODE_VIEW_PLACEHOLDER = "Written by code at the next fold."
REGENERATED_PLACEHOLDER = "Not set yet."

_KIND_PLACEHOLDER = "{kind}"
_PREFIX_PLACEHOLDER = "{prefix}"
_FIELDS_PLACEHOLDER = "{fields}"
_LEFTOVER = re.compile(r"\{[a-z_]+\}")


def project_folder(slug: str) -> str:
    """The project's folder in the workspace."""
    return f"projects/{slug}/"


def child_state_path(slug: str, sid: str) -> str:
    """The workspace path a child's state file is read and written at: `subproject_state_path`, in lower case, since
    a workspace path takes lower case only (`parse_workspace_path`); a no-op when that function already lowers it."""
    return subproject_state_path(slug, sid).lower()


def module_skeleton_files(package: ModulePackage, params: Mapping[str, Union[str, List[str]]],
                          template: ProjectTemplate) -> Dict[str, str]:
    """The module's skeleton files (relative path -> text) with their placeholders filled (module docstring), under the
    composed `template`; TemplateError for a registry the template does not hold or a placeholder left unfilled."""
    files: Dict[str, str] = {}
    for raw_path, raw_text in package.skeleton.items():
        path = raw_path
        if _KIND_PLACEHOLDER in path:
            kind = params.get("kind")
            if not isinstance(kind, str):
                raise TemplateError(f"{raw_path}: {_KIND_PLACEHOLDER} has no value; give the parameter 'kind'")
            path = path.replace(_KIND_PLACEHOLDER, kind)
        text = raw_text
        if _PREFIX_PLACEHOLDER in text:
            ledger = next((entry for entry in template.ledgers if entry.path == path), None)
            if ledger is None:
                raise TemplateError(f"{path}: the template holds no registry of that name")
            text = text.replace(_PREFIX_PLACEHOLDER, ledger.id_prefix)
        if _FIELDS_PLACEHOLDER in text:
            text = _fill_fields(text, params.get("fields"), path)
        leftover = _LEFTOVER.search(path) or _LEFTOVER.search(text)
        if leftover is not None:
            raise TemplateError(f"{path}: placeholder {leftover.group(0)} has no value")
        files[path] = text
    return files


def _fill_fields(text: str, given: Union[str, List[str], None], path: str) -> str:
    fields = [given] if isinstance(given, str) else list(given or [])
    if not fields:
        return text.replace(FIELD_SEPARATOR + _FIELDS_PLACEHOLDER, "").replace(_FIELDS_PLACEHOLDER, "")
    names = [parse_field_spec(field, f"{path}.fields").name for field in fields]
    return text.replace(_FIELDS_PLACEHOLDER, FIELD_SEPARATOR.join(names))


def insert_module_sections(state_text: str, sections: Sequence[StateSection]) -> str:
    """`state_text` with each section whose exact heading line is absent inserted, in order, before the Handoff heading
    (appended after one blank line when there is none). A code view starts with `CODE_VIEW_PLACEHOLDER`, another
    regenerated section with `REGENERATED_PLACEHOLDER`, an itemised or owner-only section empty. Never raises: the fold
    repairs headings and re-creates a missing template section."""
    lines = state_text.split("\n")
    blocks = ""
    for section in sections:
        heading = SECTION_HEADING_PREFIX + section.heading
        if heading in lines or heading + "\n" in blocks:
            continue
        body = _placeholder(section)
        blocks += f"{heading}\n" + (f"{body}\n" if body else "") + "\n"
    if not blocks:
        return state_text
    handoff = SECTION_HEADING_PREFIX + HANDOFF_HEADING
    if handoff in lines:
        at = lines.index(handoff)
        head = "\n".join(lines[:at])
        return (head + "\n" if head else "") + blocks + "\n".join(lines[at:])
    base = state_text.rstrip("\n")
    return (base + "\n\n" if base else "") + blocks.rstrip("\n") + "\n"


def _placeholder(section: StateSection) -> str:
    if section.section_class is not SectionClass.REGENERATED:
        return ""
    return CODE_VIEW_PLACEHOLDER if section.view is not None else REGENERATED_PLACEHOLDER


def with_brief(state: str, template: ProjectTemplate, brief: str) -> str:
    """`state` with the body of its owner-only section (the Brief, under the type's heading) replaced by `brief`;
    TemplateError when the template or the document has no such section."""
    heading = next((s.heading for s in template.sections if s.section_class is SectionClass.OWNER_ONLY), None)
    new = replace_section_body(state, template, heading, brief) if heading is not None else None
    if new is None:
        raise TemplateError("the type's state.md has no owner-only section for the brief")
    return new


def creation_modules(packages: ProjectPackages, project_type: str,
                     chosen: Sequence[AttachedModule]) -> List[AttachedModule]:
    """The modules a new project is created with: the type's start modules, each unless `chosen` already holds one of
    that name and kind, then `chosen` in order. TemplateError when the type is unknown."""
    start: List[AttachedModule] = []
    for name, params in packages.type_package(project_type).pack.start_modules:
        module = AttachedModule(name=name, params={k: list(v) if isinstance(v, tuple) else v
                                                   for k, v in params.items()})
        if not any(m.name == module.name and m.params.get("kind") == module.params.get("kind") for m in chosen):
            start.append(module)
    return [*start, *chosen]


def creation_files(packages: ProjectPackages, slug: str, project_type: str, modules: Sequence[AttachedModule],
                   template: ProjectTemplate) -> Dict[str, str]:
    """Every file a new project starts with (full workspace path -> text): the type skeleton without the owner-only
    files, `state.md` with the modules' sections in attach order, and each module's skeleton files. TemplateError when
    the resulting `state.md` does not pass `check_state` under the composed template (named by its first violation)."""
    folder = project_folder(slug)
    files: Dict[str, str] = {}
    for relative, text in packages.type_package(project_type).skeleton.items():
        if is_owner_only_path(folder + relative):
            # PARKED (owner): how the owner writes rules.md and the Brief.
            continue
        files[folder + relative] = text
    sections = [section for module in modules for section in packages.module_package(module.name).spec.sections]
    state_path = folder + STATE_FILE
    files[state_path] = insert_module_sections(files.get(state_path, ""), sections)
    for module in modules:
        for relative, text in module_skeleton_files(packages.module_package(module.name), module.params,
                                                    template).items():
            files[folder + relative] = text
    violations = check_state(files[state_path], template)
    if violations:
        raise TemplateError(violations[0].detail)
    return files
