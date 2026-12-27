"""The facts every due kind, card and the day plan receive (COACHING_PLATFORM_RFC §5.4.2, §5.5.8). Pure.

One frozen `Facts` per run, built by the fixed reader (`EngineReader.facts`, P13): the projection's current values
with their anchors, the latest evidence per kind, the sitting records within the look-back (`sittings`; the summary's
and the pages' reader puts today's alone there) and those of the last two weeks (`recent_sittings`, from both readers:
what was done lately, for a run that opens with it), the longer read of a chat and of the day's message (`standing`,
`standing.py`: only the summary's reader fills it), the spans with their break kinds, the engine's marks, the inbound contact days, then the type facts from the type's provider, and, in the
run of the day's message, what its event says of the day (`day_message`: the kernel's hook sets it). While an intake is at
work the summary's and the pages' reader, which reads the epochs then, adds when the current one began (`epoch_began`). The kernel
side is closed: a new kind of kernel read is a kernel change; a type's computed fact is declared in its vocabulary.
A read that fails yields `Facts.unread(day, source)`, which renders "dues not computed".

The provider's contract: it returns `content_due` (a flag), `smaller` (item ids for the ladder's smaller contact) and
`typed` (only names its vocabulary declares, each of its declared type). The kernel reads only `content_due` and
`smaller`; `type_facts_problems` is the runtime check that refuses an undeclared name or a wrong type.

This module holds the frozen shapes of one concept, the facts, waiving the one-public-class rule (RFC §4.1).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, FrozenSet, Mapping, Optional, Tuple

from .anchors import Anchor, Anchors, exit_anchor
from .breaks import PauseSpan
from .extension.vocabulary import TypeFactKind, Vocabulary
from .names import SITTING
from .records import EvidenceRecord, ReturnMark, SittingRecord, ValueRecord

if TYPE_CHECKING:
    from .day_message import DayMessage
    from .standing import Standing

# The fixed reader's look-back (§5.2.5 `facts.sittings_lookback`): the longest clock, 12 weeks, plus one review period
# (`review.due`'s 8 weeks). The sittings, the inbound contact days and the return marks are read from that many client
# days back; a count a due needs beyond it lives in the unit's own values. The descriptors declare no clock yet (P19):
# when they do, the look-back becomes the longest they declare plus the review period.
LOOKBACK_DAYS = (12 + 8) * 7
# What `recent_sittings` reaches back to: two weeks hold the last sittings of any rhythm a programme works at, a pause
# aside, and their number stays that of the days.
RECENT_DAYS = 14


@dataclass(frozen=True)
class TypeFacts:
    content_due: bool = False
    smaller: Tuple[str, ...] = ()
    typed: Mapping[str, Any] = field(default_factory=dict)
    # The type's own ledgers these were made of, whole, by name: a chat's strands do not read them again.
    ledgers: Mapping[str, Tuple[Mapping[str, Any], ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class Facts:
    day: date
    values: Mapping[str, Tuple[ValueRecord, ...]] = field(default_factory=dict)   # attribute -> values in force
    anchors: Mapping[str, Anchors] = field(default_factory=dict)                  # attribute (or attribute/key)
    latest_evidence: Mapping[str, EvidenceRecord] = field(default_factory=dict)
    sittings: Tuple[SittingRecord, ...] = ()
    spans: Tuple[PauseSpan, ...] = ()
    return_marks: Tuple[ReturnMark, ...] = ()
    contact_days: Tuple[date, ...] = ()
    # The days whose message offered the sitting; None: not read, or no message can invite
    # (`sitting_day.can_invite`), and a rule that asks takes every agreed day for one.
    invited_days: Optional[FrozenSet[date]] = None
    type_facts: TypeFacts = TypeFacts()
    unread_sources: Tuple[str, ...] = ()
    recent_sittings: Tuple[SittingRecord, ...] = ()        # of the last RECENT_DAYS days and today, oldest first
    standing: Optional["Standing"] = None                  # in a chat and the day's message
    day_message: Optional["DayMessage"] = None             # in the run of the day's message alone
    # When the current epoch began; None too in a run with no intake at work, which does not read it.
    epoch_began: Optional[Anchor] = None
    # The hint cards the talk still shows, by path, each with the instant of the newest turn it came with; empty where
    # the type's hints do not stay in the talk, and after a fold.
    hints_given: Mapping[str, datetime] = field(default_factory=dict)

    @classmethod
    def unread(cls, day: date, source: str) -> "Facts":
        return cls(day=day, unread_sources=(source,))

    @property
    def read(self) -> bool:
        return not self.unread_sources

    def value(self, attribute: str, key: Optional[str] = None) -> Optional[ValueRecord]:
        return next((v for v in self.values.get(attribute, ()) if v.key == key), None)

    @property
    def last_sitting_on(self) -> Optional[date]:
        """The client day of the newest closed sitting, however long ago, of whatever box makes sittings; None when none
        was ever closed. From the sitting's own anchor, which every run's projection read brings: no read of its own."""
        anchor = exit_anchor(self.anchors, SITTING)
        return anchor.on if anchor is not None else None


def _of_kind(value: Any, kind: TypeFactKind) -> bool:
    if kind is TypeFactKind.FLAG:
        return isinstance(value, bool)
    if kind is TypeFactKind.NUMBER:
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind is TypeFactKind.DATE:
        return isinstance(value, date)
    return isinstance(value, tuple) and all(isinstance(v, str) for v in value)


def type_facts_problems(vocabulary: Vocabulary, facts: TypeFacts) -> Tuple[str, ...]:
    """Why a provider's answer is refused: a typed name the vocabulary does not declare, or a value of another type."""
    declared = {fact.name: fact.kind for fact in vocabulary.type_facts}
    problems = []
    for name, value in facts.typed.items():
        kind = declared.get(name)
        if kind is None:
            problems.append(f"type fact {name!r} is not declared in the vocabulary")
        elif not _of_kind(value, kind):
            problems.append(f"type fact {name!r} is declared {kind.value}, got {type(value).__name__}")
    return tuple(problems)
