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
| `evidence` | an evidence kind | its records of the last `days` client days and today, oldest first | `days`, at most the facts' look-back |
| `pack_part` | a part a pack copy may hold | the part's records, from the copy in force (none: no copy, or not in it) | one part |
| `ledger` | a ledger the type's services name | its rows (`TypeServices.ledger`) | `PAGE_READ_LIMIT` rows |

A read that holds more than its limit gives the first ones, its name is in `cut`, and the kernel's line under the page
says so. A read that fails fails the page. Startup refuses a read of anything the type does not declare.

**What the type shows in the project block** (`Views.prompt`, hook 7): the block is part of the cached prompt and frozen
for a generation of the conversation, so it holds what the coach needs on every turn and what changes rarely. The
kernel puts the unit's plan in force there, whole; the type says where the ids such a plan names are explained
(`PromptView.addresses`) and gives sections of its own (`PromptSection`), from the facts it names and the parts of the
programme's pack copy it chooses. Each section names its state (`holds`): when the records' state is another one later in
the generation, the coach is told by `newer`, under the message. Nothing here may depend on the day.

This module holds the frozen shapes of one extension point, waiving the one-public-class rule (RFC §4.1).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Mapping, Optional, Tuple

from ..facts import Facts
from .pack import PackRecords
from ..records import EvidenceRecord, ValueRecord


PAGE_READ_LIMIT = 2000      # keys, or rows, of one page read: above what a full course's vocabulary holds


class PageSource(str, Enum):
    ATTRIBUTE = "attribute"
    EVIDENCE = "evidence"
    PACK_PART = "pack_part"
    LEDGER = "ledger"


@dataclass(frozen=True)
class PageRead:
    """One read of a page beside the facts (module docstring); `days` is an evidence read's window."""

    source: PageSource
    name: str
    days: int = 0


@dataclass(frozen=True)
class PageExtra:
    """What a page's reads gave, each by its declared name; `cut` names the ones that hold more than their limit."""

    values: Mapping[str, Tuple[ValueRecord, ...]] = field(default_factory=dict)
    evidence: Mapping[str, Tuple[EvidenceRecord, ...]] = field(default_factory=dict)
    parts: Mapping[str, Tuple[Mapping[str, Any], ...]] = field(default_factory=dict)
    ledgers: Mapping[str, Tuple[Mapping[str, Any], ...]] = field(default_factory=dict)
    cut: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Page:
    name: str                                   # under `client/`; a folder ends with `/`
    render: Callable[[Facts, PageExtra], str]
    reads: Tuple[PageRead, ...] = ()


@dataclass(frozen=True)
class SummarySection:
    id: str
    budget: int                                 # bytes
    render: Callable[[Facts, str], str]         # (facts, run kind)


@dataclass(frozen=True)
class FeedRender:
    name: str
    render: Callable[[Facts], str]


def _no_addresses(facts: Facts) -> str:
    return ""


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
    """The type's half of the project block (module docstring); `attributes` are the ones its callables read."""

    attributes: Tuple[str, ...] = ()
    addresses: Callable[[Facts], str] = _no_addresses
    sections: Tuple[PromptSection, ...] = ()


@dataclass(frozen=True)
class Views:
    pages: Tuple[Page, ...] = ()
    sections: Tuple[SummarySection, ...] = ()
    page_by: Optional[str] = None
    artefacts: Tuple[str, ...] = ()
    feeds: Tuple[FeedRender, ...] = ()
    prompt: PromptView = PromptView()
