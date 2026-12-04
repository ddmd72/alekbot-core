"""
The user guide "how to work with the bot" as structured content: one source per language, rendered three ways (the
chat Markdown file, the bot's help answer and the Cabinet web page), so the three never drift apart. This module holds
the content model, the Markdown renderer and the JSON-dict serializer; the texts themselves live in
`src/locales/user_guide/`. A text field may use only two inline marks, `**bold**` and `` `code` ``: the web page
renders exactly that subset. A section may be split into subsections (`GuideSubsection`, each linkable as
`#<section-id>/<subsection-id>`), with one optional level of unlinked group labels (`GuideGroup`) over consecutive
subsections; the guide also carries a "Start here" path, quick answers and the common commands, every link checked
against the guide's own ids when the guide is built. The module keeps its block and structure classes together on
purpose (one closed content model), a deliberate waiver of the one-public-class-per-file convention.
"""
import re
from dataclasses import dataclass, fields, is_dataclass
from typing import Any, ClassVar, Iterator, Optional, Union

# The anchor of the projects section: `$project help` links the guide's page at it.
PROJECTS_SECTION_ID = "projects"

# The fixed ASCII anchors of the guide's sections, identical in every language and in this order.
SECTION_IDS: tuple[str, ...] = (
    "why", "connect", "memory", "chats", PROJECTS_SECTION_ID, "skills", "workspace", "cases", "workers", "search", "improve", "commands",
)


def _check_width(headers: tuple[str, ...], rows: tuple[tuple[str, ...], ...], what: str) -> None:
    for row in rows:
        if len(row) != len(headers):
            raise ValueError(f"{what}: a row has {len(row)} cells, the headers {len(headers)}")


def _check_headers(headers: tuple[str, ...], count: int, what: str) -> None:
    if len(headers) != count:
        raise ValueError(f"{what}: needs {count} headers, got {len(headers)}")


@dataclass(frozen=True)
class Paragraph:
    kind: ClassVar[str] = "paragraph"
    text: str


@dataclass(frozen=True)
class Bullets:
    kind: ClassVar[str] = "bullets"
    items: tuple[str, ...]


@dataclass(frozen=True)
class Steps:
    """A numbered list: the order is the point."""
    kind: ClassVar[str] = "steps"
    items: tuple[str, ...]


@dataclass(frozen=True)
class Table:
    kind: ClassVar[str] = "table"
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]

    def __post_init__(self) -> None:
        _check_width(self.headers, self.rows, "Table")


@dataclass(frozen=True)
class PlaceCard:
    """One place where the bot keeps something: what it holds, how long, who writes there."""
    name: str
    holds: str
    lifetime: str
    writer: str
    emoji: str


@dataclass(frozen=True)
class PlaceCards:
    """The "where things are kept" table; headers: place, what is there, how long it lives, who writes there."""
    kind: ClassVar[str] = "place_cards"
    headers: tuple[str, ...]
    cards: tuple[PlaceCard, ...]

    def __post_init__(self) -> None:
        _check_headers(self.headers, 4, "PlaceCards")


@dataclass(frozen=True)
class SignalCard:
    """A sign that the flow can improve and what to suggest to the bot. `phrase` is the exact words to copy and send
    when the suggestion is such a phrase; None when the suggestion is an action (wait, open the Cabinet)."""
    signal: str
    suggestion: str
    phrase: Optional[str] = None


@dataclass(frozen=True)
class SignalCards:
    kind: ClassVar[str] = "signal_cards"
    headers: tuple[str, ...]
    cards: tuple[SignalCard, ...]

    def __post_init__(self) -> None:
        _check_headers(self.headers, 2, "SignalCards")


@dataclass(frozen=True)
class Command:
    """`command` is the literal command line (no backticks), identical in every language."""
    command: str
    description: str


@dataclass(frozen=True)
class CommandList:
    kind: ClassVar[str] = "command_list"
    headers: tuple[str, ...]
    commands: tuple[Command, ...]

    def __post_init__(self) -> None:
        _check_headers(self.headers, 2, "CommandList")


@dataclass(frozen=True)
class CaseDiagram:
    """The case drawing: the case file in the centre, three sources pointing at it (the skill from above, a chat from
    the left, a reminder from the right), each arrow with its label (`*_edge`)."""
    kind: ClassVar[str] = "case_diagram"
    title: str
    center_title: str
    center_lines: tuple[str, ...]
    skill_title: str
    skill_note: str
    skill_edge: str
    chat_title: str
    chat_lines: tuple[str, ...]
    chat_edge: str
    reminder_title: str
    reminder_lines: tuple[str, ...]
    reminder_edge: str


GuideBlock = Union[Paragraph, Bullets, Steps, Table, PlaceCards, SignalCards, CommandList, CaseDiagram]


# A subsection id: lowercase ASCII letters, digits and hyphens, the same in every language.
_SUBSECTION_ID = re.compile(r"^[a-z0-9-]+$")


@dataclass(frozen=True)
class GuideSubsection:
    """A linkable part of a section: its address is `#<section-id>/<subsection-id>`."""
    id: str
    title: str
    blocks: tuple[GuideBlock, ...]


@dataclass(frozen=True)
class GuideGroup:
    """An unlinked label over consecutive subsections; it holds no blocks of its own."""
    title: str
    subsections: tuple[GuideSubsection, ...]

    def __post_init__(self) -> None:
        if not self.subsections:
            raise ValueError(f"GuideGroup {self.title!r}: a group needs at least one subsection")


GuidePart = Union[GuideSubsection, GuideGroup]


@dataclass(frozen=True)
class GuideSection:
    """`summary` is the section's "In short" text. `blocks` is the whole body of a flat section and the intro before
    the first part of a split one; `parts` holds its subsections and groups in reading order."""
    id: str
    emoji: str
    title: str
    summary: str
    blocks: tuple[GuideBlock, ...]
    parts: tuple[GuidePart, ...] = ()

    def subsections(self) -> tuple[GuideSubsection, ...]:
        """Every subsection in reading order, the ones inside a group included."""
        found: list[GuideSubsection] = []
        for part in self.parts:
            found.extend(part.subsections if isinstance(part, GuideGroup) else (part,))
        return tuple(found)

    @property
    def topic(self) -> str:
        """The section's short name: its title before the first colon."""
        return self.title.split(":", 1)[0].strip()


@dataclass(frozen=True)
class GuideLink:
    """One "Start here" step; `to` is `<section-id>` or `<section-id>/<subsection-id>`."""
    to: str
    title: str
    text: str


@dataclass(frozen=True)
class QuickAnswer:
    """One "I want to…" card: a short answer and the place that explains it (`to`, as in `GuideLink`)."""
    to: str
    question: str
    answer: str


@dataclass(frozen=True)
class GuideChrome:
    """Labels of the web page and the chat file; `file_link_line` carries a `{url}` placeholder, `found` a `{n}` (the
    number of search results) and `nothing_found` a `{q}` (the query); the page substitutes the last two."""
    back_to_cabinet: str
    contents: str
    copy: str
    copied: str
    file_link_line: str
    home: str
    search: str
    lead: str
    start_here: str
    i_want: str
    all_sections: str
    in_short: str
    on_this_page: str
    common_commands: str
    expand_all: str
    collapse_all: str
    previous: str
    next: str
    found: str
    quick_answer: str
    nothing_found: str
    ask_bot: str
    copy_question: str
    try_shorter: str


@dataclass(frozen=True)
class UserGuide:
    """The whole guide of one language. It is built only if every subsection id is well-formed and unique within its
    section, every `to` names an existing section or subsection, and every common command is the command of a
    `CommandList` entry in the guide."""
    language: str
    title: str
    sections: tuple[GuideSection, ...]
    chrome: GuideChrome
    start: tuple[GuideLink, ...]
    quick_answers: tuple[QuickAnswer, ...]
    common_commands: tuple[str, ...]

    def __post_init__(self) -> None:
        for section in self.sections:
            _check_subsection_ids(section)
        for to in [link.to for link in self.start] + [answer.to for answer in self.quick_answers]:
            if self.target(to) is None:
                raise ValueError(f"UserGuide {self.language}: the link target {to!r} does not exist")
        known = {c.command for block in _all_blocks(self) if isinstance(block, CommandList) for c in block.commands}
        for command in self.common_commands:
            if command not in known:
                raise ValueError(f"UserGuide {self.language}: the common command {command!r} is in no command list")

    def target(self, to: str) -> Optional[tuple[GuideSection, Optional[GuideSubsection]]]:
        """The section, and the subsection when there is one, that `to` names; None when it names nothing."""
        section_id, _, subsection_id = to.partition("/")
        section = next((s for s in self.sections if s.id == section_id), None)
        if section is None:
            return None
        if not subsection_id:
            return section, None
        subsection = next((sub for sub in section.subsections() if sub.id == subsection_id), None)
        return (section, subsection) if subsection is not None else None


def _check_subsection_ids(section: GuideSection) -> None:
    seen: set[str] = set()
    for subsection in section.subsections():
        if not _SUBSECTION_ID.match(subsection.id):
            raise ValueError(f"GuideSection {section.id}: the subsection id {subsection.id!r} is not [a-z0-9-]+")
        if subsection.id in seen:
            raise ValueError(f"GuideSection {section.id}: the subsection id {subsection.id!r} repeats")
        seen.add(subsection.id)


def _all_blocks(guide: UserGuide) -> Iterator[GuideBlock]:
    for section in guide.sections:
        yield from section.blocks
        for subsection in section.subsections():
            yield from subsection.blocks


def _target_name(guide: UserGuide, to: str) -> str:
    """`<emoji> <section topic>`, then ` › <subsection title>` when `to` names a subsection."""
    found = guide.target(to)
    if found is None:  # never for a built guide: `__post_init__` checked every `to`
        raise ValueError(f"UserGuide {guide.language}: the link target {to!r} does not exist")
    section, subsection = found
    name = f"{section.emoji} {section.topic}"
    return f"{name} › {subsection.title}" if subsection is not None else name


def render_markdown(guide: UserGuide, page_url: Optional[str] = None) -> str:
    """The guide as one GitHub Markdown document: the title, "Start here" and "I want to…" with their targets, then
    each section with its "In short" line, its intro blocks and its subsections (`###`; a group is `###` over its
    subsections at `####`); with `page_url`, the last line links the web page."""
    parts: list[str] = [f"# {guide.title}"]
    if guide.start:
        parts.append(f"## {guide.chrome.start_here}")
        parts.append("\n".join(f"{n}. **{link.title}** — {link.text} (→ {_target_name(guide, link.to)})"
                               for n, link in enumerate(guide.start, start=1)))
    if guide.quick_answers:
        parts.append(f"## {guide.chrome.i_want}")
        parts.append("\n".join(f"- **{qa.question}** — {qa.answer} (→ {_target_name(guide, qa.to)})"
                               for qa in guide.quick_answers))
    for section in guide.sections:
        parts.append(f"## {section.emoji} {section.title}")
        parts.append(f"**{guide.chrome.in_short}:** {section.summary}")
        parts.extend(_render_block(block) for block in section.blocks)
        for part in section.parts:
            if isinstance(part, GuideGroup):
                parts.append(f"### {part.title}")
                for subsection in part.subsections:
                    parts.extend(_render_subsection(subsection, "####"))
            else:
                parts.extend(_render_subsection(part, "###"))
    if page_url:
        parts.append(guide.chrome.file_link_line.format(url=page_url))
    return "\n\n".join(parts) + "\n"


def guide_to_dict(guide: UserGuide) -> dict[str, Any]:
    """A JSON-ready dict of the whole guide; every block carries its `kind`, and so does every part of a section
    (`subsection` or `group`)."""
    return {
        "language": guide.language,
        "title": guide.title,
        "chrome": _to_json(guide.chrome),
        "start": _to_json(guide.start),
        "quick_answers": _to_json(guide.quick_answers),
        "common_commands": list(guide.common_commands),
        "sections": [
            {"id": s.id, "emoji": s.emoji, "title": s.title, "summary": s.summary,
             "blocks": [_block_to_dict(b) for b in s.blocks], "parts": [_part_to_dict(p) for p in s.parts]}
            for s in guide.sections
        ],
    }


def _render_subsection(subsection: GuideSubsection, heading: str) -> list[str]:
    return [f"{heading} {subsection.title}"] + [_render_block(block) for block in subsection.blocks]


def _subsection_to_dict(subsection: GuideSubsection) -> dict[str, Any]:
    return {"kind": "subsection", "id": subsection.id, "title": subsection.title,
            "blocks": [_block_to_dict(b) for b in subsection.blocks]}


def _part_to_dict(part: GuidePart) -> dict[str, Any]:
    if isinstance(part, GuideGroup):
        return {"kind": "group", "title": part.title,
                "subsections": [_subsection_to_dict(sub) for sub in part.subsections]}
    return _subsection_to_dict(part)


def _block_to_dict(block: GuideBlock) -> dict[str, Any]:
    data: dict[str, Any] = {"kind": block.kind}
    data.update(_to_json(block))
    return data


def _to_json(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: _to_json(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, (tuple, list)):
        return [_to_json(v) for v in value]
    return value


def _pipe_table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(" --- " for _ in headers) + "|"]
    lines.extend("| " + " | ".join(row) + " |" for row in rows)
    return "\n".join(lines)


def _render_block(block: GuideBlock) -> str:
    if isinstance(block, Paragraph):
        return block.text
    if isinstance(block, Bullets):
        return "\n".join(f"- {item}" for item in block.items)
    if isinstance(block, Steps):
        return "\n".join(f"{n}. {item}" for n, item in enumerate(block.items, start=1))
    if isinstance(block, Table):
        return _pipe_table(block.headers, list(block.rows))
    if isinstance(block, PlaceCards):
        return _pipe_table(block.headers, [(f"{c.emoji} {c.name}", c.holds, c.lifetime, c.writer)
                                           for c in block.cards])
    if isinstance(block, SignalCards):
        return _pipe_table(block.headers, [(c.signal, c.suggestion) for c in block.cards])
    if isinstance(block, CommandList):
        return _pipe_table(block.headers, [(f"`{c.command}`", c.description) for c in block.commands])
    return _render_diagram(block)


def _render_diagram(d: CaseDiagram) -> str:
    """The drawing as text: the title, one bullet per arrow into the centre, then the centre's own lines."""
    arrows = [
        f"- {d.skill_title} ({d.skill_note}) → {d.center_title}: {d.skill_edge}",
        f"- {d.chat_title} ({'; '.join(d.chat_lines)}) → {d.center_title}: {d.chat_edge}",
        f"- {d.reminder_title} ({'; '.join(d.reminder_lines)}) → {d.center_title}: {d.reminder_edge}",
    ]
    center = [f"**{d.center_title}**"] + [f"- {line}" for line in d.center_lines]
    return "\n\n".join([f"**{d.title}**", "\n".join(arrows), "\n".join(center)])
