"""The facts code counts in a Learning project's records, and the card each kind of fact has
(`decisions/learning_run_start_signals.md`). Pure: stdlib and domain.

A signal is worked out at the start of a run, never carried: `cards.py` declares each kind to the coaching kernel with
when it is counted, and the kernel's run-start hook evaluates it on the facts of the run and hands what was found to the
playbook pilot (`PlaybookPilot.begin(signals=...)`; COACHING_PLATFORM_RFC §5.7 hook 1). Nothing stores a pending list
and no event carries a signal line. What the signals do in the run:
- the ranker calls of the run read them as one `CODE SIGNALS` context section, one line per fact (`CodeSignal.line`:
  `<kind>: <fact>`), background like the conversation history (`chain_ranking_texts.code_signals_text`);
- each pending kind's card (`SIGNAL_CARDS`) is one more chain of the ordinary moments table, ranked under the ordinary
  judgement and cutoff; a kind with no pending signal has no chain;
- only a card the ranker kept carries its facts to the chat model, written under its heading (`moment_pointer`).
A fact closes when its cause, read from the files, is gone; a fact not taken up is found again on a later run.

A fact holds counted values (ids, counts, days) and quotes every value it takes from the learner's records through
`signal_value` (JSON-quoted, one line, capped at `SIGNAL_VALUE_MAX` characters): the files are written by a model and
the learner, so a value is data in quotes, never text a reader could take for an instruction.

The signal itself, the quoting and the card registry are general (`domain/code_signal.py`, COACHING_PLATFORM_RFC §6.2);
this module keeps Learning's kinds and re-exports the general names its readers use. `SIGNAL_CARDS` is the one table of
the kinds and their cards; its order is the order of the lines in the block. The name a signal goes by is the declared
card kind's, with the package before it (`learning:<kind>`); composition registers those of the registered types as the
open registry (`code_signal.SignalCards`). A new kind is one `SignalKind` value, one `SIGNAL_CARDS` entry and one row of
`cards.py`.

The module holds a kind, a signal and their table on purpose (one concept), waiving the one-public-class rule.

Public interface:
    SignalKind, SIGNAL_CARDS, SIGNAL_VALUE_MAX, MAX_FACTS_PER_KIND
    CodeSignal(kind, fact, subject="")                  .line()
    signal_value(text) -> str                           a record's value as a fact quotes it
    card_kind(path) -> Optional[SignalKind]             the kind whose card `path` is
    in_card_order(signals) -> tuple                     the signals by the order of `SIGNAL_CARDS`, one kind kept in order
"""
from __future__ import annotations

from enum import Enum
from types import MappingProxyType
from typing import Final, FrozenSet, Mapping, Optional, Sequence, Tuple

from ... import code_signal as _general
from ...code_signal import SIGNAL_VALUE_MAX, CodeSignal, signal_value
from ...playbook import PLAYBOOK_ROOT

__all__ = [
    "MAX_FACTS_PER_KIND", "SIGNAL_CARDS", "SIGNAL_VALUE_MAX",
    "CodeSignal", "SignalKind", "card_kind", "in_card_order", "signal_value",
]

# At most this many facts of one kind are found for one run (the first in file order); the rest are found again once
# those close.
MAX_FACTS_PER_KIND: Final[int] = 3


class SignalKind(str, Enum):
    """A fact code counts. Its value is the card's moment word (`<kind>_by_code-signal_for_learning.md`)."""

    UNIT_FAILED = "unit-task-failed"
    UNIT_MANAGED = "unit-managed"
    THEME_OPEN = "choosing-the-theme"
    LAST_TASK_OPEN = "choosing-the-last-task"
    UNIT_OPENS = "unit-opens"
    LESSON_ENDS = "lesson-ends"
    LESSON_BEGINS = "lesson-begins"
    HOMEWORK_WAITS = "homework-waits"
    NEW_FORM = "new-form-begins"
    NEW_WORDS = "new-words-begin"
    NO_RHYTHM = "rhythm-not-agreed"
    NO_GAIN = "no-gain-for-weeks"
    CAME_OUT_WORSE = "check-came-out-worse"
    REAL_TALK_AHEAD = "real-talk-ahead"
    DAY_PASSED = "day-passed-no-word"
    WORD_LEECH = "word-keeps-failing"
    RIGHT_ON_PAPER = "right-on-paper-not-in-speech"
    DOES_NOT_COME = "form-does-not-come"
    NOW_AND_THEN = "now-right-now-wrong"
    KNOWN_THERE_ONLY = "knows-it-only-there"
    ONLY_IN_TRANSCRIPT = "mistake-only-in-the-transcript"
    LESS_HELP = "needs-less-help-than-before"
    SOUND = "sound-stays-wrong"
    STANDING_STILL = "stuck-at-getting-by"
    TIME_TO_JUDGE = "time-to-judge"
    LONG_UNSEEN = "long-unseen"
    FIRST_WEEKS = "first-weeks-over"
    LOOK_BACK = "looking-back-together"
    LESSONS_MISSED = "words-but-no-lessons"
    DOES_NOT_SPEAK = "writes-but-does-not-speak"
    LIFE_QUIET = "life-goes-quiet"
    NUDGE_UNANSWERED = "nudge-unanswered"
    DAILY_WORDS = "daily-words-in-a-new-dress"
    NOTHING_DUE = "nothing-due-today"
    LESSON_OFFER = "lesson-offer"


# Signal kind -> its card, an ordinary chain of the moments table while the kind is pending. The order is the order of
# the lines in the `CODE SIGNALS` block, and of two kinds whose facts began on one day the first here goes first when only
# a few are handed over (`coaching/cards.foremost`): the news of a unit and of this evening, then what the answers show,
# then what has been so for weeks.
# The kinds whose card serves an assessment too, which its file name says (`learning-assessment`, `moment_vocabulary`).
_IN_ASSESSMENT: Final[FrozenSet[SignalKind]] = frozenset({
    SignalKind.TIME_TO_JUDGE, SignalKind.CAME_OUT_WORSE, SignalKind.NO_GAIN, SignalKind.ONLY_IN_TRANSCRIPT})
SIGNAL_CARDS: Mapping[SignalKind, str] = MappingProxyType({
    kind: f"{PLAYBOOK_ROOT}moments/{kind.value}_by_code-signal_for_learning"
          f"{'-or-learning-assessment' if kind in _IN_ASSESSMENT else ''}.md" for kind in SignalKind})


def card_kind(path: str, cards: Mapping[SignalKind, str] = SIGNAL_CARDS) -> Optional[SignalKind]:
    """The kind whose card is `path`, or None for any other card (`code_signal.card_kind` over Learning's table)."""
    return _general.card_kind(path, cards)


def in_card_order(signals: Sequence[CodeSignal], cards: Mapping[SignalKind, str] = SIGNAL_CARDS
                  ) -> Tuple[CodeSignal, ...]:
    """`signals` by the order of `cards` (a kind `cards` does not register is left out); one kind keeps its order."""
    return _general.in_card_order(signals, cards)
