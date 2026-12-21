"""The facts code counts in a Learning project's records, and the card each kind of fact has
(`decisions/learning_run_start_signals.md`). Pure: stdlib and domain.

A signal is worked out at the start of every Learning run, never carried: a reader (`services.learning_signal_reader`)
runs the finders (`learning_signal_finders.find_signals`) over the learner's files and hands the pending signals to the
playbook pilot as a typed argument (`PlaybookPilot.begin(signals=...)`). Nothing stores a pending list and no event
carries a signal line. What the signals do in the run:
- every ranker call of the run reads them as one `CODE SIGNALS` context section, one line per fact (`CodeSignal.line`:
  `<kind>: <fact>`), background like the conversation history (`chain_ranking_texts.code_signals_text`);
- each pending kind's card (`SIGNAL_CARDS`) is one more chain of the ordinary moments table, ranked under the ordinary
  judgement and cutoff; a kind with no pending signal has no chain;
- only a card the ranker kept carries its facts to the chat model, written under its heading (`moment_pointer`).
A fact closes when its cause, read from the files, is gone; a fact not taken up is found again on a later run.

A fact holds counted values (ids, counts, days) and quotes every value it takes from the learner's records through
`signal_value` (JSON-quoted, one line, capped at `SIGNAL_VALUE_MAX` characters): the files are written by a model and
the learner, so a value is data in quotes, never text a reader could take for an instruction.

The signal itself, the quoting and the card registry are general (`domain/code_signal.py`, COACHING_PLATFORM_RFC §6.2);
this module keeps Learning's kinds and re-exports the general names its readers use. `SIGNAL_CARDS` is the one place a
Learning kind is registered, kind -> its card; its order is the order of the lines in the block. Composition hands it
to the ranking service as the open registry (`code_signal.SignalCards`). A new kind is one `SignalKind` value, one
`SIGNAL_CARDS` entry and one finder.

The module holds a kind, a signal and their table on purpose (one concept), waiving the one-public-class rule.

Public interface:
    LEARNING_CLOCK_ORIGIN, LEARNING_CLOCK_RUN_ORIGIN    `notify`'s origin_detail and the run's `run_origin`
    SignalKind, SIGNAL_CARDS, SIGNAL_VALUE_MAX, MAX_FACTS_PER_KIND
    CodeSignal(kind, fact, subject="")                  .line()
    signal_value(text) -> str                           a record's value as a fact quotes it
    card_kind(path) -> Optional[SignalKind]             the kind whose card `path` is
    in_card_order(signals) -> tuple                     the signals by the order of `SIGNAL_CARDS`, one kind kept in order
"""
from __future__ import annotations

from enum import Enum
from types import MappingProxyType
from typing import Final, Mapping, Optional, Sequence, Tuple

from . import code_signal as _general
from .code_signal import SIGNAL_VALUE_MAX, CodeSignal, signal_value
from .playbook import PLAYBOOK_ROOT

__all__ = [
    "LEARNING_CLOCK_ORIGIN", "LEARNING_CLOCK_RUN_ORIGIN", "MAX_FACTS_PER_KIND", "SIGNAL_CARDS", "SIGNAL_VALUE_MAX",
    "CodeSignal", "SignalKind", "card_kind", "in_card_order", "signal_value",
]

LEARNING_CLOCK_ORIGIN: Final[str] = "learning_clock"
LEARNING_CLOCK_RUN_ORIGIN: Final[str] = f"background:{LEARNING_CLOCK_ORIGIN}"
# At most this many facts of one kind are found for one run (the first in file order); the rest are found again once
# those close.
MAX_FACTS_PER_KIND: Final[int] = 3


class SignalKind(str, Enum):
    """A fact code counts. Its value is the card's moment word (`<kind>_by_code-signal_for_learning.md`)."""

    WORD_LEECH = "word-leech"
    TARGET_STUCK = "target-stuck"


# Signal kind -> its card, an ordinary chain of the moments table while the kind is pending. The order is the order of
# the lines in the `CODE SIGNALS` block.
SIGNAL_CARDS: Mapping[SignalKind, str] = MappingProxyType({
    SignalKind.WORD_LEECH: PLAYBOOK_ROOT + "moments/word-leech_by_code-signal_for_learning.md",
    SignalKind.TARGET_STUCK: PLAYBOOK_ROOT + "moments/target-stuck_by_code-signal_for_learning.md",
})


def card_kind(path: str, cards: Mapping[SignalKind, str] = SIGNAL_CARDS) -> Optional[SignalKind]:
    """The kind whose card is `path`, or None for any other card (`code_signal.card_kind` over Learning's table)."""
    return _general.card_kind(path, cards)


def in_card_order(signals: Sequence[CodeSignal], cards: Mapping[SignalKind, str] = SIGNAL_CARDS
                  ) -> Tuple[CodeSignal, ...]:
    """`signals` by the order of `cards` (a kind `cards` does not register is left out); one kind keeps its order."""
    return _general.in_card_order(signals, cards)
