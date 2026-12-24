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

**What the type shows in the project block** (`Views.prompt`, hook 7): the block is part of the cached prompt and frozen
for a generation of the conversation, so it holds what the coach needs on every turn and what changes rarely. The
kernel puts the unit's plan in force there, whole, with where the ids such a plan names are explained
(`boxes.NamedThings.where`); the type gives sections of its own (`PromptSection`), from the facts it names and the parts
of the programme's pack copy it chooses. Each section names its state (`holds`): when the records' state is another one later in
the generation, the coach is told by `newer`, under the message. Nothing here may depend on the day.

This module holds the frozen shapes of one extension point, waiving the one-public-class rule (RFC §4.1).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Mapping, Optional, Tuple

from ..facts import Facts
from .pack import PackRecords
from ..records import EvidenceRecord, SittingLine, ValueRecord


PAGE_READ_LIMIT = 2000      # keys, or rows, of one page read: above what a full course's vocabulary holds
DUE_READ_LIMIT = 30         # keys of one read of what falls due: more than a chat names, on every turn of it


class PageSource(str, Enum):
    ATTRIBUTE = "attribute"
    DUE_VALUES = "due_values"
    EVIDENCE = "evidence"
    PACK_PART = "pack_part"
    LEDGER = "ledger"


@dataclass(frozen=True)
class PageRead:
    """One read of a page beside the facts (module docstring); `days` is the window of `evidence`. `line_keys`, of a
    chat's `due_values` alone: the attribute's keys that the open sitting's line (its fields) stands on, so nothing due
    on it is lost to the limit; `plan_keys`, the same of the ids its plan touches (`sitting_plan.py`), which may be none of
    the line's. `keys` is what the kernel made of both, never declared."""

    source: PageSource
    name: str
    days: int = 0
    line_keys: Optional[Callable[[Mapping[str, Any]], Tuple[str, ...]]] = None
    plan_keys: Optional[Callable[[Tuple[str, ...]], Tuple[str, ...]]] = None
    keys: Optional[Tuple[str, ...]] = None


@dataclass(frozen=True)
class PageExtra:
    """What a page's reads gave, each by its declared name; `cut` names the ones that hold more than their limit, and
    `unread`, of a chat's alone, the ones that failed."""

    values: Mapping[str, Tuple[ValueRecord, ...]] = field(default_factory=dict)
    evidence: Mapping[str, Tuple[EvidenceRecord, ...]] = field(default_factory=dict)
    parts: Mapping[str, Tuple[Mapping[str, Any], ...]] = field(default_factory=dict)
    ledgers: Mapping[str, Tuple[Mapping[str, Any], ...]] = field(default_factory=dict)
    cut: Tuple[str, ...] = ()
    unread: Tuple[str, ...] = ()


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
    no other section of a type: a small message of the day, and a reminder."""

    id: str
    budget: int                                 # bytes
    render: Callable[[Facts, str], str]         # (facts, run kind)
    outside: bool = True
    inside: bool = False
    always: bool = False


@dataclass(frozen=True)
class StateView:
    """What the type's chat sections read beside the facts (module docstring)."""

    reads: Tuple[PageRead, ...] = ()


@dataclass(frozen=True)
class FeedRender:
    name: str
    render: Callable[[Facts], str]


@dataclass(frozen=True)
class PromptSection:
    """One key of the project block (module docstring). `holds` names the state the section is in (empty: the type has
    nothing to show for these facts), `parts` chooses from the names of the parts the copy in force holds, and an empty
    `render` leaves the key out."""

    id: str                                                 # the block's key
    about: str                                              # the block's comment on it
    holds: Callable[[Facts], str]
    parts: Callable[[Facts, Tuple[str, ...]], Tuple[str, ...]]
    render: Callable[[Facts, PackRecords], str]
    newer: Callable[[Facts], str]                           # one line: what is newer, and where it is read


@dataclass(frozen=True)
class PromptView:
    """The type's half of the project block (module docstring); `attributes` are the ones its callables, and
    `boxes.NamedThings.addresses`, read."""

    attributes: Tuple[str, ...] = ()
    sections: Tuple[PromptSection, ...] = ()


def _nothing_beside(facts: Facts, line: SittingLine) -> str:
    return ""


@dataclass(frozen=True)
class Views:
    pages: Tuple[Page, ...] = ()
    sections: Tuple[SummarySection, ...] = ()
    page_by: Optional[str] = None
    artefacts: Tuple[str, ...] = ()
    feeds: Tuple[FeedRender, ...] = ()
    state: StateView = StateView()
    prompt: PromptView = PromptView()
    beside_line: Callable[[Facts, SittingLine], str] = _nothing_beside      # what stands with a plan line that the strands name
