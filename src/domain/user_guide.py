"""
The user guide "how to work with the bot" as structured content: one source per language, rendered three ways (the
chat Markdown file, the bot's help answer and the Cabinet web page), so the three never drift apart. This module holds
the content model, the Markdown renderer and the JSON-dict serializer; the texts themselves live in
`src/locales/user_guide/`. A text field may use only two inline marks, `**bold**` and `` `code` ``: the web page
renders exactly that subset. The module keeps its block classes together on purpose (one closed content model), a
deliberate waiver of the one-public-class-per-file convention.
"""
from dataclasses import dataclass, fields, is_dataclass
from typing import Any, ClassVar, Optional, Union

# The anchor of the projects section: `$project help` links the guide's page at it.
PROJECTS_SECTION_ID = "projects"

# The fixed ASCII anchors of the guide's sections, identical in every language and in this order.
SECTION_IDS: tuple[str, ...] = (
    "why", "memory", "chats", PROJECTS_SECTION_ID, "skills", "workspace", "cases", "workers", "search", "improve", "commands",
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


@dataclass(frozen=True)
class GuideSection:
    id: str
    emoji: str
    title: str
    blocks: tuple[GuideBlock, ...]


@dataclass(frozen=True)
class GuideChrome:
    """Labels of the web page and the chat file's last line; `file_link_line` carries a `{url}` placeholder."""
    back_to_cabinet: str
    contents: str
    copy: str
    copied: str
    file_link_line: str


@dataclass(frozen=True)
class UserGuide:
    language: str
    title: str
    sections: tuple[GuideSection, ...]
    chrome: GuideChrome


def render_markdown(guide: UserGuide, page_url: Optional[str] = None) -> str:
    """The guide as one GitHub Markdown document; with `page_url`, the last line links the web page."""
    parts: list[str] = [f"# {guide.title}"]
    for section in guide.sections:
        parts.append(f"## {section.emoji} {section.title}")
        parts.extend(_render_block(block) for block in section.blocks)
    if page_url:
        parts.append(guide.chrome.file_link_line.format(url=page_url))
    return "\n\n".join(parts) + "\n"


def guide_to_dict(guide: UserGuide) -> dict[str, Any]:
    """A JSON-ready dict of the whole guide; every block carries its `kind`."""
    return {
        "language": guide.language,
        "title": guide.title,
        "chrome": _to_json(guide.chrome),
        "sections": [
            {"id": s.id, "emoji": s.emoji, "title": s.title, "blocks": [_block_to_dict(b) for b in s.blocks]}
            for s in guide.sections
        ],
    }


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
