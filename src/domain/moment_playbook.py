"""The moment playbook: every moment file, by table, parsed and checked. Pure: stdlib and domain (the filesystem
adapter that reads the files is a separate piece).

Layout: a **table** is a top folder of the playbook, registered in `MOMENT_TABLES` with its decision kind; a moment
belongs to exactly one table. Folders inside a table carry no meaning (storage for people). A moment's file name is its
attributes (`domain/moment_name.py`) and is unique across the whole playbook, so its tag (the file name without `.md`)
names one moment. A moment file reads:

    When: <one line: when the moment is needed>
    Rank: <one line, optional: the long condition the ranker reads>
    <one blank line>
    <the moment's text, non-empty>

The `When:` line is what the bot reads (the placed text, the in-run pointer, the generated index); the `Rank:` line,
when present, is what the ranker reads in its place (owner, 2026-12-07) and never reaches the bot: the served tree
drops it (`bot_text`). A card of an unranked table (the events) has no `Rank:` line.

Refused (PlaybookError naming the path): a file directly at the root or under an unregistered top folder, an `index.md`
anywhere (indexes are generated), a file that is not `.md` or whose name is outside the grammar, a file name used
twice, a file not in the form above, and a `Rank:` line in an unranked table.

This module holds two public classes on purpose (one moment and the loaded playbook of them), waiving the
one-public-class rule: the loader builds both and nothing else uses one without the other.

Public interface:
    MOMENT_TABLES                                     table folder -> Decision (None: never ranked)
    Moment(table, path, name, when, text, rank=None)  .tag, .ranked_when
    MomentPlaybook(tables)                            table -> moments in path order (every registered table)
    load_moment_playbook(files) -> MomentPlaybook     files: path relative to the playbook root -> text
    bot_text(text) -> str                             a moment file's text without its `Rank:` line
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping, Optional

from .exceptions import PlaybookError
from .moment_name import MOMENT_EXTENSION, MomentName, parse_moment_name
from .playbook import INDEX_FILE, PLAYBOOK_ROOT
from .ranking import Decision

# The tables (top folders) of the playbook and each table's decision kind; None is kept for a table code places by
# itself and never ranks. A new table is registered here.
MOMENT_TABLES: Mapping[str, Optional[Decision]] = MappingProxyType({"moments": Decision.GRADE_EACH, "events": None})
_WHEN = re.compile(r"When: (\S.*)")
_RANK = re.compile(r"Rank: (\S.*)")


@dataclass(frozen=True)
class Moment:
    """One moment: its table, its workspace path (`playbook/<table>/.../<file>.md`), the attributes its name states,
    its `When:` line (without the `When: ` prefix), its text (everything after the blank line, as written) and its
    `Rank:` line (without the prefix; None when the file has none)."""
    table: str
    path: str
    name: MomentName
    when: str
    text: str
    rank: Optional[str] = None

    @property
    def tag(self) -> str:
        """The file name without `.md`: unique across the playbook, the tag a pointer names."""
        return self.path.rsplit("/", 1)[-1][:-len(MOMENT_EXTENSION)]

    @property
    def ranked_when(self) -> str:
        """The condition the ranker reads: the `Rank:` line when present, else the `When:` line."""
        return self.rank if self.rank is not None else self.when


@dataclass(frozen=True)
class MomentPlaybook:
    """The loaded playbook: every registered table, with its moments in path order (empty when it has none)."""
    tables: Mapping[str, tuple[Moment, ...]]


def load_moment_playbook(files: Mapping[str, str]) -> MomentPlaybook:
    """The playbook from its files (path relative to the playbook root, `moments/step-reported_not-for_area.md`, ->
    text); raises PlaybookError naming the path at fault."""
    tables: dict[str, list[Moment]] = {table: [] for table in MOMENT_TABLES}
    seen: dict[str, str] = {}
    for relative in sorted(files):
        moment = _moment(relative, files[relative])
        if moment.tag in seen:
            raise PlaybookError(f"{relative}: the file name is already used by {seen[moment.tag]}")
        seen[moment.tag] = relative
        tables[moment.table].append(moment)
    return MomentPlaybook(MappingProxyType({table: tuple(moments) for table, moments in tables.items()}))


def _moment(relative: str, text: str) -> Moment:
    *folders, file_name = relative.split("/")
    if file_name == INDEX_FILE:
        raise PlaybookError(f"{relative}: an index.md is generated, never written")
    if not folders:
        raise PlaybookError(f"{relative}: a moment lives in a table folder, never at the root")
    if folders[0] not in MOMENT_TABLES:
        raise PlaybookError(f"{relative}: {folders[0]!r} is not a registered table ({', '.join(MOMENT_TABLES)})")
    try:
        name = parse_moment_name(file_name)
    except PlaybookError as error:
        raise PlaybookError(f"{relative}: {error}") from None
    first, _, rest = text.partition("\n")
    second, _, after = rest.partition("\n")
    rank = _RANK.fullmatch(second)
    blank, _, body = after.partition("\n") if rank else (second, "", after)
    when = _WHEN.fullmatch(first)
    if when is None or blank or not body.strip():
        raise PlaybookError(f"{relative}: a moment file starts with a 'When: <line>' line, an optional "
                            "'Rank: <line>' line, then one blank line, then the text")
    if rank and MOMENT_TABLES[folders[0]] is None:
        raise PlaybookError(f"{relative}: a card of the unranked {folders[0]!r} table has no 'Rank:' line")
    return Moment(table=folders[0], path=PLAYBOOK_ROOT + relative, name=name, when=when.group(1).strip(), text=body,
                  rank=rank.group(1).strip() if rank else None)


def bot_text(text: str) -> str:
    """A moment file's text as the bot reads it: without its `Rank:` line (the second line), else unchanged."""
    first, sep, rest = text.partition("\n")
    second, _, after = rest.partition("\n")
    return f"{first}{sep}{after}" if sep and _RANK.fullmatch(second) else text
