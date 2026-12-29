"""The type's half of the fold (COACHING_PLATFORM_RFC §5.7, hooks 8 and 9): what a type that writes its records at the
fold brings (`writes_records` of its policy, `domain/project_policy.py`). Pure shapes.

The fold reads the whole talk with nothing else to do, so it sees what the tutor meant to note and did not. Its one answer
may ask for records; code decides. The kernel checks what holds for every type before the type is asked: the turn is one
of the folded, the words were typed by the client (or, for a kind of `answer_kinds`, stand in the answer), and they stand
there exactly once. The type then says what an item of its kinds means, what it refuses, and writes the rest: evidence
through `item.programme.write` (the coaching tool's `observe` alone; the run is that message's: its words, its day, its
instant, the actor the fold), its own ledgers itself, dated `item.day`.

An item may also put right what is on record (`FoldWrite.record`): the tutor's answers of any day among them, since nobody
else reads the record a second time. It rests on no turn, so the kernel checks nothing of it before the type is asked; its
run is of the day of the fold. The type corrects evidence by the write op `amend` (a new record supersedes the old one, which
stays) and sets the values its descriptor names (`TypeDescriptor.fold_sets`). These items are written after every item that
rests on a turn: what a talk showed is lost if the time runs out, and a gap of the record is still there at the next fold.

A sitting nobody ended may be ended here too (`FoldItem.end`): the fold that comes once the client is quiet is the last
reader of the evening. These items come right after the ones that rest on a turn, so that the close judges what those wrote.

A type that counts what its record lacks (`KeepsGaps`) has the fold answer each gap: with a write, or by leaving it with a
reason the type keeps. The kernel counts the gaps before and after the items and logs what became of each.

The same item may come again, since a stored fold is applied again after a crash. The kernel answers an item as already
on record when an observation of the same message, kind, fields and words stands; the type looks at `talk.on_record`
for its own idea of "the same thing", whoever wrote it, and guards its own ledgers.

**A talk gone over once more** (`ReadsTalk`): the fold's own answer keeps the project's files and notes a record only beside
that, so a type may have a finished sitting read for one thing alone, by a pass of the fold (`domain/project_fold_pass.py`; the
kernel's: `services/coaching/talk_pass.py`), while the session still stands in the provider's cache. The kernel finds the turns and
writes; the type says which sittings it reads, what the model is asked, which items an answer comes to and, once these stand on
record, which values follow. Its items go through the same checks as the fold's. The programme plan waits for every sitting that is
read, unless the type says for which it does (`PlanAwaitsReading`).

Public interface:
    FoldTurn, FoldWrite                       the hooks' shapes (`domain/coaching_hooks.py`)
    FoldTalk(programme, facts, zone, turns, days, on_record, since_day, of_files, evidence, quiet, replaced) with .before(turn),
        .sees_day_before(turn), .sees_up_to(turn, earlier)
    FoldItem(write, turn, words, day, talk, programme)
    FoldResult(written, already, refused, left)
    Gap(id, kind, about)                      something the record lacks, as the fold is asked about it
    result_of(answer) -> FoldResult           what the coaching tool's answer to one item came to
    TypeFold                                  the protocol a type's services package implements
    KeepsGaps                                 what one that counts gaps implements beside it
    TalkReading(sittings, numbers)
    PassRequest                               one request of a pass (`domain/project_fold_pass.py`)
    ReadsTalk                                 what one that has a finished talk gone over once more implements beside it
    PlanAwaitsReading, plan_awaits(half, sitting)      which of the sittings read the programme plan waits for
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Awaitable, Callable, FrozenSet, Mapping, Optional, Protocol, Tuple, runtime_checkable

from ...coaching_hooks import FoldTurn as FoldTurn
from ...coaching_hooks import FoldWrite as FoldWrite
from ...project_fold_pass import PassRequest as PassRequest
from ..bound_programme import BoundProgramme
from ..facts import Facts
from ..records import EvidenceRecord, SittingRecord
from ..write_call import WriteAnswer
from .services import ProgrammeRef


@dataclass(frozen=True)
class FoldTalk:
    """The folded talk beside the records: the programme, its facts at the fold, the client's zone, the turns in order,
    each turn's client day (`days`, by number), the evidence each message has on record (`on_record`, by number, whoever
    wrote it), the client day of the fold before (None: there was none), the evidence of these days that quotes a
    file and no message (`of_files`), for what a client did beside the talk, and all the evidence in force, of any day, the
    oldest first (`evidence`). `quiet`: the fold came because the client had fallen silent, and they have not written since
    (`FoldMoment.quiet`): only then may a sitting be ended here. `replaced`: by the id of evidence no longer in force, the ids
    of what was written in its place, for an item that knows it by the old one (`now_of`)."""

    programme: ProgrammeRef
    facts: Facts
    zone: str
    turns: Tuple[FoldTurn, ...]
    days: Mapping[int, date]
    on_record: Mapping[int, Tuple[EvidenceRecord, ...]] = field(default_factory=dict)
    since_day: Optional[date] = None
    of_files: Tuple[EvidenceRecord, ...] = ()
    evidence: Tuple[EvidenceRecord, ...] = ()
    quiet: bool = False
    replaced: Mapping[str, Tuple[str, ...]] = field(default_factory=dict)

    def now_of(self, record: str) -> Tuple[str, ...]:
        """The ids that stand at the end of what replaced `record`, itself when nothing did."""
        after = self.replaced.get(record, ())
        return tuple(last for one in after for last in self.now_of(one)) if after else (record,)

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


# (the sitting's id, a closer of the type's, the record fields, a record field and the text that fills it once the client has
# it): the sitting closed when it is open, and the text kept for code to give; refused while the client may be back
EndSitting = Callable[[str, str, Mapping[str, Any], Optional[Tuple[str, str]]], Awaitable["FoldResult"]]


@dataclass(frozen=True)
class FoldItem:
    """One item the kernel let through: as the fold sent it, its turn, the quoted words as they are read there (`quote.py`), the client
    day of the message, the talk, and the run of that message with the write bound to it (module docstring). For an item that
    names a record: a turn with nothing in it, no words, the day of the fold, and its run. `end` ends a sitting nobody ended
    (`EndSitting`; None for an item that rests on a turn)."""

    write: FoldWrite
    turn: FoldTurn
    words: str
    day: date
    talk: FoldTalk
    programme: BoundProgramme
    end: Optional[EndSitting] = None


@dataclass(frozen=True)
class FoldResult:
    """What came of an item: the ids written, or `already` on record, or why it was refused (for the log, never told).
    `left`: what was written is a reason for leaving a gap as it is. `filled`: the gap it names is filled, which the talk's
    facts, read before the items, do not show. `broken`: refused because something failed, not for what the item says: the
    same item may be taken later."""

    written: Tuple[str, ...] = ()
    already: bool = False
    refused: str = ""
    left: bool = False
    filled: bool = False
    broken: bool = False


@dataclass(frozen=True)
class Gap:
    """`id`: the name the fold is told and an item answers it by; `kind`: a word of the type's, for the log; `about`: what an
    item that rests on a turn names when it fills the gap ("" when only an item with this `record` can)."""

    id: str
    kind: str
    about: str = ""


def result_of(answer: WriteAnswer) -> FoldResult:
    """The outcome of a call of `item.programme.write` with one record: written, on record already, or the refusal's line."""
    if answer.written:
        return FoldResult(written=answer.written)
    return FoldResult(refused=answer.text.split("\n")[-1], broken=answer.broken) if answer.failed else FoldResult(already=True)


class TypeFold(Protocol):
    @property
    def answer_kinds(self) -> FrozenSet[str]:
        """The kinds of item whose words are quoted from the answer; every other quotes the client's own typed words."""

    async def places(self, talk: FoldTalk) -> str:
        """The places to look, for the fold's request: what code found in the talk with nothing on record ("" for none)."""

    async def write(self, item: FoldItem) -> FoldResult:
        """The item, checked and written, or refused."""


@runtime_checkable
class KeepsGaps(Protocol):
    async def gaps(self, talk: FoldTalk) -> Tuple[Gap, ...]:
        """What the record lacks as `talk` holds it, each once: the ones the fold's request names."""


@dataclass(frozen=True)
class TalkReading:
    """What of a `FoldTalk` is read now. `sittings`: the ones the type reads (`ReadsTalk.reads_sitting`) that turns of
    `numbers` belong to, the oldest first. `numbers`: the turns of these sittings that this fold folds for the first time: they
    alone can carry a quote. Every other turn of the talk is there to be understood by: what was said around the sitting, what the
    fold before kept in the session and had read, and the day's earlier words out of the archive (no `id`, not `typed`)."""

    sittings: Tuple[SittingRecord, ...]
    numbers: FrozenSet[int]


@runtime_checkable
class ReadsTalk(Protocol):
    """In the order the kernel asks. What was asked and answered is stored, so after a crash it goes on from `items`: each method
    answers from what it is given and from the records, and writes nothing itself."""

    def reads_sitting(self, sitting: SittingRecord) -> bool:
        """Whether a talk is read for this sitting. Asked at the fold too, so it reads nothing but the record."""

    async def requests(self, talk: FoldTalk, reading: TalkReading) -> Tuple[PassRequest, ...]:
        """The calls to make, one answer each, side by side; none: there is nothing to ask. The model has the session before it, as the
        project's own turns saw it: a request says which of its messages are read, never the talk over again."""

    def check_answer(self, answer: Mapping[str, Any]) -> None:
        """Raises ValueError, in words the model can act on, for an answer (a JSON object) that has no shape of one."""

    def items(self, talk: FoldTalk, reading: TalkReading, request: PassRequest,
              answer: Mapping[str, Any]) -> Tuple[FoldWrite, ...]:
        """What the answer to `request`, one `check_answer` took, asks to be written: items that rest on a turn of
        `reading.numbers`; the kernel drops any other. Each comes back through `TypeFold.write`."""

    async def labels(self, talk: FoldTalk, reading: TalkReading, requests: Tuple[PassRequest, ...],
                     answers: Tuple[Mapping[str, Any], ...]) -> Tuple[FoldWrite, ...]:
        """The values that follow, once every item has been written or refused (`answers` in the order of `requests`; a request
        without an answer is not among them): `talk` is read anew, so its `evidence` and `on_record` hold what the items came to.
        Items that name what is on record (`FoldWrite.record`), written like the others; the same input gives the same items."""


@runtime_checkable
class PlanAwaitsReading(Protocol):
    """A type that reads more sittings than its programme plan rests on implements it beside `ReadsTalk`."""

    def plan_awaits(self, sitting: SittingRecord) -> bool:
        """Whether the programme plan waits until this sitting, one the type reads, has been read."""


def plan_awaits(half: ReadsTalk, sitting: SittingRecord) -> bool:
    return half.reads_sitting(sitting) and (not isinstance(half, PlanAwaitsReading) or half.plan_awaits(sitting))
