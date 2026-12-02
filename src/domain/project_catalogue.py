"""The catalogue of project types and modules the projects specialist proposes from (alek-ops design
`project_conversational_management.md`, "Mechanism"; PROJECT_CHANNELS_RFC §5.7).

The owner describes the work; the specialist proposes a type and modules with a reason for each. It can only propose
what is built, and it must not invent a module's purpose or parameters, so code writes the catalogue from the loaded
packages: each type with its purpose (the `description` of its `SKILL.md` front matter), the heading of its owner-only
section and how that section starts in the skeleton (the Brief the specialist drafts fills it), and the catalogues it
expects; each module with its purpose (the first paragraph of its `AGENT.md`) and its parameters (`module.yaml`). A type
of the vocabulary with no package (Work, Case) is named as not built, so the specialist says so and proposes the nearest
built one instead of a type that cannot be created.

Public interface:
    package_purpose(text) -> str                 a package text's purpose line
    section_text(text, heading) -> str?          the body of a `## heading` section of a markdown text
    render_catalogue(packages) -> str            the catalogue as the specialist reads it
"""
from __future__ import annotations

from typing import List, Optional

from .project_composition import ModuleSpec
from .project_packages import ProjectPackages, TypePackage
from .project_template import ProjectType

_STATE_FILE = "state.md"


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


def _type_lines(name: str, package: TypePackage) -> List[str]:
    pack = package.pack
    purpose = package_purpose(package.skill_text) or "no purpose stated"
    lines = [f"- type {name}: {purpose}"]
    start = section_text(package.skeleton.get(_STATE_FILE, ""), pack.brief_heading)
    shape = f", which starts as: {' | '.join(start.splitlines())}" if start else ""
    lines.append(f"  Its owner-only section is '{pack.brief_heading}'{shape}.")
    if pack.catalogues:
        kinds = ", ".join(f"{kind}: {prefix}" for kind, prefix in sorted(pack.catalogues.items()))
        lines.append(f"  When the work needs a catalogue of one of these kinds, give the catalogue module that kind; its "
                     f"ids then take the fixed prefix: {kinds}.")
    return lines


def _parameters(spec: ModuleSpec) -> str:
    if not spec.parameters:
        return "no parameters"
    parts = []
    for p in spec.parameters:
        notes = [n for n, on in (("required", p.required), ("a list of values", p.is_list)) if on]
        parts.append(f"{p.name} ({', '.join(notes)})" if notes else p.name)
    return "parameters: " + ", ".join(parts)


def render_catalogue(packages: ProjectPackages) -> str:
    """Every built type and module (module docstring), sorted by name, then the types not built yet."""
    lines = ["Project types:"]
    for project_type in sorted(packages.types, key=lambda t: t.value):
        lines.extend(_type_lines(project_type.value, packages.types[project_type]))
    lines.append("Modules (any number, attached to any type):")
    for name in sorted(packages.modules):
        package = packages.modules[name]
        purpose = package_purpose(package.agent_text) or "no purpose stated"
        lines.append(f"- module {name}: {purpose} It takes {_parameters(package.spec)}.")
    unbuilt = sorted(t.value for t in ProjectType if t not in packages.types)
    if unbuilt:
        lines.append(f"Not built yet, so never proposed: the types {', '.join(unbuilt)}.")
    return "\n".join(lines)
