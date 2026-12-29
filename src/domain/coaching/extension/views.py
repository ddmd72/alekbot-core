"""Extension point 5, `views` (COACHING_PLATFORM_RFC §5.5.5, §5.3.3, §5.3.4; kernel concept §8.5). Pure.

Page renderers under `client/` (`render(facts, extra)`), the summary's type sections with their byte budgets (the kernel cuts a section that
exceeds its budget and says so), `page_by` (the typed field gate pages are split by), the client artefacts (files they
keep), and feeds: named renders a host consumer pulls through hook 6.

**What a page may read beside the facts** (`Page.reads`). The facts are what every run carries, so they hold nothing
that grows with the programme. A page that shows more says what, and the kernel reads it only when that page is
opened, never at a run's start, and hands it to the renderer as `PageExtra`:

| `PageSource` | `name` | What the page gets | Its bound |
|---|---|---|---|
| `attribute` | an attribute of open keys | the value in force of each of its keys | `PAGE_READ_LIMIT` keys |
| `due_values` | an attribute of open keys with a `due_field` | the values in force that fall due, the earliest first: what is overdue, however long ago it was set, then what comes | `DUE_READ_LIMIT` keys; in a chat with a sitting open, the keys `line_keys` makes of its line and `plan_keys` of what its plan touches, read instead |
| `line_values` | an attribute of open keys, for a chat's sections alone | the values in force of the keys `line_keys` makes of the next line, while no sitting is open | the line's own keys; under `PageRead.answer`, so it stands beside another read of the attribute |
| `line_evidence` | an evidence kind, for a chat's sections alone | as `evidence`, while no sitting is open and there is a next line; under `PageRead.answer`, so a longer window for the next line leaves the other readers of the kind theirs | `days`, at most the facts' look-back |
| `evidence` | an evidence kind | its records of the last `days` client days and today, oldest first | `days`, at most the facts' look-back |
| `pack_part` | a part a pack copy may hold | the part's records, from the copy in force (none: no copy, or not in it) | one part |
| `ledger` | a ledger the type's services name | its rows (`TypeServices.ledger`) | `PAGE_READ_LIMIT` rows |

A read that holds more than its limit gives the first ones, its name is in `cut`, and the kernel's line under the page
says so. A read that fails fails the page. Startup refuses a read of anything the type does not declare.

**A type's part of the chat's summary.** How a programme goes is the kernel's to say (`strands.py`): its lines, its
sittings, the client's dates and wishes. A type adds, as `SummarySection`s, only what no other type has; a section stands
among the kernel's strands and can take the place of none. What the sections need beside the facts is `Views.state`
(`StateView.reads`), given as `Facts.standing.extra`: the reads of a page, with the same bounds, but on **every chat
turn**, so each has a window of days, a small limit, or is one file. Each fails alone: its name is in `unread`, what it
would have shown is said to be not computed, and the turn goes on.

**What a type says beside a plan line** (`Views.beside_line`): a few words that the strands put after a line they name, the
next one, those done and those of the last sittings, where what the kernel says of the line would mislead without them; ""
for a line there is nothing to say of. It reads the facts alone.

**How the things of the next line stand** (`Views.line_state`): what the client has shown of each thing the next line names,
in any sitting, given its fields and whether nothing is cut. The kernel counts only what the line's own sittings brought,
which says when the line is finished and never what the client holds. It stands right under the next line in a chat with no
sitting open, while a sitting may be opened on it, and is never cut there, since half a list reads as the whole one: so the
type keeps it to `LINE_STATE_MAX` characters, and the summary grows by as many as it has: nothing else gives way to it. Its own
reads (`OF_NEXT_LINE`) are done only in a run that shows it. "" for nothing to say, and the kernel's count then stands as it does for a type without one.

This module holds the frozen shapes of one extension point, waiving the one-public-class rule (RFC §4.1).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Mapping, Optional, Tuple

from ..facts import Facts
from ..records import EvidenceRecord, SittingLine, ValueRecord


PAGE_READ_LIMIT = 2000      # keys, or rows, of one page read: above what a full course's vocabulary holds
LINE_STATE_MAX = 1700       # characters of `Views.line_state` in a chat, its line end too: the most room the summary adds for it (`summary.py`)
DUE_READ_LIMIT = 30         # keys of one read of what falls due: more than a chat names, on every turn of it


class PageSource(str, Enum):
    ATTRIBUTE = "attribute"
    DUE_VALUES = "due_values"
    LINE_VALUES = "line_values"
    LINE_EVIDENCE = "line_evidence"
    EVIDENCE = "evidence"
    PACK_PART = "pack_part"
    LEDGER = "ledger"


OF_NEXT_LINE = frozenset({PageSource.LINE_VALUES, PageSource.LINE_EVIDENCE})     # what is read for `Views.line_state` alone


@dataclass(frozen=True)
class PageRead:
    """One read of a page beside the facts (module docstring); `days` is the window of `evidence`. `line_keys`, of a
    chat's `due_values`: the attribute's keys that the open sitting's line (its fields) stands on, so nothing due
    on it is lost to the limit; of its `line_values`, those of the next line; `plan_keys`, the same of the ids its plan touches (`sitting_plan.py`), which may be none of
    the line's. `keys` is what the kernel made of both, never declared."""

    source: PageSource
    name: str
    days: int = 0
    line_keys: Optional[Callable[[Mapping[str, Any]], Tuple[str, ...]]] = None
    plan_keys: Optional[Callable[[Tuple[str, ...]], Tuple[str, ...]]] = None
    keys: Optional[Tuple[str, ...]] = None

    @property
    def answer(self) -> str:
        """The name its answer has in `PageExtra`, and in `unread` when it failed."""
        return f"{self.source.value}:{self.name}" if self.source in OF_NEXT_LINE else self.name


@dataclass(frozen=True)
class PageExtra:
    """What a page's reads gave, each by its declared name (`PageRead.answer`); `cut` names the ones that hold more than their limit, and
    `unread`, of a chat's alone, the ones that failed. `held_parts`, for a page that reads parts of the pack: the names of all
    the parts the copy in force has, None when there is no copy, so that a page can tell the one from the other. `partly`: the reads
    of given keys of which some document could not be shown: a key of theirs with no value here is unread, not empty."""

    values: Mapping[str, Tuple[ValueRecord, ...]] = field(default_factory=dict)
    evidence: Mapping[str, Tuple[EvidenceRecord, ...]] = field(default_factory=dict)
    parts: Mapping[str, Tuple[Mapping[str, Any], ...]] = field(default_factory=dict)
    ledgers: Mapping[str, Tuple[Mapping[str, Any], ...]] = field(default_factory=dict)
    cut: Tuple[str, ...] = ()
    unread: Tuple[str, ...] = ()
    partly: Tuple[str, ...] = ()
    held_parts: Optional[Tuple[str, ...]] = None


@dataclass(frozen=True)
class Page:
    name: str                                   # under `client/`; a folder ends with `/`
    render: Callable[[Facts, PageExtra], str]
    reads: Tuple[PageRead, ...] = ()


@dataclass(frozen=True)
class SummarySection:
    """A type's part of the summary. In the chat it stands among the kernel's strands: with no sitting open unless
    `outside` is False, and with one open only when `inside` is True (`strands.py`); there `Facts.standing.touched` tells
    it what the sitting's plan works on. With `always` it stands in every run that speaks to the client, those too that show
    no other section of a type: a small message of the day, and a reminder. `whole` is what the section says where nothing is
    cut (`client/now.md`, the fold), for one whose own words are longer than every message should carry; None: the same. `kept`: it is
    never cut, for a rule in a few fixed sentences of which a half would read as another rule."""

    id: str
    budget: int                                 # bytes
    render: Callable[[Facts, str], str]         # (facts, run kind)
    outside: bool = True
    inside: bool = False
    always: bool = False
    whole: Optional[Callable[[Facts, str], str]] = None
    kept: bool = False


@dataclass(frozen=True)
class StateView:
    """What the type's chat sections read beside the facts (module docstring)."""

    reads: Tuple[PageRead, ...] = ()


@dataclass(frozen=True)
class FeedRender:
    name: str
    render: Callable[[Facts], str]


def _nothing_beside(facts: Facts, line: SittingLine) -> str:
    return ""


def _no_state(facts: Facts, line: Mapping[str, Any], uncut: bool) -> str:
    return ""


@dataclass(frozen=True)
class Views:
    pages: Tuple[Page, ...] = ()
    sections: Tuple[SummarySection, ...] = ()
    page_by: Optional[str] = None
    artefacts: Tuple[str, ...] = ()
    feeds: Tuple[FeedRender, ...] = ()
    state: StateView = StateView()
    beside_line: Callable[[Facts, SittingLine], str] = _nothing_beside      # what stands with a plan line that the strands name
    line_state: Callable[[Facts, Mapping[str, Any], bool], str] = _no_state     # what is on record of the next line's things
