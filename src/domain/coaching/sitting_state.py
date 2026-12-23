"""How each part of a sitting's plan stands, said by the coach with every answer (COACHING_PLATFORM_RFC §5.3.2, §5.3.4).
Pure.

The plan (`sitting_plan.py`) stands under every message while the sitting is open. What it cannot say is what became of
it: which part was not reached, which is in work, which is finished and how it went. The coach alone knows that, so it
says it in a required key of its answer object (`SITTING_STATE`, the host's hook `answer_fields`): every part as it
stands, on every reply. Code keeps it on the sitting's record and shows it under the next message.

**The value** is one string: a part's number, then `not reached`, `in work`, or `finished` with a mark, `alone`,
`with_help` or `not_done` (tried, and it did not come right). `none` where no part is due.

| The run | The parts due | No state in it |
|---|---|---|
| a message of the client's; a sitting with a plan is open, or this reply opens or closes it | its parts, as the plan stands after the reply's tools | a miss |
| a message of the client's, no such sitting | none | nothing |
| the review of a call; a sitting of the call's day has a plan | its parts | a miss |
| the review of a call, else | none | nothing |
| the day's message, a reminder, any other run code starts; the fold; the keep-alive | none: never read | nothing |

**Which sitting** (`stated_sitting`): the open one, else the day's last. After the client's own message a state is due only
from one that was open at some moment of the run; a whole one said when none is due goes to the day's last all the same.
A closed sitting takes the state too, and its close is not judged again: the state is what the coach says of its plan,
and no rule of a close reads it.

**A miss** is a reply with no key, one that says `none`, and one of which nothing reads. The state kept before it stays,
the time of the miss beside it (`missed`), and the next message says so. So nothing erases a state: a run that says
nothing leaves it as it was, and the next reply that says it puts it right.

**A value that reads in part keeps what reads.** Each part stands by itself, so a part that was read is as good as in a
whole value, and one that was not keeps what was said of it before; the next message names those (`unread`). What reads
is only the words above, in their order, after the part's number and, if it is said, its name: other words, a `finished`
with no mark and two answers for one part are no answer, never a guess. A semicolon or a new line starts afresh, and what
follows something unread before the next one is unread too, so that no part takes the words of its neighbour. A number
the plan has not, or has left out, is passed over.

**Of two runs the later started wins** (`started`): one that began earlier and ended later changes nothing, and neither
does the same run heard twice.

**Code never changes a mark.** A finished part whose ids have no answer in the sitting is shown with `no answer
recorded`: the record is missing, or the mark is wrong, and the coach knows which.

This module holds the shapes, the reading and the words of one concept, waiving the one-public-class rule (RFC §4.1).

Public interface:
    SITTING_STATE                                           the key's name
    PartState(id, stands, mark), SittingState               the stored shapes
    StateOutcome, StateStep(outcome, state, due, unread)    what came of one run's value
    state_field(words) -> AnswerField                       the key, in the types' own words for a sitting
    stated_sitting(sittings, day, since, turn) -> Optional[SittingRecord]
    next_state(plan, state, value, at, started) -> StateStep
    state_problem(old, new) -> Optional[str]                why a stored state may not become another
    state_rows(plan, state, lacks, cap) -> its lines, for the open sitting
    state_line(plan, state, cap) -> str                     the counts and names, for a closed one
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date, datetime
from enum import Enum
from typing import TYPE_CHECKING, Callable, Dict, Final, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from ..answer_field import AnswerField
from .names import PartMark, PartStands, SittingStatus
from .sitting_plan import PlanPart, SittingPlan

if TYPE_CHECKING:
    from .records import SittingRecord

SITTING_STATE: Final[str] = "sitting_state"
NOTHING_DUE: Final[str] = "none"
_READ: Final[int] = 4000                            # characters of a value looked at: eight parts, their names said too

_SAID: Final[Mapping[Tuple[str, ...], Tuple[PartStands, Optional[PartMark]]]] = {
    ("not", "reached"): (PartStands.NOT_REACHED, None),
    ("in", "work"): (PartStands.IN_WORK, None),
    **{("finished", *mark.value.split("_")): (PartStands.FINISHED, mark) for mark in PartMark},
}
_MARKED: Final[Mapping[Optional[PartMark], str]] = {PartMark.ALONE: ", alone", PartMark.WITH_HELP: ", with help"}
_NUMBER = re.compile(r"\b(p\d{1,4})\b")
_WORD = re.compile(r"[^\W_]+")


@dataclass(frozen=True)
class PartState:
    id: str                                         # the part's number in the plan
    stands: PartStands
    mark: Optional[PartMark] = None                 # of a finished one alone


@dataclass(frozen=True)
class SittingState:
    """`at`: when the parts were said (None: not yet); `missed`: when a later reply said nothing of them; `started`: when
    the latest run heard began; `unread`: the parts the latest value did not say."""

    parts: Tuple[PartState, ...] = ()
    at: Optional[datetime] = None
    started: Optional[datetime] = None
    missed: Optional[datetime] = None
    unread: Tuple[str, ...] = ()


class StateOutcome(str, Enum):
    """What came of one run's value, for the log."""

    KEPT = "kept"
    PARTLY = "partly"                               # what reads of it is kept
    MISSING = "missing"                             # a reply without the key
    NONE = "none"                                   # it says that nothing is due, and parts are
    UNREADABLE = "unreadable"
    OVERTAKEN = "overtaken"                         # a run that began later was heard first
    NOT_DUE = "not_due"
    FAILED = "failed"                               # the store did not take it, or not in time

    @property
    def missed(self) -> bool:
        return self in (StateOutcome.PARTLY, StateOutcome.MISSING, StateOutcome.NONE, StateOutcome.UNREADABLE)


@dataclass(frozen=True)
class StateStep:
    """`state`: what the record holds after the run; `due`: the parts it was asked for; `unread`: those it did not say."""

    outcome: StateOutcome
    state: Optional[SittingState] = None
    due: Tuple[str, ...] = ()
    unread: Tuple[str, ...] = ()


# ----------------------------------------------------------------------------- the key


def state_field(words: Iterable[str]) -> AnswerField:
    """The key as the model is told of it; `words`: what the type calls a sitting (`Planned.word`)."""
    word = " or ".join(dict.fromkeys(words))
    return AnswerField(SITTING_STATE, (
        f"How the parts of the {word}'s plan stand once this reply is sent. Code keeps it on the record of the {word} and "
        "shows it to you under the next message: by it a later reply knows what was gone through, how it went and what was "
        "not reached. Nothing else tells it, and the next reply puts a wrong one right. "
        f"It is due in an answer to the client while a {word} with a plan is open, the reply that opens or closes it "
        f"included, and in the review of a call when the {word} of that day has a plan: every part that stands, one this "
        "reply adds too, by its number (they follow the order you send the parts in) and how it stands: not reached; in "
        "work; or finished with one mark, alone (without your help), with_help, or not_done (tried, and it did not come "
        "right). A semicolon goes between two parts. It asks for nothing: the order stays free, and a part may well stay "
        f"not reached. In every other answer write {NOTHING_DUE}."))


# ----------------------------------------------------------------------------- which sitting


def stated_sitting(sittings: Iterable[SittingRecord], day: date, since: Optional[datetime] = None,
                   turn: str = "") -> Optional[SittingRecord]:
    """The sitting of `day` with a plan that a state is of: the open one, else the last. `since`, the start of a run of
    the client's own message in the turn `turn`: only one that was open during it, or that an earlier attempt of the turn
    closed."""
    held = [s for s in sittings if s.performed_on == day and s.plan is not None and (
        since is None or s.closed_at is None or s.closed_at >= since or bool(turn) and s.closed_turn == turn)]
    return max(held, key=lambda s: (s.status is SittingStatus.OPEN, s.opened_at, s.seq), default=None)


# ----------------------------------------------------------------------------- the value


def _words(text: str) -> Tuple[str, ...]:
    return tuple(_WORD.findall(text.casefold()))


def _read(value: str, parts: Sequence[PlanPart]) -> Dict[str, PartState]:
    """The parts a value says, by their numbers: numbers that stand together share the words after them."""
    text = " ".join(value[:_READ].casefold().replace("\n", ";").split())
    for part in parts:                              # a name may hold a semicolon, or what reads as a number
        name = " ".join(part.name.casefold().split())
        text = re.sub(rf"\b{part.id}\b[\s\W]*{re.escape(name)}(?!\w)", f"{part.id} ", text)
    found: Dict[str, Set[Optional[PartState]]] = {}
    for piece in text.split(";"):
        before, *rest = _NUMBER.split(piece)
        reads = not _words(before)
        ahead: List[str] = []
        for number, after in zip(rest[::2], rest[1::2]):
            ahead.append(number)
            words = _words(after)
            if not words:
                continue
            said = _SAID.get(words) if reads else None
            reads = said is not None
            for one in ahead:
                found.setdefault(one, set()).add(PartState(one, *said) if said is not None else None)
            ahead = []
    known = {p.id for p in parts}
    return {number: one for number, said_of in found.items() if number in known and len(said_of) == 1
            for one in said_of if one is not None}


def next_state(plan: SittingPlan, state: Optional[SittingState], value: Optional[str], at: datetime,
               started: datetime) -> StateStep:
    """The state after a run that began at `started` and said `value` at `at` (None: its reply had no key)."""
    due = tuple(p.id for p in plan.parts_now)
    if state is not None and state.started is not None and started <= state.started:
        return StateStep(StateOutcome.OVERTAKEN, state, due)
    said = _read(value, plan.parts_now) if value is not None else {}
    if not said:
        outcome = (StateOutcome.MISSING if value is None or not value.strip() else
                   StateOutcome.NONE if _words(value) == (NOTHING_DUE,) else StateOutcome.UNREADABLE)
        return StateStep(outcome, replace(state or SittingState(), missed=at, started=started, unread=()), due, due)
    held = {**{p.id: p for p in (state.parts if state is not None else ())}, **said}
    unread = tuple(number for number in due if number not in said)
    parts = tuple(held[p.id] for p in plan.parts_ever if p.id in held)
    return StateStep(StateOutcome.PARTLY if unread else StateOutcome.KEPT,
                     SittingState(parts, at, started, None, unread), due, unread)


def state_problem(old: Optional[SittingState], new: Optional[SittingState]) -> Optional[str]:
    """Why the stored state `old` may not become `new`, or None: the store's invariant, whoever writes."""
    if old is None or new == old:
        return None
    if new is None or {p.id for p in old.parts} - {p.id for p in new.parts}:
        return "what was said of a sitting's parts is never erased"
    if old.started is not None and (new.started is None or new.started <= old.started):
        return "a run that began earlier does not change a sitting's state"
    return None


# ----------------------------------------------------------------------------- its words


def _clip(name: str, cap: int) -> str:
    return name if not cap or len(name) <= cap else f"{name[:cap - 1].rstrip()}…"


def _by_stand(plan: SittingPlan, state: Optional[SittingState],
              word: Callable[[PlanPart, Optional[PartMark]], str]) -> Dict[str, List[str]]:
    """The parts that stand, worded, by how they stand; "" for those nothing was said of."""
    said = {p.id: p for p in (state.parts if state is not None else ())}
    groups: Dict[str, List[str]] = {}
    for part in plan.parts_now:
        one = said.get(part.id)
        stands = "" if one is None else PartMark.NOT_DONE.value if one.mark is PartMark.NOT_DONE else one.stands.value
        groups.setdefault(stands, []).append(word(part, one.mark if one is not None else None))
    return groups


_OPEN_WORDS: Final[Tuple[Tuple[str, str], ...]] = (
    (PartStands.FINISHED.value, "finished"), (PartMark.NOT_DONE.value, "did not come right"),
    (PartStands.IN_WORK.value, "in work"), (PartStands.NOT_REACHED.value, "not reached"), ("", "nothing said of"))
_CLOSED_WORDS: Final[Tuple[Tuple[str, str], ...]] = (
    (PartMark.NOT_DONE.value, "did not come right"), (PartStands.IN_WORK.value, "begun"),
    (PartStands.NOT_REACHED.value, "not reached"), ("", "nothing said of"))


def state_rows(plan: SittingPlan, state: Optional[SittingState], lacks: Mapping[str, str], cap: int = 0) -> Tuple[str, ...]:
    """The parts that stand, a line for each way to stand. `lacks`: of a part, the ids no answer is recorded for, in
    words; said of a finished one alone. `cap`: the characters a name is cut at (0: whole)."""
    def word(part: PlanPart, mark: Optional[PartMark]) -> str:
        return "".join((f"{part.id} {_clip(part.name, cap)}", _MARKED.get(mark, ""),
                        f": no answer recorded for {lacks[part.id]}" if mark is not None and lacks.get(part.id) else ""))

    groups = _by_stand(plan, state, word)
    return tuple(f"{title}: {' · '.join(groups[key])}" for key, title in _OPEN_WORDS if key in groups)


def state_line(plan: SittingPlan, state: Optional[SittingState], cap: int = 0) -> str:
    """How a sitting went, by its plan's parts, on one line."""
    count = len(plan.parts_now)
    if state is None or not state.parts:
        return f"how its {count} part{'s' if count > 1 else ''} stood was not said"
    groups = _by_stand(plan, state, lambda part, mark: _clip(part.name, cap) + _MARKED.get(mark, ""))
    finished = groups.get(PartStands.FINISHED.value, [])
    first = f"{len(finished)} of {count} part{'s' if count > 1 else ''} finished"
    return " · ".join([f"{first}: {'; '.join(finished)}" if finished else first,
                       *(f"{title}: {'; '.join(groups[key])}" for key, title in _CLOSED_WORDS if key in groups),
                       *(["its last reply did not say, so this is as it stood before"] if state.missed else [])])
