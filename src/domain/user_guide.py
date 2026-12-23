"""
The user guide "how to work with the bot" as structured content: one source per language, rendered three ways (the
chat Markdown file, the bot's help answer and the Cabinet web page), so the three never drift apart. This module holds
the content model, the Markdown renderer and the JSON-dict serializer; the texts themselves live in
`src/locales/user_guide/`. A text field may use only two inline marks, `**bold**` and `` `code` ``: the web page
renders exactly that subset. A section may be split into subsections (`GuideSubsection`, each linkable as
`#<section-id>/<subsection-id>`, its `more` blocks folded under a toggle on the page, like a section's own `more`), with one optional level of group
labels (`GuideGroup`) over consecutive subsections; a section made only of groups is read as parts, each group then
carrying an id and a summary and its own page at `#<section-id>/<group-id>`; the first part is the section's "how it
works" and `#<section-id>` opens it. The guide also carries a "Start here" path, quick answers and the common commands, every link checked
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
    "why", "connect", "memory", "chats", "iphone", PROJECTS_SECTION_ID, "skills", "workspace", "cases", "workers", "search",
    "improve", "commands",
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
    when the suggestion is such a phrase; None when the suggestion is an action (wait, open the Cabinet). `to` names
    the place that explains the card (as in `GuideLink`); None when no place does."""
    signal: str
    suggestion: str
    phrase: Optional[str] = None
    to: Optional[str] = None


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


@dataclass(frozen=True)
class ModeCell:
    """One cell of `ModeGrid`: `mode` is the literal mode name (no backticks), identical in every language."""
    mode: str
    title: str
    text: str


@dataclass(frozen=True)
class ModeGrid:
    """The modes of a goal as a 2×2 picture: `rows` are the two states of the result, `columns` the two states of the
    way to it, `cells` the four modes row by row; `note` is the line under the picture."""
    kind: ClassVar[str] = "mode_grid"
    title: str
    rows: tuple[str, ...]
    columns: tuple[str, ...]
    cells: tuple[ModeCell, ...]
    note: str

    def __post_init__(self) -> None:
        if len(self.rows) != 2 or len(self.columns) != 2 or len(self.cells) != 4:
            raise ValueError(f"ModeGrid {self.title!r}: needs 2 rows, 2 columns and 4 cells")


GuideBlock = Union[Paragraph, Bullets, Steps, Table, PlaceCards, SignalCards, CommandList, CaseDiagram, ModeGrid]


# A subsection id: lowercase ASCII letters, digits and hyphens, the same in every language.
_SUBSECTION_ID = re.compile(r"^[a-z0-9-]+$")


@dataclass(frozen=True)
class GuideSubsection:
    """A linkable part of a section: its address is `#<section-id>/<subsection-id>`. `blocks` say what it is for;
    `more` is the rest of its text, which the Markdown prints right after `blocks` and the page folds under a toggle."""
    id: str
    title: str
    blocks: tuple[GuideBlock, ...]
    more: tuple[GuideBlock, ...] = ()


@dataclass(frozen=True)
class GuideGroup:
    """A label over consecutive subsections; it holds no blocks of its own. With an `id` (the subsection id form,
    unique among the section's groups and subsections) it is a part with its own address `#<section-id>/<id>`, and
    `summary` is its lead line under the part's title; without one it is an unlinked label."""
    title: str
    subsections: tuple[GuideSubsection, ...]
    id: Optional[str] = None
    summary: Optional[str] = None

    def __post_init__(self) -> None:
        if not self.subsections:
            raise ValueError(f"GuideGroup {self.title!r}: a group needs at least one subsection")


GuidePart = Union[GuideSubsection, GuideGroup]


@dataclass(frozen=True)
class GuideSection:
    """`summary` is the section's "In short" text. `blocks` is the whole body of a flat section and the intro before
    the first part of a split one; `more` is the rest of that body or intro, which the Markdown prints right after
    `blocks` and the page folds under a toggle (as a subsection's `more`); `parts` holds its subsections and groups in
    reading order."""
    id: str
    emoji: str
    title: str
    summary: str
    blocks: tuple[GuideBlock, ...]
    parts: tuple[GuidePart, ...] = ()
    more: tuple[GuideBlock, ...] = ()

    def subsections(self) -> tuple[GuideSubsection, ...]:
        """Every subsection in reading order, the ones inside a group included."""
        found: list[GuideSubsection] = []
        for part in self.parts:
            found.extend(part.subsections if isinstance(part, GuideGroup) else (part,))
        return tuple(found)

    def groups(self) -> tuple[GuideGroup, ...]:
        """The section's groups in reading order."""
        return tuple(part for part in self.parts if isinstance(part, GuideGroup))

    @property
    def tabbed(self) -> bool:
        """True when the section is made of parts: every part is a group, each with an id and a summary."""
        return bool(self.parts) and all(isinstance(part, GuideGroup) for part in self.parts)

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
    more: str = ""
    less: str = ""


@dataclass(frozen=True)
class UserGuide:
    """The whole guide of one language. It is built only if every subsection and group id is well-formed and unique
    within its section, every group of a section made of parts has an id and a summary, every `to` (a signal card's
    included) names an existing section, subsection or part, and every common command is the command of a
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
        cards = [card.to for block in _all_blocks(self) if isinstance(block, SignalCards) for card in block.cards
                 if card.to is not None]
        for to in [link.to for link in self.start] + [answer.to for answer in self.quick_answers] + cards:
            if self.target(to) is None:
                raise ValueError(f"UserGuide {self.language}: the link target {to!r} does not exist")
        known = {c.command for block in _all_blocks(self) if isinstance(block, CommandList) for c in block.commands}
        for command in self.common_commands:
            if command not in known:
                raise ValueError(f"UserGuide {self.language}: the common command {command!r} is in no command list")

    def target(self, to: str) -> Optional[tuple[GuideSection, Optional[Union[GuideSubsection, GuideGroup]]]]:
        """The section, and the subsection or the part (a group with an id) when there is one, that `to` names; None
        when it names nothing."""
        section_id, _, place_id = to.partition("/")
        section = next((s for s in self.sections if s.id == section_id), None)
        if section is None:
            return None
        if not place_id:
            return section, None
        places: list[Union[GuideSubsection, GuideGroup]] = [g for g in section.groups() if g.id is not None]
        places.extend(section.subsections())
        place = next((p for p in places if p.id == place_id), None)
        return (section, place) if place is not None else None


def _check_subsection_ids(section: GuideSection) -> None:
    """Group ids and subsection ids share one namespace per section: each well-formed and unique. Every group of a
    section made of parts carries an id and a summary."""
    ids = [("group", group.id) for group in section.groups() if group.id is not None]
    ids.extend(("subsection", subsection.id) for subsection in section.subsections())
    seen: set[str] = set()
    for what, place_id in ids:
        if not _SUBSECTION_ID.match(place_id):
            raise ValueError(f"GuideSection {section.id}: the {what} id {place_id!r} is not [a-z0-9-]+")
        if place_id in seen:
            raise ValueError(f"GuideSection {section.id}: the {what} id {place_id!r} repeats")
        seen.add(place_id)
    if section.tabbed:
        for group in section.groups():
            if group.id is None or not (group.summary or "").strip():
                raise ValueError(f"GuideSection {section.id}: the part {group.title!r} needs an id and a summary")


def _all_blocks(guide: UserGuide) -> Iterator[GuideBlock]:
    for section in guide.sections:
        yield from section.blocks
        yield from section.more
        for subsection in section.subsections():
            yield from subsection.blocks
            yield from subsection.more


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
    each section with its "In short" line, its intro blocks, its `more` and its subsections (`###`; a group is `###`,
    then its summary when it has one, over its subsections at `####`), a subsection's `more` right after its blocks; with
    `page_url`, the last line links the web page. A signal card's `to` is a link of the page only."""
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
        parts.extend(_render_block(block) for block in section.blocks + section.more)
        for part in section.parts:
            if isinstance(part, GuideGroup):
                parts.append(f"### {part.title}")
                if part.summary:
                    parts.append(part.summary)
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
        "sections": [_section_to_dict(s) for s in guide.sections],
    }


def _section_to_dict(section: GuideSection) -> dict[str, Any]:
    """`more` appears only when the section has such blocks, as for a subsection."""
    data: dict[str, Any] = {"id": section.id, "emoji": section.emoji, "title": section.title,
                            "summary": section.summary, "blocks": [_block_to_dict(b) for b in section.blocks]}
    if section.more:
        data["more"] = [_block_to_dict(b) for b in section.more]
    data["parts"] = [_part_to_dict(p) for p in section.parts]
    return data


def _render_subsection(subsection: GuideSubsection, heading: str) -> list[str]:
    return [f"{heading} {subsection.title}"] + [_render_block(b) for b in subsection.blocks + subsection.more]


def _subsection_to_dict(subsection: GuideSubsection) -> dict[str, Any]:
    """`more` appears only when the subsection has such blocks."""
    data: dict[str, Any] = {"kind": "subsection", "id": subsection.id, "title": subsection.title,
                            "blocks": [_block_to_dict(b) for b in subsection.blocks]}
    if subsection.more:
        data["more"] = [_block_to_dict(b) for b in subsection.more]
    return data


def _part_to_dict(part: GuidePart) -> dict[str, Any]:
    """A group's `id` and `summary` appear only when it has them (an unlinked label has neither)."""
    if isinstance(part, GuideGroup):
        data: dict[str, Any] = {"kind": "group", "title": part.title}
        if part.id is not None:
            data["id"] = part.id
        if part.summary is not None:
            data["summary"] = part.summary
        data["subsections"] = [_subsection_to_dict(sub) for sub in part.subsections]
        return data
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
    if isinstance(block, ModeGrid):
        return _render_mode_grid(block)
    return _render_diagram(block)


def _render_mode_grid(g: ModeGrid) -> str:
    """The picture as its title, a small table (rows: the result; columns: the way) and the note."""
    cell = [f"**{c.title}** (`{c.mode}`): {c.text}" for c in g.cells]
    table = _pipe_table(("",) + g.columns, [(g.rows[0], cell[0], cell[1]), (g.rows[1], cell[2], cell[3])])
    return "\n\n".join([f"**{g.title}**", table, g.note])


def _render_diagram(d: CaseDiagram) -> str:
    """The drawing as text: the title, one bullet per arrow into the centre, then the centre's own lines."""
    arrows = [
        f"- {d.skill_title} ({d.skill_note}) → {d.center_title}: {d.skill_edge}",
        f"- {d.chat_title} ({'; '.join(d.chat_lines)}) → {d.center_title}: {d.chat_edge}",
        f"- {d.reminder_title} ({'; '.join(d.reminder_lines)}) → {d.center_title}: {d.reminder_edge}",
    ]
    center = [f"**{d.center_title}**"] + [f"- {line}" for line in d.center_lines]
    return "\n\n".join([f"**{d.title}**", "\n".join(arrows), "\n".join(center)])
