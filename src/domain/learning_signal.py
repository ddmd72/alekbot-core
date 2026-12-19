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

`SIGNAL_CARDS` is the one place a kind is registered, kind -> its card; its order is the order of the lines in the
block. A new kind is one `SignalKind` value, one `SIGNAL_CARDS` entry and one finder.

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

import json
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Final, Mapping, Optional, Sequence, Tuple

from .playbook import PLAYBOOK_ROOT

LEARNING_CLOCK_ORIGIN: Final[str] = "learning_clock"
LEARNING_CLOCK_RUN_ORIGIN: Final[str] = f"background:{LEARNING_CLOCK_ORIGIN}"
SIGNAL_VALUE_MAX: Final[int] = 80
# At most this many facts of one kind are found for one run (the first in file order); the rest are found again once
# those close.
MAX_FACTS_PER_KIND: Final[int] = 3

_KIND_END: Final[str] = ": "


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


def signal_value(text: str, cap: int = SIGNAL_VALUE_MAX) -> str:
    """A value from the learner's records as a fact carries it: whitespace collapsed to one line, cut at `cap`
    characters, JSON-quoted (the pattern of `tutor_call_block`)."""
    return json.dumps(" ".join(str(text).split())[:cap], ensure_ascii=False)


@dataclass(frozen=True)
class CodeSignal:
    """One pending fact: its kind, the sentence the models read (one line, never empty) and what it is about (a record
    id, a word's for a leech)."""

    kind: SignalKind
    fact: str
    subject: str = ""

    def __post_init__(self) -> None:
        if not self.fact.strip() or "\n" in self.fact or "\r" in self.fact:
            raise ValueError("a signal's fact is one non-empty line")

    def line(self) -> str:
        """The line the block and a placed card show: `<kind>: <fact>`."""
        return f"{self.kind.value}{_KIND_END}{self.fact.strip()}"


def card_kind(path: str, cards: Mapping[SignalKind, str] = SIGNAL_CARDS) -> Optional[SignalKind]:
    """The kind whose card is `path`, or None for any other card."""
    return next((kind for kind, card in cards.items() if card == path), None)


def in_card_order(signals: Sequence[CodeSignal], cards: Mapping[SignalKind, str] = SIGNAL_CARDS
                  ) -> Tuple[CodeSignal, ...]:
    """`signals` by the order of `cards` (a kind `cards` does not register is left out); one kind keeps its order."""
    order = {kind: index for index, kind in enumerate(cards)}
    return tuple(sorted((s for s in signals if s.kind in order), key=lambda s: order[s.kind]))
