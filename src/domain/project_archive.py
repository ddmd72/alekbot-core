"""Transcript archive renderer for the project fold (PROJECT_CHANNELS_RFC §5.5): the turns that leave the session are
rendered into markdown, split into parts that each fit one workspace text file.

Pure: stdlib only. A part never exceeds the part limit in UTF-8 bytes and never splits a multibyte character; a turn
larger than one part continues in the next one under a "(continued)" heading. `parse_archive` reads the turns back, for
whoever needs what was said once the turns are gone; a heading keeps the minute, and nothing says what was typed."""
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Sequence, Tuple

# Equals workspace.MAX_TEXT_FILE_BYTES; a test pins the two together (domain modules do not import each other here).
MAX_PART_BYTES = 3 * 1024 * 1024

AUTHOR_OWNER = "owner"
AUTHOR_MEMBER = "member"
AUTHOR_ASSISTANT = "assistant"


@dataclass(frozen=True)
class ArchiveTurn:
    seq: int
    at: datetime
    author_kind: str          # AUTHOR_OWNER | AUTHOR_MEMBER | AUTHOR_ASSISTANT
    author_name: str          # display name, shown for members and the assistant; the owner is labelled "owner"
    text: str


def archive_base(slug: str, month: str) -> str:
    """`projects/<slug>/archive/<yyyy-mm>/` — the folder the part names are joined to."""
    return f"projects/{slug}/archive/{month}/"


def archive_paths(slug: str, month: str, generation: int, count: int) -> List[str]:
    """Full workspace paths of `count` parts: `<base><generation>.md` for one, `<base><generation>/part-001.md`… for
    several."""
    base = archive_base(slug, month)
    if count == 1:
        return [f"{base}{generation}.md"]
    return [f"{base}{generation}/part-{i:03d}.md" for i in range(1, count + 1)]


def _author(turn: ArchiveTurn) -> str:
    if turn.author_kind == AUTHOR_OWNER:
        return "owner"
    return turn.author_name or turn.author_kind


def _heading(turn: ArchiveTurn, continued: bool) -> str:
    at = turn.at if turn.at.tzinfo else turn.at.replace(tzinfo=timezone.utc)
    stamp = at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    suffix = " (continued)" if continued else ""
    return f"## Turn {turn.seq} · {stamp} · {_author(turn)}{suffix}\n\n"


def _cut(text: str, max_bytes: int) -> Tuple[str, str]:
    """The longest prefix of `text` within `max_bytes` UTF-8 bytes (never inside a character), and the rest."""
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text, ""
    end = max_bytes
    while end > 0 and (raw[end] & 0xC0) == 0x80:      # a continuation byte: step back to the character start
        end -= 1
    return raw[:end].decode("utf-8"), raw[end:].decode("utf-8")


def render_archive(
    turns: Sequence[ArchiveTurn], generation: int, max_part_bytes: int = MAX_PART_BYTES,
) -> List[Tuple[str, str]]:
    """Render `turns` into (relative file name, markdown) parts, each within `max_part_bytes` UTF-8 bytes. Names are
    `<generation>.md` for one part and `<generation>/part-001.md`… for several; no turns, no parts."""
    parts: List[str] = []
    current, cur_bytes = "", 0
    for turn in turns:
        head = _heading(turn, False)
        body = turn.text.rstrip("\n") + "\n\n"
        block = head + body
        size = len(block.encode("utf-8"))
        if cur_bytes + size <= max_part_bytes:
            current += block
            cur_bytes += size
            continue
        if current:
            parts.append(current)
        current, cur_bytes = "", 0
        if size <= max_part_bytes:
            current, cur_bytes = block, size
            continue
        # A turn larger than one part: fill parts, continuing under a "(continued)" heading.
        rest, first = body, True
        while rest:
            h = _heading(turn, not first)
            room = max_part_bytes - len(h.encode("utf-8"))
            if room < 4:
                raise ValueError("max_part_bytes is too small for a turn heading")
            chunk, rest = _cut(rest, room)
            parts.append(h + chunk)
            first = False
    if current:
        parts.append(current)
    if len(parts) == 1:
        return [(f"{generation}.md", parts[0])]
    return [(f"{generation}/part-{i:03d}.md", p) for i, p in enumerate(parts, 1)]


_HEADING = re.compile(r"^## Turn (\d+) · (\d{4}-\d\d-\d\d \d\d:\d\d) UTC · (.*)$", re.MULTILINE)
_CONTINUED = " (continued)"


def parse_archive(parts: Sequence[str]) -> List[ArchiveTurn]:
    """The turns of a rendered archive, its parts in order, as `render_archive` was given them but for the instant's seconds
    and the blank lines around a text; a member and the assistant are told apart by name alone. A text that holds a line like
    a heading is cut there: what is read back is never the client's proven word."""
    heads: List[Tuple[int, datetime, str]] = []
    texts: List[str] = []
    for part in parts:
        found = list(_HEADING.finditer(part))
        for i, head in enumerate(found):
            body = part[head.end():found[i + 1].start() if i + 1 < len(found) else len(part)].removeprefix("\n\n")
            author = head.group(3)
            if author.endswith(_CONTINUED) and texts:
                texts[-1] += body
                continue
            at = datetime.strptime(head.group(2), "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
            heads.append((int(head.group(1)), at, author))
            texts.append(body)
    return [ArchiveTurn(seq, at, author if author in (AUTHOR_OWNER, AUTHOR_ASSISTANT) else AUTHOR_MEMBER, author,
                        text.strip("\n")) for (seq, at, author), text in zip(heads, texts)]
