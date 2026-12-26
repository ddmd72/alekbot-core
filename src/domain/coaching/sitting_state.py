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
| a message of the client's; a sitting with a plan is open as it comes, or this reply opens or closes it | its parts, as the plan stands after the reply's tools | a miss |
| a message of the client's, no such sitting | none | nothing |
| the review of a call; a sitting of the call's day is open with its plan | its parts | a miss |
| the review of a call, else | none | nothing |
| the day's message, a reminder, any other run code starts; the fold; the keep-alive | none: never read | nothing |

**Which sitting** (`stated_sitting`): the open one, else the day's last. After the client's own message a state is due only
from one that the run met open with its plan, or gave its plan, or closed: a run that began before the plan was there was
never shown it. A whole state said when none is due goes to the day's last all the same.
A sitting closed by the reply, or before it, takes the state of an answer to the client too, and its close is not judged
again: the state is what the coach says of its plan, and no rule of a close reads it. The review of a call says nothing of
a sitting that another run closed: its marks tell what came of the parts there, and the call was no part of it.

**A miss** is a reply with no key, one that says `none`, and one of which nothing reads. The state kept before it stays,
the time of the miss beside it (`missed`), and the next message says so. So nothing erases a state: a run that says
nothing leaves it as it was, and the next reply that says it puts it right.

**A value that reads in part keeps what reads.** Each part stands by itself, so a part that was read is as good as in a
whole value, and one that was not keeps what was said of it before; the next message names those (`unread`). What reads
is only the words above, in their order, after the part's number and, if it is said, its name; `alone` and `with_help`
read without `finished` too, since only a finished part takes them. A bare `not_done` reads so for a part that stood in
work or finished before: it was tried. Of any other part it may say that it is still to do, and is no answer, as other
words, a `finished` with no mark and two answers for one part are none: never a guess.
Numbers share the words after them when a comma, a slash, `and` or a space alone joins them; `to` or a dash between two is all from the one to the other; any other sign
there leaves those before it unread, and so do words that end in a colon, which head what comes next. A semicolon or a
new line starts afresh, and what follows words that do not read before the next one is unread too, so that no part takes
the words of its neighbour. A number the plan has not, or has left out, is passed over. A value longer than any state
(`_READ`) is not read at all: a miss.

**A bare number is a part's at the place of its id alone** (`1 in work; 2 not reached`): the reply that opens a sitting is
the first to say a state, and nothing has shown it the plan with `p1` yet. The value then names no part by its id, and the
stretch between two semicolons is numbers with one way to stand after them, and nothing else (`_with_ids`); a number
anywhere else is what it was, a word. Such a value reads whole or not at all: every part that stands must read by it. A
bare number may also count (`2 finished alone; 1 in work`, two parts and one), and a count never names every part once.

**Of two runs that said a state the later started wins** (`started`): one that began earlier and ended later changes
nothing, and neither does the same run heard twice. A miss overtakes nothing: it said nothing that could be newer, so the
state of a run that began before it is kept when it comes.

**Code never changes a mark.** A finished part whose ids have no answer in the sitting is shown with `no answer
recorded`: the record is missing, or the mark is wrong, and the coach knows which.

**Turns** (`turns_line`). A plan whose parts say how many of the client's messages they are meant to take is shown with how
many each had: every message is of one part, the one it came to (`part_in_work`, kept by `sittings.heard`): the part in
work by the state said last, the latest of several; with none in work (between two parts, or before a state was said or
could be read) the next one open, the first in the plan's order that is not finished. So a turn that is used up is always
some part's, and what is left and what is needed fall together. A part the plan left out is not in it any more, and
one that did not come right is finished: neither takes a turn. The message at work counts for the lesson's number and for no part yet.
The message that opened the sitting is before the plan and none of its turns: the first is the one after it.
What a sitting holds is what the plan as first written came to, so that a part left out makes room and one added takes it.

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
    part_in_work(plan, state) -> str                        the part a message coming now is of; "": no plan, or all finished
    turns_line(plan, state, message_parts) -> str           what was planned and had, "" for a plan without turns
    state_line(plan, state, cap) -> str                     the counts and names, for a closed one; what the plan left out too
"""
from __future__ import annotations

import re
from collections import Counter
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
_READ: Final[int] = 4000                            # the longest value read, in characters: eight parts, their names too

_SAID: Final[Mapping[Tuple[str, ...], Tuple[PartStands, Optional[PartMark]]]] = {
    ("not", "reached"): (PartStands.NOT_REACHED, None),
    ("in", "work"): (PartStands.IN_WORK, None),
    **{("finished", *mark.value.split("_")): (PartStands.FINISHED, mark) for mark in PartMark},
    **{tuple(mark.value.split("_")): (PartStands.FINISHED, mark) for mark in (PartMark.ALONE, PartMark.WITH_HELP)},
}
_NOT_DONE: Final[Tuple[str, ...]] = tuple(PartMark.NOT_DONE.value.split("_"))      # said bare: of a part tried before
_MARKED: Final[Mapping[Optional[PartMark], str]] = {PartMark.ALONE: ", alone", PartMark.WITH_HELP: ", with help"}
_NUMBER = re.compile(r"\b(p\d{1,4})\b")
_TOGETHER = re.compile(r"[\s,/]*(?:\band\b[\s,/]*)?")    # between two numbers that share the words after them
_THROUGH = re.compile(r"\s*(?:\bto\b|[-–—])\s*")         # between the first and the last of a stretch
_HEADS = re.compile(r":\W*$")                         # words that head what comes next, not what stands before them
_WORD = re.compile(r"[^\W_]+")
_WAYS = "|".join(r"[\W_]+".join(said) for said in sorted((*_SAID, _NOT_DONE), key=len, reverse=True))
_BARE = re.compile(r"\b\d{1,4}\b")
_BARE_SAID = rf"\d{{1,4}}(?:(?:{_THROUGH.pattern}|(?!\d){_TOGETHER.pattern})\d{{1,4}})*[^\w;,]*\b(?:{_WAYS})\b"
_BARE_PIECE = re.compile(rf"\W*{_BARE_SAID}(?:[\s,.]+(?:and\s+)?{_BARE_SAID})*\W*")   # numbers, how they stand, no more


@dataclass(frozen=True)
class PartState:
    id: str                                         # the part's number in the plan
    stands: PartStands
    mark: Optional[PartMark] = None                 # of a finished one alone


@dataclass(frozen=True)
class SittingState:
    """`at`: when the parts were said (None: not yet); `started`: when the run that said them began; `missed`: when a reply
    heard after it said nothing of them; `unread`: the parts the latest value did not say."""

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
    OVERTAKEN = "overtaken"                         # a run that began later has said its state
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
        f"included, and in the review of a call while the {word} of that day is open with its plan: every part that stands, one this "
        "reply adds too, by its number (they follow the order you send the parts in) and how it stands: not reached; in "
        "work; or finished with one mark, alone (without your help), with_help, or not_done (tried, and it did not come "
        "right). A semicolon goes between two parts. It asks for nothing: the order stays free, and a part may well stay "
        f"not reached. In every other answer write {NOTHING_DUE}."))


# ----------------------------------------------------------------------------- which sitting


def stated_sitting(sittings: Iterable[SittingRecord], day: date, since: Optional[datetime] = None,
                   turn: str = "") -> Optional[SittingRecord]:
    """The sitting of `day` with a plan that a state is of: the open one, else the last. `since`, the start of a run of
    the client's own message in the turn `turn`: only one that it met open with its plan or gave its plan, or that the
    turn closed, in an earlier attempt too."""
    def owed(sitting: SittingRecord, plan: SittingPlan) -> bool:
        if since is None or turn and sitting.closed_turn == turn:
            return True
        own = bool(turn) and plan.turn is not None and plan.turn.id == turn
        return (own or plan.at <= since) and (sitting.closed_at is None or sitting.closed_at >= since)

    held = [s for s in sittings if s.performed_on == day and s.plan is not None and owed(s, s.plan)]
    return max(held, key=lambda s: (s.status is SittingStatus.OPEN, s.opened_at, s.seq), default=None)


# ----------------------------------------------------------------------------- the value


def _words(text: str) -> Tuple[str, ...]:
    return tuple(_WORD.findall(text.casefold()))


def _stretch(first: str, last: str, parts: Sequence[PlanPart]) -> Tuple[str, ...]:
    """The plan's own numbers from `first` to `last`, whichever is the lower."""
    low, high = sorted((int(first[1:]), int(last[1:])))
    return tuple(p.id for p in parts if low <= int(p.id[1:]) <= high)


def _unnamed(text: str, part: PlanPart) -> str:
    """`text` without the part's name after its number: a name may hold a semicolon, or what reads as a number. A name
    whose words are how the part stands, or begin it, stays when nothing else says it."""
    name = " ".join(part.name.casefold().split())

    def bare(met: re.Match[str]) -> str:
        after = _NUMBER.split(text[met.end():].partition(";")[0], maxsplit=1)[0]
        said = _words(name) if (*_words(name), *_words(after)) in _SAID else ()
        return f"{part.id} {' '.join(said)} "

    return re.sub(rf"\b{part.id}\b[\s\W]*{re.escape(name)}(?!\w)", bare, text)


def _with_ids(text: str, parts: Sequence[PlanPart]) -> str:
    """`text` with `p` before each bare number that stands at the place of a part's id (module docstring)."""
    if _NUMBER.search(text):
        return text
    for part in parts:                              # its own name after its number, at the head of a stretch
        name = re.escape(" ".join(part.name.casefold().split()))
        text = re.sub(rf"((?:^|[;,])\W*){part.id[1:]}\b[^\w;,]*{name}(?!\w)", rf"\g<1>{part.id[1:]} ", text)
    return ";".join(_BARE.sub(lambda met: f"p{met.group()}", piece) if _BARE_PIECE.fullmatch(piece) else piece
                    for piece in text.split(";"))


def _read(value: str, parts: Sequence[PlanPart], tried: Set[str]) -> Dict[str, PartState]:
    """The parts a value says, by their numbers; none of one too long to be a state. `tried`: those that stood in work or
    finished before it, of which a bare `not_done` reads."""
    if len(value) > _READ:
        return {}
    said_bare = " ".join(value.casefold().replace("\n", ";").split())
    text = _with_ids(said_bare, parts)
    bare_numbers = text != said_bare
    for part in parts:
        text = _unnamed(text, part)
    found: Dict[str, Set[Optional[PartState]]] = {}
    for piece in text.split(";"):
        before, *rest = _NUMBER.split(piece)
        reads = not _words(before)
        ahead: List[str] = []                       # the numbers that wait for the words they share
        through, last = False, ""
        for number, after in zip(rest[::2], rest[1::2]):
            ahead.extend(_stretch(last, number, parts) if through else (number,))
            through, last = _THROUGH.fullmatch(after) is not None, number
            if through or _TOGETHER.fullmatch(after):
                continue
            words = _words(after)
            bare = words == _NOT_DONE
            said = _SAID.get(("finished", *words) if bare else words) if reads and not _HEADS.search(after) else None
            for one in ahead:
                known = said is not None and (not bare or one in tried)
                found.setdefault(one, set()).add(PartState(one, *said) if said is not None and known else None)
                reads = reads and (known or not words)
            ahead = []
    held = {p.id for p in parts}
    read = {number: one for number, said_of in found.items() if number in held and len(said_of) == 1
            for one in said_of if one is not None}
    return {} if bare_numbers and held - set(read) else read


def next_state(plan: SittingPlan, state: Optional[SittingState], value: Optional[str], at: datetime,
               started: datetime) -> StateStep:
    """The state after a run that began at `started` and said `value` at `at` (None: its reply had no key)."""
    due = tuple(p.id for p in plan.parts_now)
    if state is not None and state.started is not None and started <= state.started:
        return StateStep(StateOutcome.OVERTAKEN, state, due)
    tried = {p.id for p in (state.parts if state is not None else ()) if p.stands is not PartStands.NOT_REACHED}
    said = _read(value, plan.parts_now, tried) if value is not None else {}
    if not said:
        outcome = (StateOutcome.MISSING if value is None or not value.strip() else
                   StateOutcome.NONE if _words(value) == (NOTHING_DUE,) else StateOutcome.UNREADABLE)
        return StateStep(outcome, replace(state or SittingState(), missed=at, unread=()), due, due)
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
    said_anew = (new.parts, new.at, new.started) != (old.parts, old.at, old.started)      # else a miss noted beside it
    if said_anew and old.started is not None and (new.started is None or new.started <= old.started):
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


def part_in_work(plan: Optional[SittingPlan], state: Optional[SittingState]) -> str:
    if plan is None:
        return ""
    stands = {p.id: p.stands for p in (state.parts if state is not None else ())}
    parts = [p.id for p in plan.parts_now]
    at_work = [p for p in parts if stands.get(p) is PartStands.IN_WORK]
    still_open = [p for p in parts if stands.get(p) is not PartStands.FINISHED]
    return next(iter(at_work[-1:] or still_open), "")


def turns_line(plan: SittingPlan, state: Optional[SittingState], message_parts: Sequence[str]) -> str:
    """Said while a message of the client's is answered, the last one counted (module docstring)."""
    planned, number = sum(p.turns or 0 for p in plan.parts), len(message_parts)
    if not planned or not number:
        return ""
    had = Counter(message_parts[:-1])
    finished = {p.id for p in (state.parts if state is not None else ()) if p.stands is PartStands.FINISHED}
    parts = " · ".join(f"{p.id} {p.turns or 'no number'}/{had[p.id]}" for p in plan.parts_now)
    need = sum(max(1, (p.turns or 0) - had[p.id]) for p in plan.parts_now if p.id not in finished)
    return (f"TURNS · planned / had so far, this message not counted: {parts} · the whole lesson {planned} planned, this is "
            f"message {number} · turns left with this one: {max(0, planned - number + 1)}; the parts not finished still "
            f"need: {need}")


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
    """How a sitting went, by its plan's parts, on one line. A part left out on the way is not counted and is named, or a
    sitting cut short would read as one gone through whole."""
    count, stood = len(plan.parts_now), {p.id for p in plan.parts_now}
    gone = [_clip(p.name, cap) for p in plan.parts_ever if p.id not in stood]
    left_out = [f"left out: {'; '.join(gone)}"] if gone else []
    if state is None or not state.parts:
        return " · ".join([f"how its {count} part{'s' if count > 1 else ''} stood was not said", *left_out])
    groups = _by_stand(plan, state, lambda part, mark: _clip(part.name, cap) + _MARKED.get(mark, ""))
    finished = groups.get(PartStands.FINISHED.value, [])
    first = f"{len(finished)} of {count} part{'s' if count > 1 else ''} finished"
    return " · ".join([f"{first}: {'; '.join(finished)}" if finished else first,
                       *(f"{title}: {'; '.join(groups[key])}" for key, title in _CLOSED_WORDS if key in groups), *left_out,
                       *(["its last reply did not say, so this is as it stood before"] if state.missed else [])])
