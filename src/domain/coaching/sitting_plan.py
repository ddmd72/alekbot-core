"""What the coach means to do in a sitting, said when it opens one (COACHING_PLATFORM_RFC §5.3.2, §5.3.4). Pure.

A line of the unit plan says what a sitting is about. How the coach means to go through it with this client, today, it
decides at the opening, and without a record that decision lives in one reply. So an opening brings its plan, code keeps
it on the sitting's record, and the summary shows it whole on every message while the sitting is open.

**A plan** is `why` and one to eight parts, each a short name, a sentence and the ids it works on. Code numbers the parts
p1, p2 and on, in the order sent. The coach may name the part to leave out first when not all of it fits, so that what the
others build up to keeps its place: it is shown beside that part, and code never acts on it.

**Turns.** A sitting is measured in the client's messages, one of them with its reply being a turn. A type may ask that
each part of a new plan says how many it is meant to take (`Planned.turns`): an opening with a part that does not is
refused. A part added by a change may say it. What each part had, code counts (`sitting_state.turns_line`).

**The kernel's tool opens nothing.** `plan_schema` is the piece a type's opener puts into its own tool, as one parameter,
and hands on as it came: beside an opening it is the plan (`SittingInterface.open`), beside a later call while the
sitting is open it changes the plan (`SittingInterface.change_plan`).

| The piece comes | What it does |
|---|---|
| with an opening | it is the plan; an opening with none, or with one that does not hold, is refused with what to send |
| with an opening while the sitting is open and has a plan | nothing: the opening is a repeated one, and the plan that stands stays |
| with an opening while the sitting is open and has none (code opened it) | on the open sitting's own line, it becomes its plan, held to the same checks; on another line it is refused with the line that is open |
| with a later call, the sitting has a plan | `parts` are added under the next numbers, the parts `leave_out` names are left out, `why` is the reason |
| the same change again in its turn, or one sent by a later attempt of a turn that wrote the plan or changed it already | nothing |
| with a later call, a part that stood before the call sent again (same name, sentence and ids, and no other number of turns) | that part is not added again, nor put back when the call leaves it out; with nothing new left, nothing |
| with a later call, the sitting has none | it becomes the sitting's plan |

**The plan as first written stays.** A change stands under it with its reason; one part at least and eight at most stand
after it. A closed sitting keeps its plan and takes no change. The whole is bounded, since the summary never cuts it
(`PLAN_MAX`, with its changes `CHANGED_MAX`); a single text has no bound of its own. A refusal says everything that does
not hold at once, so that one more call sends it right.

**An id** is one the records know (`nameable.py`): what a line of the unit plan names in any of its versions, what every line
that names nothing works on, an entry of any of the kernel's lists, and what the type vouches for (`known`); and a thing the
plan has already. One that differs only by case is
stored as the known one, and a refusal names the known ones closest to what was sent first. A part may work on nothing
that has an id.

**What the plan touches** (`SittingPlan.touches`) is the ids of the parts that stand: a type's section shows by it only
what the sitting is about (`Standing.touched`, `PageRead.plan_keys`).

**Which box** keeps a plan is the type's declaration (`Planned`, on the box that makes sittings), with its own word for a
sitting, and the origins whose sittings are opened by code, with no coach there to plan. One reported afterwards, a day's
or a call's, is told whole at once and has none either.

This module holds the shapes and the checks of one concept, waiving the one-public-class rule (RFC §4.1).

Public interface:
    MAX_PARTS, PLAN_MAX, CHANGED_MAX
    Planned(word, unplanned, turns)                         a box's declaration
    PlanPart, PlanChange, SittingPlan                       the stored shapes; SittingPlan.parts_now, .touches
    plan_schema(word, turns=False) -> dict                  the piece of a type's own tool
    first_plan(raw, known, at, turn, word, turns=False) -> SittingPlan | str
    changed_plan(plan, raw, known, at, turn, word, turns=False) -> SittingPlan | str
    plan_problem(old, new, open_now) -> Optional[str]       why a stored plan may not become another
    plan_words(plan, say, clock) -> its lines, for the summary and the sitting's page
"""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Callable, Collection, Dict, Final, Iterable, List, Mapping, Optional, Tuple, Union

from .envelope import TurnRef
from .id_list import closest, id_list

MAX_PARTS: Final[int] = 8
# The whole of it, in characters: what an opening may bring, and what it may grow to with its changes. The summary shows
# it uncut, and the rest of the summary needs its room too (`summary.SUMMARY_MAX`).
PLAN_MAX, CHANGED_MAX = 3000, 3600
WHY, PARTS, NAME, TEXT, IDS, TURNS = "why", "parts", "name", "text", "ids", "turns"
LEAVE_OUT_FIRST, LEAVE_OUT = "leave_out_first", "leave_out"


@dataclass(frozen=True)
class Planned:
    """A box's sittings are opened with a plan. `word`: what the type calls a sitting, in its texts for the coach;
    `unplanned`: the box's origins whose sittings code opens; `turns`: whether each part of a new plan says how many of
    the client's messages it is meant to take."""

    word: str
    unplanned: Tuple[str, ...] = ()
    turns: bool = False


@dataclass(frozen=True)
class PlanPart:
    id: str                                         # p1, p2: code's
    name: str
    text: str
    ids: Tuple[str, ...] = ()
    turns: Optional[int] = None                     # the client's messages it is meant to take


@dataclass(frozen=True)
class PlanChange:
    at: datetime
    why: str
    added: Tuple[PlanPart, ...] = ()
    left_out: Tuple[str, ...] = ()
    turn: Optional[TurnRef] = None


@dataclass(frozen=True)
class SittingPlan:
    """`parts` as first written, `changes` in the order made; `leave_out_first` is a part's number, "" for none."""

    at: datetime
    why: str
    parts: Tuple[PlanPart, ...]
    leave_out_first: str = ""
    changes: Tuple[PlanChange, ...] = ()
    turn: Optional[TurnRef] = None

    @property
    def parts_ever(self) -> Tuple[PlanPart, ...]:
        return (*self.parts, *(p for c in self.changes for p in c.added))

    @property
    def parts_now(self) -> Tuple[PlanPart, ...]:
        """The parts that stand: the first ones and those added, without those left out."""
        gone = {number for c in self.changes for number in c.left_out}
        return tuple(p for p in self.parts_ever if p.id not in gone)

    @property
    def touches(self) -> Tuple[str, ...]:
        return tuple(dict.fromkeys(i for p in self.parts_now for i in p.ids))


# ----------------------------------------------------------------------------- the piece of a type's own tool


def plan_schema(word: str, turns: bool = False) -> Dict[str, Any]:
    """One parameter of the type's own tool; `word` is the type's for a sitting (`Planned.word`)."""
    def text(description: str) -> Dict[str, Any]:
        return {"type": "string", "description": description}

    part = {
        NAME: text("What you will call the part from here on: a few words."),
        TEXT: text("What the client does in it, and by what you will see that it came off: one sentence."),
        IDS: {"type": "array", "items": {"type": "string"}, "description": (
            "What the part works on, by the ids the records know: the things the unit plan's lines name, an entry of "
            "goals, situations, events or requests. By them the summary brings what else the records hold about these things. "
            "Leave it out when the part works on nothing that has an id.")},
        **({TURNS: {"type": "integer", "description": (
            "How many messages of the client's the part is meant to take, a whole number: one message of theirs with your "
            f"reply is a turn. Under every message the {word}'s state shows it beside those the part has had, and what is left "
            f"of the {word}.")}} if turns else {}),
    }
    return {
        "type": "object",
        "description": (
            f"What you mean to do in the {word}. It is kept on the record and shown to you whole under every message "
            f"while the {word} is open, so that a later reply sees what you decided at its start and does not have to "
            f"remember it. It binds nothing: the order stays free, and the plan can change. The call that "
            f"opens the {word} brings it and is refused without it. With a later call "
            f"while the {word} is open the same field changes the plan: parts are added, the ones leave_out names are "
            "left out, and why is the reason. The plan as first written stays, with each change under it."),
        "properties": {
            WHY: text("With the opening, why this plan today; with a change, what brought it. A few words."),
            PARTS: {"type": "array", "description": (
                f"The parts, one to {MAX_PARTS}; with a change, those to add. Code numbers them p1, p2 and on, in the "
                "order sent. The order binds nobody: what the client brings can open any part."),
                    "items": {"type": "object", "properties": part, "required": [NAME, TEXT, *([TURNS] if turns else [])]}},
            LEAVE_OUT_FIRST: text(
                "With the opening only: the number of the part to leave out first when not all of it fits, so that what "
                "the parts build up to keeps its place. It is shown beside that part; whether to leave it out is yours "
                "to decide."),
            LEAVE_OUT: {"type": "array", "items": {"type": "string"},
                        "description": "With a change only: the numbers of the parts now left out."},
        },
        "required": [WHY],
    }


# ----------------------------------------------------------------------------- what a call sent


@dataclass(frozen=True)
class _Sent:
    """The piece as it came, its parts not numbered yet."""

    why: str
    parts: Tuple[PlanPart, ...]
    first_out: str
    left_out: Tuple[str, ...]


def _line(value: Any) -> str:
    return " ".join(str(value).split()) if value is not None else ""


def _list(value: Any) -> Tuple[Any, ...]:
    return tuple(value) if isinstance(value, (list, tuple)) else () if value in (None, "") else (value,)


def _number(value: Any) -> str:
    """A part's number, sent as p3 or as 3."""
    said = _line(value).casefold()
    return f"p{said}" if said.isdigit() else said


def _turns(value: Any) -> Optional[int]:
    """A whole number above nothing, sent as a number or as its digits; None for anything else."""
    said = _line(int(value) if isinstance(value, float) and value.is_integer() else value)
    return int(said) if said.isascii() and said.isdigit() and int(said) > 0 else None


def _ids(value: Any, whole: Collection[str] = ()) -> Tuple[str, ...]:
    """Ids, or parts' numbers, as they come: a list, a text with commas, a JSON text (`id_list`). A text that is one of
    `whole` (ids known, casefolded) is that id, whatever commas it holds."""
    found: List[Any] = []
    for sent in _list(value):
        try:
            found += id_list(sent) if isinstance(sent, str) and _line(sent).casefold() not in whole else (sent,)
        except ValueError:                          # broken JSON: no record knows it, and the refusal shows it
            found.append(sent)
    return tuple(dict.fromkeys(said for said in map(_line, found) if said))


def _too_much(what: str, plan: SittingPlan, most: int) -> List[str]:
    """Measured as the summary shows it: each text quoted."""
    long = sum(len(line) + 1 for line in plan_words(plan, lambda text: json.dumps(text, ensure_ascii=False),
                                                    lambda at: "00:00 UTC"))
    return [f"{what} is {long} characters long, {long - most} more than the {most} it holds: say it in fewer words, or "
            "name fewer ids"] if long > most else []


def _sent(raw: Mapping[str, Any], known: Collection[str], owes_turns: bool = False) -> Tuple[_Sent, List[str]]:
    """What the piece says, and what in it does not hold. `owes_turns`: each part has to say its turns."""
    why = _line(raw.get(WHY))
    problems = [] if why else [f"{WHY} is missing: say the reason in a few words"]
    parts: List[PlanPart] = []
    strange: List[Tuple[str, int]] = []
    exact = frozenset(known)
    folded = {i.casefold(): i for i in known}
    for place, given in enumerate(_list(raw.get(PARTS)), start=1):
        if not isinstance(given, Mapping):
            problems.append(f"part {place} is no object: send its {NAME}, {TEXT} and {IDS}")
            continue
        name, text = _line(given.get(NAME)), _line(given.get(TEXT))
        ids = tuple(dict.fromkeys(i if i in exact else folded.get(i.casefold(), i)
                                  for i in _ids(given.get(IDS), folded)))
        lacks = [field for field, said in ((NAME, name), (TEXT, text)) if not said]
        if lacks:
            problems.append(f"part {place} has no {' and no '.join(lacks)}: send a short name and one sentence")
        turns = _turns(given.get(TURNS))
        if turns is None and (owes_turns or given.get(TURNS) not in (None, "")):
            problems.append(f"part {place} does not say its {TURNS}: send how many messages of the client's it is meant to "
                            "take, a whole number")
        strange += [(i, place) for i in ids if i not in exact]
        parts.append(PlanPart("", name, text, ids, turns))
    if strange:
        some = ", ".join(closest((i for i, _ in strange), known))
        problems.append(f"no record knows {', '.join(f'{i} (part {place})' for i, place in strange)}: name things by their ids"
                        + (f", such as {some}" if some else "") + ", or leave the id out")
    return _Sent(why, tuple(parts), _number(raw.get(LEAVE_OUT_FIRST)),
                 tuple(dict.fromkeys(_number(n) for n in _ids(raw.get(LEAVE_OUT))))), problems


def _refused(word: str, problems: Iterable[str]) -> str:
    return f"the plan of the {word} is not taken: {'; '.join(problems)}"


def _missing(word: str, turns: bool = False) -> str:
    return (f"the {word} has no plan yet, and it opens with one: send {WHY}, a few words, and {PARTS}, one to "
            f"{MAX_PARTS}, each with a {NAME}, a sentence ({TEXT}) and the {IDS} it works on"
            + (f", and its {TURNS}, how many messages of the client's it is meant to take" if turns else ""))


def _numbered(parts: Iterable[PlanPart], after: int = 0) -> Tuple[PlanPart, ...]:
    return tuple(replace(p, id=f"p{n}") for n, p in enumerate(parts, start=after + 1))


def _of(parts: Iterable[PlanPart]) -> str:
    return ", ".join(p.id for p in parts)


def first_plan(raw: Any, known: Collection[str], at: datetime, turn: Optional[TurnRef],
               word: str, turns: bool = False) -> Union[SittingPlan, str]:
    """The plan an opening brings, or everything it lacks in one sentence, so that one more call sends it whole."""
    if not isinstance(raw, Mapping) or not raw.get(PARTS):
        return _missing(word, turns)
    sent, problems = _sent(raw, known, turns)
    count = len(_list(raw.get(PARTS)))
    if count > MAX_PARTS:
        problems.append(f"it has {count} parts and holds {MAX_PARTS}: send the {MAX_PARTS} that matter most, and join or "
                        "drop the rest")
    numbers = [f"p{n}" for n in range(1, count + 1)]            # as sent, a part that does not read included
    if sent.first_out and sent.first_out not in numbers:
        problems.append(f"{LEAVE_OUT_FIRST} names no part of it: send one of {', '.join(numbers)}")
    if sent.left_out:
        problems.append(f"{LEAVE_OUT} is for a change of the plan later on: send only the parts you mean to do")
    plan = SittingPlan(at, sent.why, _numbered(sent.parts), sent.first_out, turn=turn)
    problems += _too_much("it", plan, PLAN_MAX)
    return _refused(word, problems) if problems else plan


# ----------------------------------------------------------------------------- a change


def _same(one: PlanPart, other: PlanPart) -> bool:
    """The same part, whatever its number and the order of its ids; one sent without its turns says nothing new of them."""
    return ((one.name, one.text, set(one.ids)) == (other.name, other.text, set(other.ids))
            and (None in (one.turns, other.turns) or one.turns == other.turns))


def _new(sent: Iterable[PlanPart], before: SittingPlan) -> Tuple[PlanPart, ...]:
    """The parts sent that did not stand in the plan before the call: one it leaves out at once stood there too."""
    return tuple(p for p in sent if not any(_same(p, held) for held in before.parts_now))


def _made_already(plan: SittingPlan, sent: _Sent, turn: TurnRef) -> bool:
    """Whether `turn` wrote what is sent: the plan, or a change, taken against the plan as it stood before it."""
    def of_turn(made: Union[SittingPlan, PlanChange]) -> bool:
        return made.turn is not None and made.turn.id == turn.id

    def alike(some: Tuple[PlanPart, ...], others: Tuple[PlanPart, ...]) -> bool:
        return len(some) == len(others) and all(map(_same, some, others))

    if of_turn(plan) and plan.why == sent.why and not sent.left_out and alike(plan.parts, sent.parts):
        return True
    return any(of_turn(change) and (change.why, set(change.left_out)) == (sent.why, set(sent.left_out))
               and alike(change.added, _new(sent.parts, replace(plan, changes=plan.changes[:n])))
               for n, change in enumerate(plan.changes))


def changed_plan(plan: Optional[SittingPlan], raw: Any, known: Collection[str], at: datetime, turn: Optional[TurnRef],
                 word: str, turns: bool = False) -> Union[SittingPlan, str]:
    """`plan` with the change `raw` under it, or why it is refused; `plan` itself for a repeated one (module
    docstring). With no plan yet, what is sent is the plan."""
    if plan is None:
        return first_plan(raw, known, at, turn, word, turns)
    if turn is not None and any(t is not None and t.id == turn.id and t.attempt < turn.attempt
                                for t in (plan.turn, *(c.turn for c in plan.changes))):
        return plan
    raw = raw if isinstance(raw, Mapping) else {}
    sent, problems = _sent(raw, (*plan.touches, *known))
    given = len(_list(raw.get(PARTS)))              # as sent, a part that does not read included: it is refused as that alone
    if turn is not None and _made_already(plan, sent, turn):
        return plan
    now = plan.parts_now
    left_out = tuple(n for n in sent.left_out if n in {p.id for p in now})
    gone = [n for n in sent.left_out if n not in left_out]
    stay = [p for p in now if p.id not in left_out]
    new = _new(sent.parts, plan)
    if sent.first_out and sent.first_out != plan.leave_out_first:
        problems.append(f"{LEAVE_OUT_FIRST} is said with the plan as first written: a part to drop now goes in {LEAVE_OUT}")
    if sent.parts and not (new or sent.left_out or problems):
        return plan
    if gone:
        problems.append(f"{LEAVE_OUT}: {', '.join(gone)} does not stand in the plan: send one of {_of(now)}")
    if not given and not sent.left_out:
        problems.append(f"it changes nothing: send {PARTS} to add, or {LEAVE_OUT} with the numbers of those left out")
    count = len(stay) + len(new)
    if count > MAX_PARTS:
        problems.append(f"{count} parts would stand and a plan holds {MAX_PARTS}: leave some out with {LEAVE_OUT}, or add "
                        "fewer")
    if count < 1 and given == len(sent.parts):
        problems.append(f"no part would stand: keep one, or close the {word}")
    change = PlanChange(at, sent.why, _numbered(new, len(plan.parts_ever)), left_out, turn)
    changed = replace(plan, changes=(*plan.changes, change))
    problems += _too_much("the plan with its changes", changed, CHANGED_MAX)
    return _refused(word, problems) if problems else changed


def plan_problem(old: Optional[SittingPlan], new: Optional[SittingPlan], open_now: bool) -> Optional[str]:
    """Why the stored plan `old` may not become `new`, or None: the store's invariant, whoever writes."""
    if new == old:
        return None
    if not open_now:
        return "a sitting's plan changes only while it is open"
    if old is not None and (new is None or replace(new, changes=new.changes[:len(old.changes)]) != old):
        return "a sitting keeps its plan as first written, and every change made to it"
    return None


# ----------------------------------------------------------------------------- its words


def _part_words(part: PlanPart, say: Callable[[str], str], first_out: str = "") -> str:
    return " · ".join(w for w in (f"{part.id} {part.name}: {say(part.text)}", ", ".join(part.ids),
                                  "the first to leave out when not all fits" if part.id == first_out else "") if w)


def plan_words(plan: SittingPlan, say: Callable[[str], str], clock: Callable[[datetime], str]) -> Tuple[str, ...]:
    """The plan line by line: its reason, its parts as first written, then each change on a line. `say` words a text of
    the coach's as the reader takes it (quoted in the summary), `clock` a moment (`value_words.clock_words`)."""
    names = {p.id: p.name for p in plan.parts_ever}
    lines = [f"why: {say(plan.why)}", *(_part_words(p, say, plan.leave_out_first) for p in plan.parts)]
    for change in plan.changes:
        what = [f"added {_part_words(p, say)}" for p in change.added]
        if change.left_out:
            what.append(f"left out {', '.join(f'{n} {names[n]}' for n in change.left_out)}")
        lines.append(f"changed {clock(change.at)}, {say(change.why)}: {'; '.join(what)}")
    return tuple(lines)
