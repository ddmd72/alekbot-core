"""The catalogue of project types and modules the projects specialist proposes from (alek-ops design
`project_conversational_management.md`, "Mechanism"; PROJECT_CHANNELS_RFC §5.7).

The owner describes the work; the specialist proposes a type and modules with a reason for each. It can only propose
what is built, and it must not invent a module's purpose or parameters, so code writes the catalogue from the loaded
packages: each type with its purpose (the `description` of its `SKILL.md` front matter), the heading of its owner-only
section and how that section starts in the skeleton (the Brief the specialist drafts fills it), the model setting its
new projects start on when the type has one of its own, what a coaching type is proposed with, the modules a new
project of it is created with (never proposed again) and the catalogue kinds it suggests; each module with its purpose
(the first paragraph of its `AGENT.md`) and its parameters (`module.yaml`). A type of the vocabulary with no package
(Work, Case) is named as not built, so the specialist says so and proposes the nearest built one instead of a type that
cannot be created.

Public interface:
    package_purpose(text) -> str                 a package text's purpose line
    section_text(text, heading) -> str?          the body of a `## heading` section of a markdown text
    programme_subject(packages, type) -> str?    the Brief field a coaching type is proposed by (None: not one)
    render_catalogue(packages, project_type_here) -> str   the catalogue as the specialist reads it; the type is that of
                                                 the project whose channel the turn is in
"""
from __future__ import annotations

from typing import List, Mapping, Optional

from .moment_vocabulary import MODES
from .project import ProjectExecutionSetting
from .project_composition import ModuleSpec, ParamValue
from .project_mode import modes_of
from .project_packages import ProjectPackages, TypePackage
from .project_template import ProjectType

_STATE_FILE = "state.md"
_KIND_PARAM = "kind"


def package_purpose(text: str) -> str:
    """The purpose a package states: the `description:` of a front matter block when the text opens with one (a
    `SKILL.md`), else the first paragraph after the `#` heading (an `AGENT.md`), joined into one line; "" when the text
    states none."""
    lines = text.splitlines()
    if lines[:1] == ["---"]:
        for line in lines[1:]:
            if line.strip() == "---":
                break
            key, sep, value = line.partition(":")
            if sep and key.strip() == "description":
                return value.strip()
        return ""
    paragraph: List[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("#"):
            if paragraph:
                break
            continue
        if not stripped:
            if paragraph:
                break
            continue
        paragraph.append(stripped)
    return " ".join(paragraph)


def section_text(text: str, heading: str) -> Optional[str]:
    """The lines under `## heading` up to the next `## ` line, without surrounding blank lines; None when absent."""
    lines = text.splitlines()
    try:
        start = lines.index(f"## {heading}") + 1
    except ValueError:
        return None
    body: List[str] = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        body.append(line)
    return "\n".join(body).strip("\n")


# Why a type's modes are listed and what a mode does, then the tests that choose one, one text per type that has modes
# (a type of `MODE_DIMENSION.groups` without its text fails at render, so a new type with modes gets its tests here).
_MODES_EXPLAINED = (
    "A mode says how the work of a project of this type is run now; the model that leads the project is pointed to "
    "the playbook entries written for the mode in force, so a project of this type is created with one, and a later "
    "change is proposed on its own when the work shows it.")
_MODE_TESTS: Mapping[str, str] = {
    "goal": (
        "Choose by two tests read against the owner's words. Is the result clear: can it be stated as something he "
        "could check without you, and do the people with a say agree on it? Is a way to it known? A test the "
        "words leave open counts as not passed, so a goal whose result cannot yet be written as something to check "
        "starts in goal-shaping, or in goal-mapping when the way is unknown too."),
    "area": (
        "Choose by one test read against the owner's words: does he keep a standard here, concrete enough to check "
        "(area-standard), or does he follow a topic with no standard to keep (area-topic)? When his words leave it "
        "open, area-topic: a standard is proposed later as a move to standard mode."),
}


# What a coaching type is proposed with. Its programme opens the project with a talk of its own; a
# proposal that settled everything would ask the owner twice and bind the project by a guess of the specialist's.
_PROGRAMME = (
    "A project of this type is led by a programme that begins with an acquaintance in the project's own channel: there "
    "it asks the owner, step by step, for his reasons, his level, his days and his goals, and judges for itself what "
    "it can. So the proposal needs one thing from him, the {subject}: when his words do not name it, your note asks "
    "for that alone, and nothing else is asked before the project exists. The {heading} binds every later session, and "
    "here a guess of yours would stand in the place of an answer he has not given yet, so the rule to fill the other "
    "fields with your proposal does not hold for this type: a field he said nothing about is '-'. What he did say "
    "besides the {subject} (why, how much he can already do, when he has time) goes under the field it fits best, in "
    "his own words and nothing added, and the acquaintance starts from it.")
_PROGRAMME_MODE = (
    "Its mode is set by the programme once it knows him: leave mode and mode_reason out.")


def programme_subject(packages: ProjectPackages, project_type: str) -> Optional[str]:
    """The first field of a coaching type's owner-only section, what a project of it is about (Learning's: the
    language); None for any other type, and for one whose section has no fields."""
    if not packages.is_coaching(project_type):
        return None
    package = packages.type_package(project_type)
    start = section_text(package.skeleton.get(_STATE_FILE, ""), package.pack.brief_heading) or ""
    name, sep, _ = start.partition(":")
    return name.strip() if sep and "\n" not in name else None


def _type_lines(name: str, package: TypePackage, execution: Optional[ProjectExecutionSetting] = None,
                subject: Optional[str] = None) -> List[str]:
    pack = package.pack
    purpose = package_purpose(package.skill_text) or "no purpose stated"
    lines = [f"- type {name}: {purpose}"]
    start = section_text(package.skeleton.get(_STATE_FILE, ""), pack.brief_heading)
    shape = f", which starts as: {' | '.join(start.splitlines())}" if start else ""
    lines.append(f"  Its owner-only section is '{pack.brief_heading}'{shape}.")
    if start:
        # The shape is joined into one line to fit the catalogue; a proposal copying that layout came out unreadable.
        lines.append(f"  ' | ' only separates the fields here. In the {pack.brief_heading} each field starts its own "
                     f"line with its name, in this order, and its content may run over several lines, several "
                     f"items listed one per line.")
    if subject is not None:
        lines.append("  " + _PROGRAMME.format(subject=subject.lower(), heading=pack.brief_heading))
    started = {params.get(_KIND_PARAM) for _, params in pack.start_modules}
    if execution is not None:
        effort = f", thinking effort {execution.thinking_effort}" if execution.thinking_effort else ""
        lines.append(f"  The owner chose a model for this type, in place of the general default for project work: a new "
                     f"project of it starts from provider {execution.provider}, tier {execution.tier.value}{effort}.")
    if pack.start_modules:
        modules = "; ".join(_start_module(name, params) for name, params in pack.start_modules)
        lines.append(f"  A new project of this type is created with these modules already attached, so a proposal of "
                     f"a new one leaves them out: {modules}.")
    suggested = {kind: prefix for kind, prefix in pack.catalogues.items() if kind not in started}
    if suggested:
        kinds = ", ".join(f"{kind}: {prefix}" for kind, prefix in sorted(suggested.items()))
        lines.append(f"  When the work needs a catalogue of one of these kinds, give the catalogue module that kind; its "
                     f"ids then take the fixed prefix: {kinds}.")
    own = modes_of(name)
    if own and pack.mode_owner is not None:
        lines.append(f"  {_PROGRAMME_MODE}")
    elif own:
        lines.append(f"  {_MODES_EXPLAINED} {_MODE_TESTS[name]} Its modes:")
        lines.extend(f"  mode {value}: {MODES[value].meaning}" for value in own)
    return lines


def _start_module(name: str, params: Mapping[str, ParamValue]) -> str:
    values = [f"{key} {value if isinstance(value, str) else ', '.join(value)}" for key, value in params.items()]
    return f"{name} ({'; '.join(values)})" if values else name


def _parameters(spec: ModuleSpec) -> str:
    if not spec.parameters:
        return "no parameters"
    parts = []
    for p in spec.parameters:
        notes = [n for n, on in (("required", p.required), ("a list of values", p.is_list)) if on]
        parts.append(f"{p.name} ({', '.join(notes)})" if notes else p.name)
    return "parameters: " + ", ".join(parts)


def render_catalogue(packages: ProjectPackages, project_type_here: Optional[str] = None) -> str:
    """Every built type and module (module docstring), sorted by name, then the types not built yet. In the channel of a
    project (`project_type_here`: its type) the modules are those the project takes (`ProjectPackages.modules_for`)."""
    lines = ["Project types:"]
    for project_type in sorted(packages.types, key=lambda t: t.value):
        lines.extend(_type_lines(project_type.value, packages.types[project_type],
                                 packages.default_execution(project_type),
                                 programme_subject(packages, project_type.value)))
    lines.append("Modules (any number):")
    for name in packages.modules_for(project_type_here):
        package = packages.modules[name]
        purpose = package_purpose(package.agent_text) or "no purpose stated"
        lines.append(f"- module {name}: {purpose} It takes {_parameters(package.spec)}.")
    unbuilt = sorted(t.value for t in ProjectType if t not in packages.types)
    if unbuilt:
        lines.append(f"Not built yet, so never proposed: the types {', '.join(unbuilt)}.")
    return "\n".join(lines)
