"""What a run's start tells the host's playbook (COACHING_PLATFORM_RFC §5.5.4, §5.7): the cards whose moment code counts,
from their declaration to the host's code signals, and the event a run was started for. Pure.

A type declares its card kinds (`extension/dues.CardKind`); the kernel evaluates those of the run's kind on the facts it
has read (`kernel_hooks`) and hands the host one `CodeSignal` per fact found: its kind is the card kind's id, its fact the
kind's sentence with the values found in it. What the host does with them is the host's: this module knows of no ranking.

**Not all of them at once.** A type may count many kinds, and on some evening a dozen facts hold. Each kind is one more
thing for the host to weigh, and it shows a few. So of the kinds found in a run at most `MOST_KINDS` are handed over:
those whose fact began last, by the newest of a kind's facts (`RankedCard.since`; a fact without a day is of the run's own
day); of two that began on one day, the one the type declares first. What is left out is not lost: it is found again in
the next run in which it still stands, and by then the newer ones may be over.

Some runs the kernel starts are one moment and no other: the message into a silence, the note in a long pause, the day a
pause ends, the report of a call. Such a run names its event (`events_of`); whether a project type has a text for it, and
which, is the host's table. An ordinary day's message names none, since several things can hold on such a day; nor does
the report of a call in which the client said nothing.

Public interface:
    MOST_KINDS
    kinds_of(descriptor, run_kind) -> the card kinds counted in such a run
    found_in(kind, facts) -> Found(signals, since)          the signals, () while nothing is found, and the day the newest
                                                            began; raises on a declaration that does not fit what its
                                                            evaluation gave
    foremost(found, most=MOST_KINDS) -> those handed over, in the order given
    events_of(run_kind, facts, client_spoke) -> tuple of PlaybookEvent      `client_spoke`: the run has words of the
                                                            client's to quote from (`CoachingRun.file_text`)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Final, Mapping, Sequence, Tuple

from ..code_signal import CodeSignal
from ..playbook import PlaybookEvent
from .day_plan import DayRow
from .descriptor import TypeDescriptor
from .extension.dues import CardKind, RankedCard
from .facts import Facts
from .run_kind import RunKind

MOST_KINDS: Final[int] = 6          # twice what the host shows in a turn, so that its ranking has a choice
_ROW_EVENTS: Final[Mapping[DayRow, PlaybookEvent]] = MappingProxyType({
    DayRow.COMEBACK: PlaybookEvent.COMEBACK, DayRow.PAUSE_NOTE: PlaybookEvent.PAUSE_NOTE,
    DayRow.WELCOME: PlaybookEvent.WELCOME_BACK})


@dataclass(frozen=True)
class Found:
    """What one kind found in a run, and the day the newest of it began."""

    signals: Tuple[CodeSignal, ...]
    since: date


def kinds_of(descriptor: TypeDescriptor, run_kind: RunKind) -> Tuple[CardKind, ...]:
    return tuple(kind for kind in descriptor.dues.cards if run_kind in kind.runs)


def found_in(kind: CardKind, facts: Facts) -> Found:
    found = kind.evaluate(facts)
    cards = () if found is None else (found,) if isinstance(found, RankedCard) else tuple(found)
    for card in cards:
        if (card.kind, card.card_file) != (kind.id, kind.card_file):
            raise ValueError(f"card kind {kind.id!r} gave a card of {card.kind!r}, {card.card_file!r}")
    return Found(tuple(CodeSignal(kind.id, kind.fact.format(**card.fields), card.subject) for card in cards),
                 max((card.since or facts.day for card in cards), default=facts.day))


def foremost(found: Sequence[Found], most: int = MOST_KINDS) -> Tuple[Found, ...]:
    held = [f for f in found if f.signals]
    first = sorted(range(len(held)), key=lambda n: held[n].since, reverse=True)[:most]      # a stable sort: on one day
    return tuple(held[n] for n in sorted(first))                                            # the order given decides


def events_of(run_kind: RunKind, facts: Facts, client_spoke: bool) -> Tuple[PlaybookEvent, ...]:
    if run_kind is RunKind.CALL_REVIEW:
        return (PlaybookEvent.CALL_REPORT,) if client_spoke else ()
    if run_kind is not RunKind.DAY_MESSAGE or facts.day_message is None:
        return ()
    event = _ROW_EVENTS.get(facts.day_message.row)
    return (event,) if event is not None else ()
