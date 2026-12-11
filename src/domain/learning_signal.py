"""The facts the learning clock raises into a Learning project's run, and the card code places for each (owner decision
R1 (b), alek-ops `designs/learning_type_build_plan.md` §4). Pure: stdlib and domain.

Code already knows which threshold a word crossed, so ranking that known fact would add a miss and a cost and no
knowledge: the card is placed by a table, "signal kind -> card", the way an event's card is (`moment_index`), and the
ranker never sees a signal. The card files keep their `_by_code-signal_` names (the tree and the name parser read them).

A signal travels as one line of the run's `TurnEvent` (`signal <kind>: <fact>`), the fact being the plain sentence code
wrote ("word W3 'casa': the third fail after its first pass"). The line is material the event header introduces: the
model reads the fact, the pilot reads the kind. The daily round is no signal and no moment: it arrives as the event
header itself, pointing to the review skill, and carries no `signal` line.

At most `MAX_SIGNALS_PER_TURN` signals ride one run, the first by the table's priority (the order of `SIGNAL_CARDS`);
the clock keeps the rest for its next tick (`take_signals`), and the pilot caps what it reads again.

The module holds a kind, a signal and their table on purpose (one concept), waiving the one-public-class rule.

Public interface:
    LEARNING_CLOCK_ORIGIN, LEARNING_CLOCK_RUN_ORIGIN    `notify`'s origin_detail and the run's `run_origin`
    SignalKind, SIGNAL_CARDS, MAX_SIGNALS_PER_TURN
    CodeSignal(kind, fact)                              .line()
    parse_signal_line(line) -> Optional[CodeSignal]
    signals_in(lines) -> tuple[CodeSignal, ...]         the signals of a TurnEvent's lines, by priority, capped
    take_signals(signals) -> (taken, rest)              the clock's cut by priority
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import Final, Mapping, Optional, Sequence, Tuple

from .playbook import PLAYBOOK_ROOT

LEARNING_CLOCK_ORIGIN: Final[str] = "learning_clock"
LEARNING_CLOCK_RUN_ORIGIN: Final[str] = f"background:{LEARNING_CLOCK_ORIGIN}"
MAX_SIGNALS_PER_TURN: Final[int] = 3

_LINE_HEAD: Final[str] = "signal "
_KIND_END: Final[str] = ": "


class SignalKind(str, Enum):
    """A fact the clock raises. Its value is the card's moment word (`<kind>_by_code-signal_for_learning.md`)."""

    WORD_LEECH = "word-leech"


# Signal kind -> the card code places; the order is the table's priority (first wins when a run holds more than the cap).
SIGNAL_CARDS: Mapping[SignalKind, str] = MappingProxyType({
    SignalKind.WORD_LEECH: PLAYBOOK_ROOT + "moments/word-leech_by_code-signal_for_learning.md",
})
_PRIORITY = {kind: index for index, kind in enumerate(SIGNAL_CARDS)}


@dataclass(frozen=True)
class CodeSignal:
    """One raised fact: its kind and the sentence the model reads (one line, never empty)."""

    kind: SignalKind
    fact: str

    def __post_init__(self) -> None:
        if not self.fact.strip() or "\n" in self.fact or "\r" in self.fact:
            raise ValueError("a signal's fact is one non-empty line")

    def line(self) -> str:
        """The TurnEvent line that carries it: `signal <kind>: <fact>`."""
        return f"{_LINE_HEAD}{self.kind.value}{_KIND_END}{self.fact.strip()}"


def parse_signal_line(line: str) -> Optional[CodeSignal]:
    """The signal a TurnEvent line carries, or None for any other line (the round's own lines, a malformed one)."""
    text = line.strip()
    if not text.startswith(_LINE_HEAD):
        return None
    kind_text, sep, fact = text[len(_LINE_HEAD):].partition(_KIND_END)
    if not sep or not fact.strip():
        return None
    try:
        return CodeSignal(SignalKind(kind_text.strip()), fact.strip())
    except ValueError:
        return None


def _by_priority(signals: Sequence[CodeSignal]) -> Tuple[CodeSignal, ...]:
    return tuple(sorted(signals, key=lambda s: _PRIORITY[s.kind]))   # stable: one kind keeps its order


def take_signals(signals: Sequence[CodeSignal]) -> Tuple[Tuple[CodeSignal, ...], Tuple[CodeSignal, ...]]:
    """The signals one run carries (at most `MAX_SIGNALS_PER_TURN`, first by the table's priority) and the rest, which
    the clock raises on a later tick."""
    ordered = _by_priority(signals)
    return ordered[:MAX_SIGNALS_PER_TURN], ordered[MAX_SIGNALS_PER_TURN:]


def signals_in(lines: Sequence[str]) -> Tuple[CodeSignal, ...]:
    """The signals among a TurnEvent's lines, by the table's priority, capped at `MAX_SIGNALS_PER_TURN`."""
    found = [s for s in (parse_signal_line(line) for line in lines) if s is not None]
    return take_signals(found)[0]
