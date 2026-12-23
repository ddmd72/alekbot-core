"""The cards of a Learning course whose moment code counts (COACHING_PLATFORM_RFC §5.5.4, §5.6.1). Pure.

No reader of the talk could be sure of these moments: the day's message opens with no message of the learner's, and a word
missed for the fifth time was missed the first four on other evenings. So the records say when they come, and the host
ranks each beside every other card of the turn (`coaching/cards.py`).

| Kind | Run | Pending while | Over when |
|---|---|---|---|
| `daily-words-in-a-new-dress` | the day's message | it is an ordinary day's, not the smaller one of a learner whose last rounds went unanswered, and words are due | no word is due, or the day is over |
| `nothing-due-today` | the day's message | it is an ordinary day's, no word is due, and today is no agreed lesson day | a word falls due, a lesson is moved to today, or the day is over |
| `lesson-offer` | the day's message | it carries the invitation to today's lesson, which the day plan gives while none was held | a lesson is held or moved, or the day is over |
| `word-keeps-failing` | the chat; an ordinary day's message | a word in the rounds crosses the leech rule and fails now, those missed last first (`learning_signal_finders.failing_now`) | a measure is recorded on it, it is parked or dropped, or its last `NOW_WINDOW` answers are right |

The day's row and lines are those its event was written with (`Facts.day_message`), so a card never speaks of another day
than the message does. On the way back and in a pause none is pending but the invitation: those messages are one small
thing. What was not read gives no card.

`learning_signal.SIGNAL_CARDS` is the table of the kinds and their files; this module says when each is counted.

Public interface:
    CARDS -> the card kinds, by the order of `SIGNAL_CARDS`
"""
from __future__ import annotations

from typing import Callable, Final, Mapping, Optional, Tuple

from ...coaching.api import CardKind, CardsFound, DayLine, DayRow, Facts, RankedCard, RunKind, agreed_on
from .learning_signal import SIGNAL_CARDS, SignalKind
from .learning_signal_finders import find_signals
from .pages import WORDS_LEDGER
from .vocabulary import PACKAGE
from .word_lists import word_records

_DAY: Final[Tuple[RunKind, ...]] = (RunKind.DAY_MESSAGE,)


def _id(kind: SignalKind) -> str:
    return f"{PACKAGE}:{kind.value}"


def _found(kind: SignalKind, held: bool) -> Optional[RankedCard]:
    return RankedCard(_id(kind), SIGNAL_CARDS[kind]) if held else None


def _ordinary_day(facts: Facts) -> bool:
    return facts.day_message is not None and facts.day_message.row is DayRow.PRACTICE


def _words_due(facts: Facts) -> Optional[int]:
    due = facts.type_facts.typed.get("words_due")
    return int(due) if due is not None else None


def _daily_words(facts: Facts) -> Optional[RankedCard]:
    said = facts.day_message
    return _found(SignalKind.DAILY_WORDS, said is not None and not said.small and bool(_words_due(facts)))


def _nothing_due(facts: Facts) -> Optional[RankedCard]:
    return _found(SignalKind.NOTHING_DUE, _ordinary_day(facts) and _words_due(facts) == 0
                  and not agreed_on(facts, facts.day))


def _lesson_offer(facts: Facts) -> Optional[RankedCard]:
    said = facts.day_message
    return _found(SignalKind.LESSON_OFFER, said is not None and DayLine.SITTING_OFFER in said.lines)


def _failing_words(facts: Facts) -> Tuple[RankedCard, ...]:
    if facts.day_message is not None and not _ordinary_day(facts):
        return ()
    kind = SignalKind.WORD_LEECH
    records = word_records(facts.type_facts.ledgers.get(WORDS_LEDGER, ()))
    return tuple(RankedCard(_id(kind), SIGNAL_CARDS[kind], {"word": found.fact}, found.subject)
                 for found in find_signals(records, facts.day))


# Each kind: when it is counted, the runs, the fact's sentence.
_COUNTED: Final[Mapping[SignalKind, Tuple[Callable[[Facts], CardsFound], Tuple[RunKind, ...], str]]] = {
    SignalKind.WORD_LEECH: (_failing_words, (RunKind.CHAT, RunKind.DAY_MESSAGE), "{word}"),
    SignalKind.DAILY_WORDS: (_daily_words, _DAY, "the daily message is due, and words are waiting for today"),
    SignalKind.NOTHING_DUE: (_nothing_due, _DAY, "the daily message is due, and no words are waiting for today"),
    SignalKind.LESSON_OFFER: (_lesson_offer, _DAY,
                              "today is an agreed lesson day, and the daily message carries the invitation"),
}

CARDS: Final[Tuple[CardKind, ...]] = tuple(
    CardKind(_id(kind), evaluate, SIGNAL_CARDS[kind], fact, runs)
    for kind in SIGNAL_CARDS for evaluate, runs, fact in (_COUNTED[kind],))
