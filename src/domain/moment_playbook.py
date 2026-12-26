"""The moment playbook: every moment file, by table, parsed and checked. Pure: stdlib and domain (the filesystem
adapter that reads the files is a separate piece).

Layout: a **table** is a top folder of the playbook, registered in `MOMENT_TABLES` with its decision kind; a moment
belongs to exactly one table. Folders inside a table carry no meaning (storage for people). A moment's file name is its
attributes (`domain/moment_name.py`) and is unique across the whole playbook, so its tag (the file name without `.md`)
names one moment. A moment file reads:

    Title: <one line, optional: the moment as one sentence, which a ranking by titles judges>
    When: <one line: when the moment is needed>
    Rank: <one line, optional: the long condition the ranker reads>
    List: <learner | answer | tutor | lesson, optional: the list the card is chosen in>
    Added: <one line, optional: the one sentence the bot gets in place of the card>
    <one blank line>
    <the moment's text, non-empty>

The `When:` line is what the bot reads (the placed text, the in-run pointer, the generated index); the `Rank:` line,
when present, is what the ranker reads in its place (owner, 2026-12-07) and never reaches the bot: the served tree
drops it (`bot_text`). The `List:` line, when present, says in which list the card competes: a card with one is chosen
within its own list, the best of each (`chain_selection.ListCutoff`), and one without it by the ordinary rule. It is
the selection's alone: neither the ranker nor the bot reads it. The lists are Learning's (`MOMENT_LISTS`): what the
person says of themselves and their life (`learner`), what an answer or a text in the language shows (`answer`), what
the tutor's own last replies show (`tutor`), where the lesson and the course stand (`lesson`: the cards of a code signal
among them). A card of an unranked table (the events) has neither line.

The `Title:` line says the moment in one sentence about the subject of its list (`_SUBJECTS`: "The learner …", "The
answer …", "The tutor …"; one of the lesson is any sentence), so a titled card has a list. On a learner's message such
a card is ranked by its title alone, when an input its name allows is at hand (`chain_ranking_service`). It never reaches the bot.

The `Added:` line makes an added card: one whose moment is worth a word and never the place of its list. It is ranked by
its title like the others of its list, so it has one; when it comes out on top, the next card takes the list's place and
the bot gets this one sentence beside it, without the card (`chain_selection`).

Refused (PlaybookError naming the path): a file directly at the root or under an unregistered top folder, an `index.md`
anywhere (indexes are generated), a file that is not `.md` or whose name is outside the grammar, a file name used
twice, a file not in the form above, an unknown list, a title that is not of its list, an `Added:` line that is no
sentence or stands in a card without a title, and a `Title:`, `Rank:`, `List:` or `Added:` line in an unranked table.

This module holds two public classes on purpose (one moment and the loaded playbook of them), waiving the
one-public-class rule: the loader builds both and nothing else uses one without the other.

Public interface:
    MOMENT_TABLES                                     table folder -> Decision (None: never ranked)
    MOMENT_LISTS                                      the lists a `List:` line may name
    Moment(table, path, name, when, text, rank=None, card_list=None, title=None, added=None)  .tag, .ranked_when, .said_of_subject
    MomentPlaybook(tables)                            table -> moments in path order (every registered table)
    load_moment_playbook(files) -> MomentPlaybook     files: path relative to the playbook root -> text
    bot_text(text) -> str                             a moment file's text without the lines only the ranking reads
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
_TITLE = re.compile(r"Title: (\S.*)")
_WHEN = re.compile(r"When: (\S.*)")
_RANK = re.compile(r"Rank: (\S.*)")
_LIST = re.compile(r"List: (\S.*)")
_ADDED = re.compile(r"Added: (\S.*)")
# The lists a card may be chosen in (the `List:` line): one hint of each at most.
MOMENT_LISTS: tuple[str, ...] = ("learner", "answer", "tutor", "lesson")
# What a title of the list begins with: the subject its sentence is about.
_SUBJECTS: Mapping[str, str] = MappingProxyType({"learner": "The learner ", "answer": "The answer ", "tutor": "The tutor "})


@dataclass(frozen=True)
class Moment:
    """One moment: its table, its workspace path (`playbook/<table>/.../<file>.md`), the attributes its name states,
    its `When:` line (without the `When: ` prefix), its text (everything after the blank line, as written), its `Rank:`
    line (without the prefix; None when the file has none), the list its `List:` line names (None: no list), its
    `Title:` line (None: no title) and its `Added:` line (None: no added card)."""
    table: str
    path: str
    name: MomentName
    when: str
    text: str
    rank: Optional[str] = None
    card_list: Optional[str] = None
    title: Optional[str] = None
    added: Optional[str] = None

    @property
    def said_of_subject(self) -> str:
        """The title as the question of its list takes it: without the subject and the full stop, or whole for a list whose
        titles name none; "" for a card without a title."""
        subject = _SUBJECTS.get(self.card_list or "", "")
        return (self.title or "")[len(subject):-1] if subject else self.title or ""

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
    title, rest = _head_line(_TITLE, text)
    first, _, rest = rest.partition("\n")
    rank, rest = _head_line(_RANK, rest)
    card_list, rest = _head_line(_LIST, rest)
    added, rest = _head_line(_ADDED, rest)
    blank, _, body = rest.partition("\n")
    when = _WHEN.fullmatch(first)
    if when is None or blank or not body.strip():
        raise PlaybookError(f"{relative}: a moment file starts with an optional 'Title: <line>' line, a 'When: <line>' line, "
                            "optional 'Rank: <line>', 'List: <list>' and 'Added: <line>' lines in this order, then one "
                            "blank line, then the text")
    if MOMENT_TABLES[folders[0]] is None:
        for label, line in (("Title:", title), ("Rank:", rank), ("List:", card_list), ("Added:", added)):
            if line is not None:
                raise PlaybookError(f"{relative}: a card of the unranked {folders[0]!r} table has no {label!r} line")
    if card_list is not None and card_list not in MOMENT_LISTS:
        raise PlaybookError(f"{relative}: {card_list!r} is not a card list ({', '.join(MOMENT_LISTS)})")
    subject = _SUBJECTS.get(card_list or "", "")
    if title is not None and (card_list is None or not title.startswith(subject) or not title.endswith(".")):
        raise PlaybookError(f"{relative}: a title is one sentence about the subject of the card's list "
                            f"({subject.strip() or 'none named'})")
    if added is not None and (title is None or not added.endswith(".")):
        raise PlaybookError(f"{relative}: an 'Added:' line is one sentence, in a card with a 'Title:' line")
    return Moment(table=folders[0], path=PLAYBOOK_ROOT + relative, name=name, when=when.group(1).strip(), text=body,
                  rank=rank, card_list=card_list, title=title, added=added)


def _head_line(line: re.Pattern[str], text: str) -> tuple[Optional[str], str]:
    """The value of `text`'s first line when it is a `line`, and the text after it; else None and `text` whole."""
    first, _, rest = text.partition("\n")
    found = line.fullmatch(first)
    return (found.group(1).strip(), rest) if found is not None else (None, text)


def bot_text(text: str) -> str:
    """A moment file's text as the bot reads it: without its `Title:`, `Rank:`, `List:` and `Added:`
    lines, else unchanged."""
    _, text = _head_line(_TITLE, text)
    first, sep, rest = text.partition("\n")
    _, rest = _head_line(_RANK, rest)
    _, rest = _head_line(_LIST, rest)
    _, rest = _head_line(_ADDED, rest)
    return f"{first}{sep}{rest}"
