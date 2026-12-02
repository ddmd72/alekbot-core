"""The project type and module packages loaded at startup (PROJECT_CHANNELS_RFC §5.7, "Packages"). Pure: stdlib
only, no I/O.

A type package is `src/skills/projects/types/<type>/`: its pack (`template.yaml`, parsed by
`project_composition.parse_type_pack`), its `SKILL.md` (how to work in this kind of room, for the project block),
its `FOLD.md` (what this kind of work must keep through a fold) and its `skeleton/` (the starting files copied into
`projects/<slug>/` at creation). A module package is `src/skills/projects/modules/<module>/`: its spec
(`module.yaml`, parsed by `parse_module_spec`), its `AGENT.md` (rule lines for the agent while working), its
`FOLD.md` (rule lines for the fold) and its `skeleton/`. A text file the package does not ship is carried as empty
text; nothing here supplies a text of its own. A module's registry file in its skeleton starts with one `#` heading
line naming the record's fields in order (the registry code reads a `#` line as no record), so the agent learns them
from the file. A skeleton path or text may hold a module's placeholders (`{kind}.md`; `{prefix}` and `{fields}` in
the catalogue's heading line), filled from the attach parameters by whoever copies it (`{fields}` joined with ` · `,
dropped with its separator when no own field is given).

The loader (`src/adapters/filesystem_project_template_loader.py`) builds a `ProjectPackages`; `compose` is how a
project's template is built from it (by the project's type and its attached modules with their parameters).

The module holds several small types of one concept (the loaded packages) on purpose, waiving the one-public-class
rule.
"""
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from typing import Mapping, Sequence, Tuple, Union

from .project_composition import ModuleAttachment, ModuleSpec, ParamValue, TypePack, compose_template
from .project_template import ProjectTemplate, ProjectType, TemplateError


@dataclass(frozen=True)
class TypePackage:
    """One project type as shipped: its pack, its skill and fold texts, and its skeleton (relative path -> text)."""

    pack: TypePack
    skill_text: str = ""
    fold_text: str = ""
    skeleton: Mapping[str, str] = dataclass_field(default_factory=dict)


@dataclass(frozen=True)
class ModulePackage:
    """One module as shipped: its spec, its agent and fold rule texts, and its skeleton (relative path -> text)."""

    spec: ModuleSpec
    agent_text: str = ""
    fold_text: str = ""
    skeleton: Mapping[str, str] = dataclass_field(default_factory=dict)


@dataclass(frozen=True)
class ProjectPackages:
    """Every type and module package loaded at startup, by type and by module name."""

    types: Mapping[ProjectType, TypePackage]
    modules: Mapping[str, ModulePackage]

    def type_package(self, project_type: Union[ProjectType, str]) -> TypePackage:
        """The package of a type; TemplateError naming the known types when there is none."""
        try:
            package = self.types.get(ProjectType(project_type))
        except ValueError:
            package = None
        if package is None:
            raise TemplateError(f"type: no package for {project_type!r}; known: "
                                f"{sorted(t.value for t in self.types)}")
        return package

    def module_package(self, name: str) -> ModulePackage:
        """The package of a module; TemplateError naming the known modules when there is none."""
        package = self.modules.get(name)
        if package is None:
            raise TemplateError(f"modules: no module {name!r}; known: {sorted(self.modules)}")
        return package

    def compose(self, name: str, project_type: Union[ProjectType, str],
                modules: Sequence[Tuple[str, Mapping[str, ParamValue]]] = ()) -> ProjectTemplate:
        """The template of a project of that type with those modules attached, in order, each with its parameters;
        TemplateError with the reason when a type or module is unknown or the composition is invalid."""
        pack = self.type_package(project_type).pack
        attachments = [ModuleAttachment(self.module_package(module).spec, dict(params)) for module, params in modules]
        return compose_template(name, pack, attachments)
