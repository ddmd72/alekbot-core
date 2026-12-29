"""The project type and module packages loaded at startup (PROJECT_CHANNELS_RFC §5.7, "Packages"). Pure: stdlib
only, no I/O.

A type package is `src/skills/projects/types/<type>/`: its pack (`template.yaml`, parsed by
`project_composition.parse_type_pack`), its `SKILL.md` (how to work in this kind of room, for the project block),
its `FOLD.md` (what this kind of work must keep through a fold) and its `skeleton/` (the starting files copied into
`projects/<slug>/` at creation). A module package is `src/skills/projects/modules/<module>/`: its spec
(`module.yaml`, parsed by `parse_module_spec`), its `AGENT.md` (rule lines for the agent while working), its
`FOLD.md` (rule lines for the fold) and its `skeleton/`. A text file the package does not ship is carried as empty
text; nothing here supplies a text of its own. The common part is `src/skills/projects/common/SKILL.md`: how to work in
any project room whatever its type (the gates code keeps, the project's files, modules, looking things up, other people,
the owner's rules), written once instead of in every type's `SKILL.md`. Between the two stands the coaching part,
`src/skills/projects/coaching/SKILL.md` (`coaching_text`): what every step of every coaching type shares. Only a
registered coaching type carries it; every other type's text is what it is without the file. A module's registry file in
its skeleton starts with one `#` heading line naming the record's fields in order (the registry code reads a `#` line as no record), so the agent learns them
from the file. A skeleton path or text may hold a module's placeholders (`{kind}.md`; `{prefix}` and `{fields}` in
the catalogue's heading line), filled from the attach parameters by whoever copies it (`{fields}` joined with ` · `,
dropped with its separator when no own field is given). A type package may also ship data its own code reads, carried
here as plain text and never parsed by the host (COACHING_PLATFORM_RFC §5.5.1, §6.2 rows 1 and 10): its `packs/`
folder (`pack_files`; Learning's language course packs) and its `coaching/` folder (`coaching_files`; a coaching
type's vocabulary and steps), each by path relative to the folder. The type's pure code parses `coaching/` in
composition at startup; the main service's packs come from Firestore (decisions/coaching_packs_in_firestore.md). A type package may also declare its own record tools (`tools:` of its `template.yaml`, `tool_roles`): the
tool's name and the registry roles it writes (Learning: `learner_record` writes `words` and `blocks`). `compose` puts
the tool on every composed ledger of those roles (`LedgerFile.tool`), so the host's record-tool rules
(`project_catalogue_write.record_tool_for`) find a type's tool without the host naming it (COACHING_PLATFORM_RFC §6.2
row 9). Every loaded type's declaration is merged (`type_tool_roles`), as the host's table held it: a role a general
tool writes, a type's tool named like a general one, or one role two tools claim is refused at startup.

The loader (`src/adapters/filesystem_project_template_loader.py`) builds a `ProjectPackages`; `compose` is how a
project's template is built from it (by the project's type and its attached modules with their parameters), and
`skill_text` the procedure the project block carries (the type's `SKILL.md`, then a registered coaching type's coaching
part, then the common `SKILL.md`, then each module's `AGENT.md`, §5.7 "Composition").

A coaching type (its pack's `coaching: true`, COACHING_PLATFORM_RFC §5.7) runs only once its programme is registered:
`registered_coaching_types` is the set composition puts here (empty when none is registered), and
`coaching_refusal` is the reason a project of a coaching type outside it is refused at creation and at reopen, decided
here with no store read. Its programme opens every project with an acquaintance of its own, which asks the owner what it
needs (`is_coaching`), so whoever creates the project asks him only what tells the project apart. A type whose
programme keeps the mode (`mode_owner`, `keeps_mode`) is created without one (`starting_mode_problem`): the programme
sets it from what it learns, and `mode_refusal` is the reason a mode change by command or proposal is refused.

A type may have an execution setting of its own that its new projects start on (`default_executions`, put here by
composition as the registered types are; a type absent from it starts on the general default,
`general_execution`, which the specialist's prompt names as the start of any project's proposal). The exact model such a
type runs on, when it has one, is not here and not in the project's record: it is looked up at each run
(`project_execution_override`). What a type's background work runs on is its pack's policy (`policy`, `project_policy`).

The module holds several small types of one concept (the loaded packages) on purpose, waiving the one-public-class
rule.
"""
import re
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from dataclasses import replace
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple, Union

from .project_composition import (
    DUE_HEADING,
    ModuleAttachment,
    ModuleSpec,
    ParamValue,
    TypePack,
    compose_child_template,
    compose_template,
    module_refused,
)
from .project import ProjectExecutionSetting
from .project_catalogue_write import GENERAL_TOOL_ROLES
from .project_mode import mode_problem
from .project_policy import ProjectPolicy
from .project_template import ProjectTemplate, ProjectType, RegistryRole, TemplateError


# A type's record tool name, as `tools:` of its template.yaml gives it.
_TOOL_NAME_RE = re.compile(r"[a-z][a-z_]*")

# The shape `utils/skill_md.py` parses (domain may not import it): a leading `---` block closed by `---`.
_FRONTMATTER_RE = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)(.*)\Z", re.DOTALL)


@dataclass(frozen=True)
class TypePackage:
    """One project type as shipped: its pack, its skill and fold texts, its skeleton (relative path -> text), and the
    plain text of its `packs/` and `coaching/` folders (relative path -> text; empty when it ships none), which only
    the type's own code parses (module docstring)."""

    pack: TypePack
    skill_text: str = ""
    fold_text: str = ""
    skeleton: Mapping[str, str] = dataclass_field(default_factory=dict)
    pack_files: Mapping[str, str] = dataclass_field(default_factory=dict)
    coaching_files: Mapping[str, str] = dataclass_field(default_factory=dict)
    tool_roles: Mapping[str, FrozenSet[RegistryRole]] = dataclass_field(default_factory=dict)   # module docstring


def parse_tool_roles(raw: Any) -> Mapping[str, FrozenSet[RegistryRole]]:
    """A type's own record tools (`tools:` of its template.yaml: a mapping of a tool's name to the list of registry
    roles it writes); {} when absent. TemplateError naming the field otherwise."""
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise TemplateError("pack.tools: a mapping of a record tool's name to the registry roles it writes")
    out: Dict[str, FrozenSet[RegistryRole]] = {}
    for name, roles in raw.items():
        where = f"pack.tools.{name}"
        if not isinstance(name, str) or not _TOOL_NAME_RE.fullmatch(name):
            raise TemplateError(f"{where}: a tool's name in lower-case letters and '_'")
        if not isinstance(roles, list) or not roles:
            raise TemplateError(f"{where}: a list of the registry roles the tool writes")
        try:
            out[name] = frozenset(RegistryRole(role) for role in roles)
        except ValueError:
            raise TemplateError(f"{where}: roles are {[r.value for r in RegistryRole]}, not {roles}") from None
    return out


def _joined(texts: Sequence[str]) -> str:
    return "\n\n".join(text for text in texts if text.strip())


@dataclass(frozen=True)
class ModulePackage:
    """One module as shipped: its spec, its agent and fold rule texts, and its skeleton (relative path -> text)."""

    spec: ModuleSpec
    agent_text: str = ""
    fold_text: str = ""
    skeleton: Mapping[str, str] = dataclass_field(default_factory=dict)


@dataclass(frozen=True)
class ProjectPackages:
    """Every type and module package loaded at startup, by type and by module name, and the common skill text every
    type's procedure carries after its own."""

    types: Mapping[ProjectType, TypePackage]
    modules: Mapping[str, ModulePackage]
    common_text: str = ""
    registered_coaching_types: FrozenSet[ProjectType] = frozenset()   # module docstring; composition sets it
    coaching_text: str = ""                                           # module docstring; a registered coaching type's
    default_executions: Mapping[ProjectType, ProjectExecutionSetting] = dataclass_field(default_factory=dict)   # module docstring
    general_execution: Optional[ProjectExecutionSetting] = None    # module docstring

    def default_execution(self, project_type: Union[ProjectType, str]) -> Optional[ProjectExecutionSetting]:
        """The setting a new project of the type starts on; None: the type has none of its own, or is unknown."""
        try:
            return self.default_executions.get(ProjectType(project_type))
        except ValueError:
            return None

    def policy(self, project_type: Union[ProjectType, str]) -> ProjectPolicy:
        """The type's policy (`policy:` of its template.yaml); the default for a type that writes none, or is unknown."""
        pack = self._pack(project_type)
        return pack.policy if pack is not None else ProjectPolicy()

    def type_tool_roles(self) -> Mapping[RegistryRole, str]:
        """Each registry role a type's own record tool writes, with that tool, over every loaded type (module
        docstring). TemplateError when a type's tool takes a general tool's name or role, or two tools claim a role."""
        general_roles = {role: tool for tool, roles in GENERAL_TOOL_ROLES.items() for role in roles}
        by_role: Dict[RegistryRole, str] = {}
        for project_type, package in self.types.items():
            for tool, roles in package.tool_roles.items():
                where = f"types/{project_type.value}: tools.{tool}"
                if tool in GENERAL_TOOL_ROLES:
                    raise TemplateError(f"{where}: {tool!r} is a general record tool")
                for role in sorted(roles, key=lambda r: r.value):
                    if role in general_roles:
                        raise TemplateError(f"{where}: the {general_roles[role]} tool writes {role.value!r}")
                    if by_role.setdefault(role, tool) != tool:
                        raise TemplateError(f"{where}: the {by_role[role]} tool writes {role.value!r} already")
        return by_role

    def coaching_types(self) -> FrozenSet[str]:
        """The loaded types whose pack says `coaching: true`, by value."""
        return frozenset(t.value for t, package in self.types.items() if package.pack.coaching)

    def coaching_refusal(self, project_type: Union[ProjectType, str]) -> Optional[str]:
        """Why a project of `project_type` may be neither created nor reopened now: a coaching type whose programme is
        not registered. None for any other type, a registered one, or an unknown one (refused elsewhere)."""
        pack = self._pack(project_type)
        if pack is None or not pack.coaching or pack.project_type in self.registered_coaching_types:
            return None
        return (f"{pack.project_type.value} is a coaching type whose programme is not registered in this build, so no "
                f"{pack.project_type.value} project is created or reopened")

    def is_coaching(self, project_type: Union[ProjectType, str]) -> bool:
        """The type's pack says `coaching: true`; False for an unknown type."""
        pack = self._pack(project_type)
        return pack is not None and pack.coaching

    def keeps_mode(self, project_type: Union[ProjectType, str]) -> bool:
        """The type's programme keeps the project's mode (`mode_owner`); False for an unknown type."""
        pack = self._pack(project_type)
        return pack is not None and pack.mode_owner is not None

    def starting_mode_problem(self, project_type: str, mode: Optional[str]) -> Optional[str]:
        """Why a project of the type may not be created in `mode` (`mode_problem`), or None: a type whose programme
        keeps the mode needs none."""
        return None if mode is None and self.keeps_mode(project_type) else mode_problem(project_type, mode)

    def mode_refusal(self, project_type: Union[ProjectType, str]) -> Optional[str]:
        """Why the mode of a project of `project_type` is never changed by a command or a proposal: its programme keeps
        it (`mode_owner`). None when the type has no mode owner, or is unknown."""
        pack = self._pack(project_type)
        if pack is None or pack.mode_owner is None:
            return None
        return f"this project's mode is kept by its {pack.mode_owner} programme, never set by a command or a proposal"

    def _pack(self, project_type: Union[ProjectType, str]) -> Optional[TypePack]:
        try:
            package = self.types.get(ProjectType(project_type))
        except ValueError:
            package = None
        return package.pack if package is not None else None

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

    def modules_for(self, project_type: Union[ProjectType, str, None]) -> Tuple[str, ...]:
        """The names of the built modules a project of the type takes (`module_refused`, the rule `compose` refuses by),
        sorted; every module for None or an unknown type."""
        pack = self._pack(project_type) if project_type is not None else None
        return tuple(name for name in sorted(self.modules)
                     if pack is None or not module_refused(pack.project_type, name))

    def module_package(self, name: str) -> ModulePackage:
        """The package of a module; TemplateError naming the known modules when there is none."""
        package = self.modules.get(name)
        if package is None:
            raise TemplateError(f"modules: no module {name!r}; known: {sorted(self.modules)}")
        return package

    def compose(self, name: str, project_type: Union[ProjectType, str],
                modules: Sequence[Tuple[str, Mapping[str, ParamValue]]] = (),
                extra_log_tags: Sequence[str] = ()) -> ProjectTemplate:
        """The template of a project of that type with those modules attached, in order, each with its parameters
        (`extra_log_tags`: tags added to its log's, a family's child types'), each ledger a type's own record tool
        writes carrying that tool (module docstring); TemplateError with the reason when a type or module is unknown or
        the composition is invalid."""
        pack = self.type_package(project_type).pack
        attachments = [ModuleAttachment(self.module_package(module).spec, dict(params)) for module, params in modules]
        template = compose_template(name, pack, attachments, extra_log_tags=extra_log_tags)
        tools = self.type_tool_roles()
        if not any(ledger.role in tools for ledger in template.ledgers):
            return template
        return replace(template, ledgers=tuple(
            replace(ledger, tool=tools[ledger.role]) if ledger.role is not None and ledger.role in tools else ledger
            for ledger in template.ledgers))

    def compose_child(self, name: str, project_type: Union[ProjectType, str]) -> ProjectTemplate:
        """The template of a subproject's state file of that type (`compose_child_template`); TemplateError as
        `compose`."""
        return compose_child_template(name, self.type_package(project_type).pack)

    def registry_paths(self, project_type: Union[ProjectType, str],
                       modules: Sequence[Tuple[str, Mapping[str, ParamValue]]] = ()
                       ) -> Tuple[Tuple[str, ...], Tuple[Tuple[str, ...], ...]]:
        """The registry files of a project, relative to its folder, as its composed template resolves them: the type's
        own, then each module's in attach order (a catalogue's `{kind}.md` filled from its parameters). The template
        lists the type's registries first and each module's after them in attach order, so the split follows the
        count each package declares. TemplateError as `compose`."""
        ledgers = self.compose("registries", project_type, modules).ledgers
        at = len(self.type_package(project_type).pack.ledgers)
        own = tuple(ledger.path for ledger in ledgers[:at])
        per_module: List[Tuple[str, ...]] = []
        for module, _params in modules:
            count = len(self.module_package(module).spec.ledgers)
            per_module.append(tuple(ledger.path for ledger in ledgers[at:at + count]))
            at += count
        return own, tuple(per_module)

    def module_headings(self) -> FrozenSet[str]:
        """Every `state.md` heading a module brings: its own sections, and Due when it brings that. A section of one of
        these headings that a project's template does not hold is left over from a detached module, and the next fold
        drops it (`apply_fold`'s `dropped_headings`)."""
        headings = {s.heading for package in self.modules.values() for s in package.spec.sections}
        if any(package.spec.brings_due for package in self.modules.values()):
            headings.add(DUE_HEADING)
        return frozenset(headings)

    def type_skill_text(self, project_type: Union[ProjectType, str]) -> str:
        """The type's own skill text alone, without the common text or any module's agent text, and without the leading
        YAML frontmatter block of its SKILL.md (a model reads a text that opens with one as a catalogue skill, not as
        its instruction); the blank lines after the block are trimmed. A text with no frontmatter is returned
        unchanged. A registered coaching type's text is followed by the coaching part: its steps are written on top of
        it. TemplateError when the type is unknown."""
        package = self.type_package(project_type)
        match = _FRONTMATTER_RE.match(package.skill_text.lstrip("\ufeff"))
        text = match.group(2).lstrip("\r\n") if match else package.skill_text
        coaching = self._coaching_part(package)
        return _joined([text, coaching]) if coaching else text

    def _coaching_part(self, package: TypePackage) -> str:
        """What every coaching step shares, for a registered coaching type; "" for every other type."""
        pack = package.pack
        return self.coaching_text if pack.coaching and pack.project_type in self.registered_coaching_types else ""

    def skill_text(self, project_type: Union[ProjectType, str], module_names: Sequence[str] = ()) -> str:
        """The project block's procedure: the type's skill text (it opens the room, so it comes first), then a
        registered coaching type's coaching part, then the common text, then the agent text of each distinct module in
        the order it was first attached (a catalogue attached twice has one text: it covers one catalogue or several);
        empty texts are skipped, the rest joined by a blank line. A function of the loaded texts alone, so the block is the same on every rebuild. TemplateError when
        the type or a module is unknown."""
        package = self.type_package(project_type)
        texts = [package.skill_text, self._coaching_part(package), self.common_text]
        seen: List[str] = []
        for name in module_names:
            if name not in seen:
                seen.append(name)
                texts.append(self.module_package(name).agent_text)
        return _joined(texts)
