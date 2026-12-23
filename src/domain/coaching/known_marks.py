"""What the record says against a thing at the moment it is called known (COACHING_PLATFORM_RFC §5.5.5). Pure.

"Known" ends the work on a thing, and it is written at the end of a talk, when the last good answer is near and an
earlier wrong one far. The record holds both, so the answer to that write names what went wrong with the thing since it
was last judged. It is told and never refused: only the coach can say whether a wrong answer still counts, and a value
written over it is a judgement too. What a type calls known, and which evidence is of the thing a key names, it declares
(`boxes.KnownMark`); where that depends on values of the programme it names them (`reads`), and they are read with the
key's log. For a type that declares nothing, nothing is read or said.

- **Went wrong** is evidence of a kind with a rule of success that is none by it (`boxes.Answer`), so what has no rule, a
  score alone, says nothing here.
- **Since it was last judged** is since the instant the key's latest record was written, whatever value it gave, and at
  most `facts.LOOKBACK_DAYS` back, so the read stays bounded; a key not judged yet is judged for the first time, and then
  the look-back alone bounds it. Evidence written later in the same call is not known yet. Two records are no judgement:
  one that a correction replaced, the write at hand among them, and one that holds no value, a day of a check alone. A
  record that moves only the day of a value held already is stored with that value, so it cannot be told from one that says
  the value again, and it counts as a judgement.
- **By when it was written, not by its client day**: what a call or a file brings is of an earlier day, and may be written
  after a judgement of a later one. So the read begins `LATE_DAYS` before that judgement's day.

Public interface:
    Against(evidence, history, facts)                                   what was read for one write: the evidence, the
                                                                        key's log, the values the declaration asks for
    known_mark(descriptor, attribute, fields) -> Optional[KnownMark]    the declaration a write calls a thing known by
    kinds(descriptor) -> Tuple[str, ...]                                the evidence kinds that can go wrong
    last_judged(history, replaced) -> Optional[ValueRecord]             `replaced`: the record this write corrects
    read_from(history, day) -> date                                     the first client day to read
    went_wrong(descriptor, mark, key, against, judged) -> Tuple[EvidenceRecord, ...]     oldest first
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Final, Mapping, Optional, Sequence, Tuple

from .descriptor import TypeDescriptor
from .extension.boxes import KnownMark
from .extension.vocabulary import VALUE_FIELD
from .facts import LOOKBACK_DAYS, RECENT_DAYS, Facts
from .records import EvidenceRecord, ValueRecord

LATE_DAYS: Final[int] = RECENT_DAYS         # how long after its client day evidence may still be written


@dataclass(frozen=True)
class Against:
    """What may speak against a thing called known, as read before the write; `history`: the key's log, newest first."""

    evidence: Tuple[EvidenceRecord, ...]
    history: Tuple[ValueRecord, ...]
    facts: Facts


def known_mark(descriptor: TypeDescriptor, attribute: str, fields: Mapping[str, Any]) -> Optional[KnownMark]:
    box = descriptor.sitting_box
    mark = box.named.known if box is not None else None
    said = mark is not None and attribute == mark.attribute and fields.get(VALUE_FIELD) in mark.values
    return mark if said else None


def kinds(descriptor: TypeDescriptor) -> Tuple[str, ...]:
    box = descriptor.sitting_box
    return tuple(a.kind for a in box.named.answers if a.right is not None) if box is not None else ()


def last_judged(history: Sequence[ValueRecord], replaced: Optional[str] = None) -> Optional[ValueRecord]:
    """The key's last judgement (module docstring) in its log, newest first; `replaced`: the record this write corrects."""
    gone = {replaced, *(v.supersedes for v in history)}
    return next((v for v in history if v.envelope.id not in gone and v.fields.get(VALUE_FIELD)), None)


def read_from(history: Sequence[ValueRecord], day: date) -> date:
    """Far enough back whichever record of `day` the write at hand corrects: that is known at its commit alone."""
    judged = last_judged([v for v in history if v.envelope.on < day])
    back = day - timedelta(days=LOOKBACK_DAYS)
    return max(judged.envelope.on - timedelta(days=LATE_DAYS), back) if judged is not None else back


def went_wrong(descriptor: TypeDescriptor, mark: KnownMark, key: str, against: Against,
               judged: Optional[ValueRecord]) -> Tuple[EvidenceRecord, ...]:
    box = descriptor.sitting_box
    rules = {a.kind: a for a in box.named.answers} if box is not None else {}
    return tuple(e for e in against.evidence if (judged is None or e.envelope.at > judged.envelope.at)
                 and e.evidence_kind in rules and rules[e.evidence_kind].success(e.fields) is False
                 and mark.of(key, e.fields, against.facts))
