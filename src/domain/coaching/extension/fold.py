"""The type's half of the fold (COACHING_PLATFORM_RFC §5.7, hooks 8 and 9): what a type that writes its records at the
fold brings (`TypeDescriptor.writes_at_fold`). Pure shapes.

The fold reads the whole talk with nothing else to do, so it sees what the tutor meant to note and did not. Its one answer
may ask for records; code decides. The kernel checks what holds for every type before the type is asked: the turn is one
of the folded, the words were typed by the client (or, for a kind of `answer_kinds`, stand in the answer), and they stand
there exactly once. The type then says what an item of its kinds means, what it refuses, and writes the rest: evidence
through `item.programme.write` (the coaching tool's `observe` alone; the run is that message's: its words, its day, its
instant, the actor the fold), its own ledgers itself, dated `item.day`.

The same item may come again, since a stored fold is applied again after a crash. The kernel answers an item as already
on record when an observation of the same message, kind, fields and words stands; the type looks at `talk.on_record`
for its own idea of "the same thing", whoever wrote it, and guards its own ledgers.

Public interface:
    FoldTurn, FoldWrite                       the hooks' shapes (`domain/coaching_hooks.py`)
    FoldTalk(programme, facts, zone, turns, days, on_record, since_day, of_files) with .before(turn),
        .sees_day_before(turn), .sees_up_to(turn, earlier)
    FoldItem(write, turn, words, day, talk, programme)
    FoldResult(written, already, refused)
    result_of(answer) -> FoldResult           what the coaching tool's answer to one item came to
    TypeFold                                  the protocol a type's services package implements
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import FrozenSet, Mapping, Optional, Protocol, Tuple

from ...coaching_hooks import FoldTurn as FoldTurn
from ...coaching_hooks import FoldWrite as FoldWrite
from ..bound_programme import BoundProgramme
from ..facts import Facts
from ..records import EvidenceRecord
from ..write_call import WriteAnswer
from .services import ProgrammeRef


@dataclass(frozen=True)
class FoldTalk:
    """The folded talk beside the records: the programme, its facts at the fold, the client's zone, the turns in order,
    each turn's client day (`days`, by number), the evidence each message has on record (`on_record`, by number, whoever
    wrote it), the client day of the fold before (None: there was none), and the evidence of these days that quotes a
    file and no message (`of_files`), for what a client did beside the talk."""

    programme: ProgrammeRef
    facts: Facts
    zone: str
    turns: Tuple[FoldTurn, ...]
    days: Mapping[int, date]
    on_record: Mapping[int, Tuple[EvidenceRecord, ...]] = field(default_factory=dict)
    since_day: Optional[date] = None
    of_files: Tuple[EvidenceRecord, ...] = ()

    def before(self, turn: FoldTurn) -> Tuple[FoldTurn, ...]:
        """The turns of the same client day before `turn`: what the client had been shown that day when they wrote."""
        return tuple(t for t in self.turns if t.number < turn.number and self.days[t.number] == self.days[turn.number])

    def sees_day_before(self, turn: FoldTurn) -> bool:
        """Whether `before` is all of that day: not when the fold before was made on it, for its turns are gone."""
        return self.since_day is None or self.since_day < self.days[turn.number]

    def sees_up_to(self, turn: FoldTurn, earlier: Optional[FoldTurn]) -> bool:
        """Whether nothing is missing between `earlier` (None: the start) and `turn`. The turns of a talk are numbered
        without a gap, so a missing number is a turn the fold before took away, or another member's message."""
        numbers = {t.number for t in self.turns}
        if earlier is None:
            return self.since_day is None
        return all(n in numbers for n in range(earlier.number + 1, turn.number))


@dataclass(frozen=True)
class FoldItem:
    """One item the kernel let through: as the fold sent it, its turn, the quoted words as they are read there (`quote.py`), the client
    day of the message, the talk, and the run of that message with the write bound to it (module docstring)."""

    write: FoldWrite
    turn: FoldTurn
    words: str
    day: date
    talk: FoldTalk
    programme: BoundProgramme


@dataclass(frozen=True)
class FoldResult:
    """What came of an item: the ids written, or `already` on record, or why it was refused (for the log, never told)."""

    written: Tuple[str, ...] = ()
    already: bool = False
    refused: str = ""


def result_of(answer: WriteAnswer) -> FoldResult:
    """The outcome of a call of `item.programme.write` with one record: written, on record already, or the refusal's line."""
    if answer.written:
        return FoldResult(written=answer.written)
    return FoldResult(refused=answer.text.split("\n")[-1]) if answer.failed else FoldResult(already=True)


class TypeFold(Protocol):
    @property
    def answer_kinds(self) -> FrozenSet[str]:
        """The kinds of item whose words are quoted from the answer; every other quotes the client's own typed words."""

    async def places(self, talk: FoldTalk) -> str:
        """The places to look, for the fold's request: what code found in the talk with nothing on record ("" for none)."""

    async def write(self, item: FoldItem) -> FoldResult:
        """The item, checked and written, or refused."""
