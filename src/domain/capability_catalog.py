"""
The capability catalog as structured content: one `Feature` per thing the assistant can do, saying what it is, where
it is switched on in the Cabinet, which chat commands belong to it and which part of the user guide explains how to
work with it. The help agent sends the rendered catalog, then the guide, in one answer; the model answers from both.
The catalog says what exists; "how to work with it" lives only in the guide (`src/domain/user_guide.py`), and a
feature points there by a guide target (`section` or `section/subsection`, the guide's own `to` form), resolved
against the guide when the catalog is rendered, so a broken reference fails at import, never in an answer.

The content lives in `src/locales/capability_catalog_en.py` (English: only the model reads it). The module keeps its
two classes together on purpose (one content model with its renderer), a deliberate waiver of the
one-public-class-per-file convention.
"""
import re
from dataclasses import dataclass

from .user_guide import UserGuide

# A feature id: lowercase ASCII letters, digits and hyphens.
_FEATURE_ID = re.compile(r"^[a-z0-9-]+$")


@dataclass(frozen=True)
class Feature:
    """One capability. `what` holds one fact per line. `where` holds Cabinet paths without the Cabinet word, in the
    form `Settings → Connections → Gmail` (English labels, a label with a comma in double quotes). `commands` holds
    `$` command lines exactly as the user types them. `guide` holds guide targets. `intents` names the manifest
    intents that carry the feature out; it is not rendered."""
    id: str
    title: str
    what: tuple[str, ...]
    where: tuple[str, ...] = ()
    commands: tuple[str, ...] = ()
    guide: tuple[str, ...] = ()
    intents: tuple[str, ...] = ()


@dataclass(frozen=True)
class CapabilityCatalog:
    """The whole catalog. `intro` says what the catalog is for; `cabinet` is the word that starts a Cabinet path;
    the three labels start the rendered where, commands and guide lines (the guide label carries its own
    punctuation, since it leads into the guide places)."""
    title: str
    intro: str
    cabinet: str
    where_label: str
    commands_label: str
    guide_label: str
    features: tuple[Feature, ...]

    def __post_init__(self) -> None:
        seen: set[str] = set()
        for feature in self.features:
            if not _FEATURE_ID.match(feature.id):
                raise ValueError(f"CapabilityCatalog: the feature id {feature.id!r} is not [a-z0-9-]+")
            if feature.id in seen:
                raise ValueError(f"CapabilityCatalog: the feature id {feature.id!r} repeats")
            if not feature.what:
                raise ValueError(f"CapabilityCatalog: the feature {feature.id!r} says nothing")
            seen.add(feature.id)


def guide_place(guide: UserGuide, to: str) -> str:
    """`<section topic>` or `<section topic> › <subsection title>` for a guide target; ValueError when the target
    names nothing in the guide."""
    found = guide.target(to)
    if found is None:
        raise ValueError(f"CapabilityCatalog: the guide target {to!r} does not exist in the {guide.language} guide")
    section, subsection = found
    return f"{section.topic} › {subsection.title}" if subsection is not None else section.topic


def render_markdown(catalog: CapabilityCatalog, guide: UserGuide) -> str:
    """The catalog as chat Markdown: the title and the intro, then per feature its title, one bullet per fact, and the
    where, commands and guide lines when the feature has them; features are separated by `---`."""
    blocks = [f"*{catalog.title}*\n\n{catalog.intro}"]
    for feature in catalog.features:
        lines = [f"*{feature.title}*"]
        lines.extend(f"- {fact}" for fact in feature.what)
        if feature.where:
            lines.append(f"{catalog.where_label}: "
                         + "; ".join(f"{catalog.cabinet} → {path}" for path in feature.where))
        if feature.commands:
            lines.append(f"{catalog.commands_label}: " + ", ".join(f"`{command}`" for command in feature.commands))
        if feature.guide:
            lines.append(f"{catalog.guide_label} " + "; ".join(guide_place(guide, to) for to in feature.guide))
        blocks.append("\n".join(lines))
    return "\n\n---\n\n".join(blocks)
