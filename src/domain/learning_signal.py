"""The facts code raises into a Learning project's run, and the card code places for each (owner decision R1 (b),
alek-ops `designs/learning_type_build_plan.md` §4; `decisions/learning_run_start_signals.md`). Pure: stdlib and domain.

Code already knows which threshold a word crossed, so ranking that known fact would add a miss and a cost and no
knowledge: the card is placed by a table, "signal kind -> card", the way an event's card is (`moment_index`), and the
ranker never sees a signal. The card files keep their `_by_code-signal_` names (the tree and the name parser read them).

A signal is found by code (`learning_signal_finders`) and travels as one line in the code-only `signals` of the run's
`TurnEvent` (`signal <kind>: <fact>`), the fact being the plain sentence code wrote ("word W3 "casa": the third fail
after its first pass"). The line is material the event header introduces: the model reads the fact, the pilot reads the
kind. A look-alike among the event's `lines` (a call file, a reply a model or the learner wrote) is never read as a
signal. Any run of a Learning project reads the signals its TurnEvent holds (`carries_signals`), the learning clock's
run among them; a goal's or an area's run never does. The daily round is no signal and no moment: it arrives as the clock's event
header itself, pointing to the review skill, and carries no `signal` line.

A fact line quotes every value it takes from the learner's records through `signal_value` (JSON-quoted, one line,
capped at `SIGNAL_VALUE_MAX` characters): the file is written by a model and the learner, so a value is data in quotes,
never text the line's reader could take for an instruction; the event header says so.

`SIGNAL_CARDS` is the one place a kind is registered, and its order is the priority (most first). Two sorts of kind:
- a raised kind (stored on `Project.clock`, one raise per fact): at most `MAX_SIGNALS_PER_TURN` are raised into one
  run, the first by that priority; the producer keeps the rest for a later run (`take_signals`), and the reader caps
  what it reads again (`signals_in`);
- a run-start kind (`RUN_START_KINDS`: a fact code computes afresh at the start of every run and never stores): outside
  the cap, so it never pushes a stored raise out of its run. None exists yet.
A new kind is one `SignalKind` value and one `SIGNAL_CARDS` entry at its place in the order (and, for a run-start kind,
its `RUN_START_KINDS` entry).

The module holds a kind, a signal and their table on purpose (one concept), waiving the one-public-class rule.

Public interface:
    LEARNING_CLOCK_ORIGIN, LEARNING_CLOCK_RUN_ORIGIN    `notify`'s origin_detail and the run's `run_origin`
    SignalKind, SIGNAL_CARDS, RUN_START_KINDS, MAX_SIGNALS_PER_TURN, SIGNAL_VALUE_MAX
    CodeSignal(kind, fact, subject="")                  .line()
    signal_value(text) -> str                           a record's value as a fact line quotes it
    carries_signals(project_type, run_origin) -> bool   whether a run reads `signal` lines at all
    parse_signal_line(line, cards) -> Optional[CodeSignal]
    signals_in(lines, cards, run_start) -> tuple        a TurnEvent's signals by priority: raises capped, run-start not
    take_signals(signals, cards) -> (taken, rest)       the producer's cut of raises by priority
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from types import MappingProxyType
from typing import AbstractSet, Final, FrozenSet, Mapping, Optional, Sequence, Tuple

from .playbook import PLAYBOOK_ROOT
from .project_template import ProjectType

LEARNING_CLOCK_ORIGIN: Final[str] = "learning_clock"
LEARNING_CLOCK_RUN_ORIGIN: Final[str] = f"background:{LEARNING_CLOCK_ORIGIN}"
MAX_SIGNALS_PER_TURN: Final[int] = 3
SIGNAL_VALUE_MAX: Final[int] = 80

_LINE_HEAD: Final[str] = "signal "
_KIND_END: Final[str] = ": "


class SignalKind(str, Enum):
    """A fact code raises. Its value is the card's moment word (`<kind>_by_code-signal_for_learning.md`)."""

    WORD_LEECH = "word-leech"


# Signal kind -> the card code places; the order is the table's priority (first wins when a run holds more than the cap).
SIGNAL_CARDS: Mapping[SignalKind, str] = MappingProxyType({
    SignalKind.WORD_LEECH: PLAYBOOK_ROOT + "moments/word-leech_by_code-signal_for_learning.md",
})
# The kinds code computes at the start of every run and never stores: outside the cap of raised signals.
RUN_START_KINDS: FrozenSet[SignalKind] = frozenset()


def signal_value(text: str, cap: int = SIGNAL_VALUE_MAX) -> str:
    """A value from the learner's records as a fact line carries it: whitespace collapsed to one line, cut at `cap`
    characters, JSON-quoted (the pattern of `tutor_call_block`)."""
    return json.dumps(" ".join(str(text).split())[:cap], ensure_ascii=False)


@dataclass(frozen=True)
class CodeSignal:
    """One raised fact: its kind, the sentence the model reads (one line, never empty) and what it is about (a record
    id, a word's for a leech; the line does not carry it, so a signal read back from a line has none)."""

    kind: SignalKind
    fact: str
    subject: str = ""

    def __post_init__(self) -> None:
        if not self.fact.strip() or "\n" in self.fact or "\r" in self.fact:
            raise ValueError("a signal's fact is one non-empty line")

    def line(self) -> str:
        """The TurnEvent line that carries it: `signal <kind>: <fact>`."""
        return f"{_LINE_HEAD}{self.kind.value}{_KIND_END}{self.fact.strip()}"


def carries_signals(project_type: str, run_origin: str) -> bool:
    """Whether a run reads `signal` lines from its TurnEvent: any run of a Learning project, and the learning clock's
    run (which is always one)."""
    return project_type == ProjectType.LEARNING.value or run_origin == LEARNING_CLOCK_RUN_ORIGIN


def parse_signal_line(line: str, cards: Mapping[SignalKind, str] = SIGNAL_CARDS) -> Optional[CodeSignal]:
    """The signal a TurnEvent line carries, or None for any other line (the round's own lines, a malformed one, a kind
    `cards` does not register)."""
    text = line.strip()
    if not text.startswith(_LINE_HEAD):
        return None
    kind_text, sep, fact = text[len(_LINE_HEAD):].partition(_KIND_END)
    kind = next((k for k in cards if k.value == kind_text.strip()), None)
    if not sep or not fact.strip() or kind is None:
        return None
    return CodeSignal(kind, fact.strip())


def _priority(cards: Mapping[SignalKind, str]) -> Mapping[SignalKind, int]:
    return {kind: index for index, kind in enumerate(cards)}


def take_signals(signals: Sequence[CodeSignal], cards: Mapping[SignalKind, str] = SIGNAL_CARDS
                 ) -> Tuple[Tuple[CodeSignal, ...], Tuple[CodeSignal, ...]]:
    """The raised signals one run carries (at most `MAX_SIGNALS_PER_TURN`, first by the order of `cards`; one kind
    keeps its order) and the rest, which the producer raises on a later run."""
    priority = _priority(cards)
    ordered = tuple(sorted(signals, key=lambda s: priority[s.kind]))
    return ordered[:MAX_SIGNALS_PER_TURN], ordered[MAX_SIGNALS_PER_TURN:]


def signals_in(lines: Sequence[str], cards: Mapping[SignalKind, str] = SIGNAL_CARDS,
               run_start: AbstractSet[SignalKind] = RUN_START_KINDS) -> Tuple[CodeSignal, ...]:
    """The signals among a TurnEvent's lines, by the order of `cards`: the raised ones capped at
    `MAX_SIGNALS_PER_TURN`, every run-start one (`run_start`) besides them."""
    found = [s for s in (parse_signal_line(line, cards) for line in lines) if s is not None]
    raised, _rest = take_signals([s for s in found if s.kind not in run_start], cards)
    priority = _priority(cards)
    return tuple(sorted([*raised, *(s for s in found if s.kind in run_start)], key=lambda s: priority[s.kind]))
