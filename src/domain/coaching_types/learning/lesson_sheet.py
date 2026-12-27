"""The sheet of a lesson's call: what the voice partner plays from and what the call's review judges by (COACHING_PLATFORM_RFC
§5.6.2). Pure: stdlib and domain.

A lesson has two parts, one in the chat and one said aloud: the learner's homework of the evening is a call with Lelik. The
coach writes one sheet for it, with the lesson's plan, and writes it anew when the lesson ends, from what was really met.
It stands on the lesson's record (`call_sheet`), so exactly one waits, and a call takes the one it opened with along
(`OpenedSheet`): whatever is written later, its review judges what this call was given.

| Part | What it holds | At most |
|---|---|---|
| `call_gives` | what the call is for, in a sentence: what its review looks for first | 300 characters |
| `situation` | whom Lelik plays, what that person wants, the mood and its reason, the facts, the surprise, what the second run changes | 2000 |
| `settled` | when the scene is over | 300 |
| `look_for` | the things to hear, each by its id, with the moment that makes the learner need it | 1 to 6; 300 a moment |
| `teach` | what may be taught after the learner's own try: the point, the model, one cue. It has no id and gets no result | 2; 300 a part |
| `by_ear` | one passage he says word for word | 400 |
| `manner`, `pace` | how he talks and how fast; what is left out `call_talk.py` fills in | 300; one of `PACES` |

A sheet that breaks one of these is refused with what is wrong in it, all of it at once, and nothing of it is cut or
repaired: a text cut in the middle would send him into half a scene. A part it needs, sent in another form than a
text, is told as that and never as missing: it was sent. A sheet that names check tasks makes its call a measure
(`call_measure.py`), and a measure teaches nothing.

**Which sheet waits** (`sheet_waiting`) is one decision for everyone who asks: the voice block, the chat, the review.

| The first that holds | What a call now plays | Of the lesson |
|---|---|---|
| a call broke off that has not brought its lesson's in, and a redial still resumes it (`HeldCall.again`), and its lesson's sheet is still the one it opened with | that sheet, sent or not | yes: both halves are of one lesson |
| the latest lesson with a sheet owes its call: nobody rang, or no call brought it in and none is on its way | its sheet | yes |
| an earlier lesson does, the latest such | its sheet: a call not made is homework not done | yes (`late`) |
| a lesson has a sheet, but its call is in, or was sent and is being read or tried again | the latest one's once more, with one thing changed | no |
| none has a sheet | nothing | |

An earlier lesson's call is asked for no more once a later one did the same line, or has a sheet for it: that call settles the
line. A line is the same as `line_versions.same_line` says, since its number may change with the unit's plan; `versions` are the
saved plans of the lessons' units.
A call "of no lesson" is practice: what is heard in it is evidence, and no lesson is judged by it.

**What becomes of a lesson's call** (`HeldCall`) is told by whoever reads the learner's inbox and the evidence
(`kept_calls.py`), which alone decides how it stands: a lesson with none was not rung for, as far as anything shows. Whoever
speaks of a call only words it (`strands.py`). The module holds one concept and its shapes, waiving the one-public-class rule (RFC §4.1).

Public interface:
    LookFor(id, moment), Teach(point, model, cue)
    Sheet(call_gives, situation, settled, look_for, teach=(), by_ear="", manner="", pace=None)
                                .ids, .words, .checks, .measure
    parse_sheet(raw, known) -> Sheet | str      what the coach sent, or why it does not hold (sentences)
    sheet_text(sheet) -> str                    the stored form
    sheet_of(text) -> Optional[Sheet]           a stored one; None when the text is none, which its reader logs
    sheet_block(sheet, named) -> str            model text: what Lelik is given of it, a part left empty left out whole
    left_open(sheet, answered) -> ids           what it looked for and nothing answered
    sheet_schema() -> dict                      the piece of a tool's declaration by which a coach sends one
    OpenedSheet(lesson, line, sheet)            the sheet a call opened with and the lesson it is of
    CallStands, HeldCall(lesson, stands, on, until=None, again=None), CallsOf
    call_of(calls, lesson) -> Optional[HeldCall]     how a lesson's call stands; None: nobody rang for it
    Waiting(opened, of_lesson, late=False)
    sheet_waiting(sittings, calls) -> Optional[Waiting]
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Any, Awaitable, Callable, Collection, Dict, Final, List, Mapping, Optional, Sequence, Tuple, Union

from ...coaching.api import Outcome, PlanRecord, SittingLine, SittingRecord, same_line
from ...voice_pace import VoicePace
from .call_measure import Measure
from .call_talk import CALL_MAX, GIVES_MAX, PACES, TALK_MAX, pace_of
from .lesson_rule import CALL_FIELD, OWED, SHEET_FIELD, is_check, is_word

SETTLED_MAX: Final[int] = 300
LOOK_FOR_MAX: Final[int] = 6
MOMENT_MAX: Final[int] = 300
TEACH_MAX: Final[int] = 2
TEACH_PART_MAX: Final[int] = 300
BY_EAR_MAX: Final[int] = 400

GIVES, SITUATION, SETTLED, LOOK_FOR, TEACH = "call_gives", "situation", "settled", "look_for", "teach"
BY_EAR, MANNER, PACE = "by_ear", "manner", "pace"
ID, MOMENT = "id", "moment"
POINT, MODEL, CUE = "point", "model", "cue"
_TEXTS: Final[Mapping[str, int]] = {GIVES: GIVES_MAX, SITUATION: CALL_MAX, SETTLED: SETTLED_MAX, BY_EAR: BY_EAR_MAX,
                                    MANNER: TALK_MAX}
_NEEDED: Final[Tuple[str, ...]] = (GIVES, SITUATION, SETTLED)
_FIELDS: Final[Tuple[str, ...]] = (*_TEXTS, LOOK_FOR, TEACH, PACE)


@dataclass(frozen=True)
class LookFor:
    id: str
    moment: str


@dataclass(frozen=True)
class Teach:
    point: str
    model: str
    cue: str


@dataclass(frozen=True)
class Sheet:
    """See the module docstring."""

    call_gives: str
    situation: str
    settled: str
    look_for: Tuple[LookFor, ...]
    teach: Tuple[Teach, ...] = ()
    by_ear: str = ""
    manner: str = ""
    pace: Optional[VoicePace] = None

    @property
    def ids(self) -> Tuple[str, ...]:
        return tuple(sought.id for sought in self.look_for)

    @property
    def words(self) -> Tuple[str, ...]:
        """Those of them that are the learner's own words."""
        return tuple(i for i in self.ids if is_word(i))

    @property
    def checks(self) -> Tuple[str, ...]:
        """Those of them that are check tasks."""
        return tuple(i for i in self.ids if is_check(i))

    @property
    def measure(self) -> Optional[Measure]:
        return Measure.CHECK if self.checks else None


# ----------------------------------------------------------------------------- what the coach sends


def _said(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _unfit(what: str, value: Any) -> List[str]:
    """A part that was sent, and is no text (module docstring)."""
    return [f"{what} is a text"] if value and not isinstance(value, str) else []


def _absent(value: Any) -> bool:
    return not value or isinstance(value, str) and not value.strip()


def _over(what: str, text: str, limit: int) -> List[str]:
    return [f"{what} has {len(text)} characters and may have {limit}"] if len(text) > limit else []


def _entries(raw: Any) -> List[Any]:
    return list(raw) if isinstance(raw, (list, tuple)) else [raw] if raw not in (None, "") else []


def _looked_for(raw: Any, known: Mapping[str, str], problems: List[str]) -> Tuple[LookFor, ...]:
    found: Dict[str, LookFor] = {}
    for n, entry in enumerate(_entries(raw), start=1):
        what = f"{LOOK_FOR} {n}"
        if not isinstance(entry, Mapping):
            problems.append(f"{what} is an object with {ID} and {MOMENT}")
            continue
        sent, moment = _said(entry.get(ID)), _said(entry.get(MOMENT))
        id_ = known.get(sent.casefold(), "")
        problems += _unfit(f"the {ID} of {what}", entry.get(ID))
        if _absent(entry.get(ID)):
            problems.append(f"{what} names nothing by its {ID}")
        elif sent and not id_:
            problems.append(f"{what} names {sent!r}, which is no id of a word, an item, a can-do or a check task")
        elif id_ in found:
            problems.append(f"{id_} stands in {LOOK_FOR} twice")
        problems += _unfit(f"the {MOMENT} of {what}", entry.get(MOMENT))
        if _absent(entry.get(MOMENT)):
            problems.append(f"{what} has no {MOMENT}")
        problems += _over(f"the {MOMENT} of {what}", moment, MOMENT_MAX)
        if id_ and moment:
            found.setdefault(id_, LookFor(id_, moment))
    if not _entries(raw):
        problems.append(f"{LOOK_FOR} names at least one thing to hear")
    if len(_entries(raw)) > LOOK_FOR_MAX:
        problems.append(f"{LOOK_FOR} has {len(_entries(raw))} entries and may have {LOOK_FOR_MAX}")
    return tuple(found.values())


def _taught(raw: Any, problems: List[str]) -> Tuple[Teach, ...]:
    found: List[Teach] = []
    for n, entry in enumerate(_entries(raw), start=1):
        given = {name: entry.get(name) for name in (POINT, MODEL, CUE)} if isinstance(entry, Mapping) else {}
        parts = {name: _said(value) for name, value in given.items()}
        absent = [name for name in (POINT, MODEL, CUE) if _absent(given.get(name))]
        if absent:
            problems.append(f"{TEACH} {n} has no {', no '.join(absent)}")
        for name, text in parts.items():
            problems += _unfit(f"the {name} of {TEACH} {n}", given[name])
            problems += _over(f"the {name} of {TEACH} {n}", text, TEACH_PART_MAX)
        if parts and all(parts.values()):
            found.append(Teach(parts[POINT], parts[MODEL], parts[CUE]))
    if len(_entries(raw)) > TEACH_MAX:
        problems.append(f"{TEACH} has {len(_entries(raw))} entries and may have {TEACH_MAX}")
    return tuple(found)


def parse_sheet(raw: Any, known: Collection[str]) -> Union[Sheet, str]:
    """`known`: the ids a sheet may name, those the lesson's plan may (`SittingInterface.nameable`), taken in any case and
    kept as they are known."""
    if not isinstance(raw, Mapping):
        return f"a call's sheet is an object with {', '.join(_NEEDED)} and {LOOK_FOR}"
    problems: List[str] = []
    texts = {name: _said(raw.get(name)) for name in _TEXTS}
    for name in _NEEDED:
        problems += [f"it has no {name}"] if _absent(raw.get(name)) else _unfit(name, raw.get(name))
    for name, limit in _TEXTS.items():
        problems += _over(name, texts[name], limit)
    look_for = _looked_for(raw.get(LOOK_FOR), {i.casefold(): i for i in known}, problems)
    teach = _taught(raw.get(TEACH), problems)
    pace = pace_of(raw.get(PACE))
    if pace is None and raw.get(PACE) not in (None, ""):
        problems.append(f"{PACE} is one of {', '.join(p.value for p in PACES)}")
    if teach and any(is_check(sought.id) for sought in look_for):
        problems.append(f"a call that looks for a check task measures and teaches nothing, so it has no {TEACH}")
    problems += [f"a sheet has no field {name!r}" for name in raw if name not in _FIELDS]
    if problems:
        return "; ".join(problems)
    return Sheet(texts[GIVES], texts[SITUATION], texts[SETTLED], look_for, teach, texts[BY_EAR], texts[MANNER], pace)


# ----------------------------------------------------------------------------- the stored form


def _record(sheet: Sheet) -> Dict[str, Any]:
    held = {GIVES: sheet.call_gives, SITUATION: sheet.situation, SETTLED: sheet.settled,
            LOOK_FOR: [{ID: sought.id, MOMENT: sought.moment} for sought in sheet.look_for],
            TEACH: [{POINT: t.point, MODEL: t.model, CUE: t.cue} for t in sheet.teach], BY_EAR: sheet.by_ear,
            MANNER: sheet.manner, PACE: sheet.pace.value if sheet.pace is not None else ""}
    return {name: value for name, value in held.items() if value}


def sheet_text(sheet: Sheet) -> str:
    return json.dumps(_record(sheet), ensure_ascii=False)


def sheet_of(text: Any) -> Optional[Sheet]:
    """Read by its shape alone: an id the course has dropped since, a limit made smaller or a part added since takes no
    sheet away."""
    try:
        held = json.loads(text)
        sheet = Sheet(held[GIVES], held[SITUATION], held[SETTLED],
                      tuple(LookFor(s[ID], s[MOMENT]) for s in held[LOOK_FOR]),
                      tuple(Teach(t[POINT], t[MODEL], t[CUE]) for t in held.get(TEACH, ())),
                      held.get(BY_EAR, ""), held.get(MANNER, ""), pace_of(held.get(PACE)))
    except (ValueError, TypeError, KeyError, AttributeError):
        return None
    said = (sheet.call_gives, sheet.situation, sheet.settled, sheet.by_ear, sheet.manner,
            *(v for s in sheet.look_for for v in (s.id, s.moment)), *(v for t in sheet.teach for v in (t.point, t.model, t.cue)))
    return sheet if sheet.look_for and all(isinstance(v, str) for v in said) else None


# ----------------------------------------------------------------------------- what is read of it


def sheet_block(sheet: Sheet, named: Mapping[str, str]) -> str:
    """`named`: what each id stands for, in words he can listen for; an id with none is given as it is. How he talks is no
    part of it: `manner` and `pace` go to the block's own (`call_talk.py`)."""
    parts = [f"What the call is for: {sheet.call_gives}", f"The situation: {sheet.situation}",
             f"It is settled when: {sheet.settled}",
             "\n".join(["To listen for, each with the moment that makes them need it:",
                        *(f"- {named.get(s.id) or s.id}: {s.moment}" for s in sheet.look_for)])]
    if sheet.teach:
        parts.append("\n".join(["To teach, once they have tried by themselves:",
                                *(f"- {t.point}. The model: {t.model} The cue: {t.cue}" for t in sheet.teach)]))
    if sheet.by_ear:
        parts.append(f"To be understood by ear, said word for word: {sheet.by_ear}")
    return "\n\n".join(parts)


def left_open(sheet: Sheet, answered: Collection[str]) -> Tuple[str, ...]:
    return tuple(i for i in sheet.ids if i not in answered)


def sheet_schema() -> Dict[str, Any]:
    def text(description: str, limit: int) -> Dict[str, Any]:
        return {"type": "string", "description": f"{description} At most {limit} characters."}

    def entries(description: str, fields: Mapping[str, Any]) -> Dict[str, Any]:
        return {"type": "array", "description": description,
                "items": {"type": "object", "properties": dict(fields), "required": list(fields)}}

    return {
        "type": "object",
        "description": (
            "The sheet of the lesson's call with Lelik. The learner's homework of the evening is that call, so every lesson "
            "has one, and the lesson counts once its call is in. Lelik knows nothing of the lesson but this sheet and plays "
            "from it; the review of the call then judges by it, and by nothing else. So it says what is particular to "
            "tonight, and a thing that is not on it is neither heard nor judged. A new sheet takes the place of the one "
            "before. One that is over a limit is not taken, and nothing of it is cut."),
        "properties": {
            GIVES: text("What the call is for, in one sentence: what the learner is to do in it by themselves. The review "
                        "looks for it first, and the lesson does not count when it never came up.", GIVES_MAX),
            SITUATION: text("Whom Lelik is, what that person wants, their mood and its reason, every fact the talk may need, "
                            "one surprise, and what is different when the scene is played a second time. He makes up what is "
                            "missing here, and may then contradict the task the learner was given.", CALL_MAX),
            SETTLED: text("By what he sees that the scene is over.", SETTLED_MAX),
            LOOK_FOR: entries(
                f"What the call is to show, 1 to {LOOK_FOR_MAX} things. Each gets a result by its id: managed alone, with "
                "help, not managed, or its moment never came.",
                {ID: {"type": "string", "description": "The id of a word of the learner's, an item, a can-do or a check task."},
                 MOMENT: text("What Lelik says or does that makes the learner need it, without saying it first: what he has "
                              "said is no longer the learner's own.", MOMENT_MAX)}),
            TEACH: entries(
                f"What Lelik may teach once the learner has tried, at most {TEACH_MAX}; none in a call that looks for a check "
                "task. He teaches from these words and from no rule of his own. It gets no result.",
                {POINT: text("What is wrong, or what makes the difference.", TEACH_PART_MAX),
                 MODEL: text("The model, word for word.", TEACH_PART_MAX),
                 CUE: text("The one thing to do, in a few words.", TEACH_PART_MAX)}),
            BY_EAR: text("One passage the learner is to understand by ear and act on, word for word as he is to say it, its "
                         "numbers written as words.", BY_EAR_MAX),
            MANNER: text("How he talks with this learner now: how long his sentences are, whether new words come in, how much "
                         "of the learner's own language, how hard he presses. Left out, code goes by the stage.", TALK_MAX),
            PACE: {"type": "string", "enum": [p.value for p in PACES],
                   "description": "How fast he speaks. Left out, code goes by the pace the learner asked for, else by the level."},
        },
        "required": [*_NEEDED, LOOK_FOR],
    }


# ----------------------------------------------------------------------------- a lesson's call


@dataclass(frozen=True)
class OpenedSheet:
    """`lesson`: the key of the lesson's record; `line`: the plan line it runs."""

    lesson: str
    line: SittingLine
    sheet: Sheet


class CallStands(str, Enum):
    UNSENT = "unsent"           # held, and lies in the learner's inbox until `until`
    SENT = "sent"               # sent, and being read
    UNREAD = "unread"           # its review failed; code tries again until `until`
    GIVEN_UP = "given_up"       # sent and never read, and nothing tries again by itself
    NOT_UP = "not_up"           # read, and what it was for did not come up in it
    READ = "read"               # read, and it said no more: its lesson has it, or was not judged by it


_ON_ITS_WAY: Final[Tuple[CallStands, ...]] = (CallStands.SENT, CallStands.UNREAD)


@dataclass(frozen=True)
class HeldCall:
    """A call that opened with the sheet of `lesson`, held on `on`. `again`: that sheet, while a call that begins now goes on
    with this one (`lesson_call.resumes`); `played`: the sheet it opened with, as
    far as that is still read. Neither is a part of how the call stands."""

    lesson: str
    stands: CallStands
    on: date
    until: Optional[date] = None
    again: Optional[OpenedSheet] = field(default=None, compare=False)
    played: Optional[Sheet] = field(default=None, compare=False)


CallsOf = Callable[[str, str], Awaitable[Tuple[HeldCall, ...]]]         # (user_id, slug) -> the calls, the oldest first


def call_of(calls: Sequence[HeldCall], lesson: str) -> Optional[HeldCall]:
    """One on its way comes before any other of the lesson, since it alone needs nothing of the learner; else the last."""
    mine = [c for c in calls if c.lesson == lesson]
    return next((c for c in reversed(mine) if c.stands in _ON_ITS_WAY), mine[-1] if mine else None)


@dataclass(frozen=True)
class Waiting:
    """What a call now plays; `of_lesson`: whether it is of the lesson; `late`: a debt, of a lesson another came after (module
    docstring)."""

    opened: OpenedSheet
    of_lesson: bool
    late: bool = False


def sheet_waiting(sittings: Sequence[SittingRecord], calls: Sequence[HeldCall],
                  versions: Sequence[PlanRecord] = ()) -> Optional[Waiting]:
    owed = {s.envelope.id: sheet_of(s.record.get(SHEET_FIELD)) for s in sittings if s.record.get(CALL_FIELD) == OWED}
    resumed = next((c.again for c in reversed(calls) if c.again is not None and owed.get(c.lesson) == c.again.sheet), None)
    if resumed is not None:
        return Waiting(resumed, True)
    latest: Optional[OpenedSheet] = None
    settled: List[SittingLine] = []             # the lines that lessons after the one looked at did, or have a sheet for
    for lesson in sorted(sittings, key=lambda s: (s.performed_on, s.seq), reverse=True):
        if not isinstance(lesson.line, SittingLine):
            continue
        sheet, line = sheet_of(lesson.record.get(SHEET_FIELD)), lesson.line
        if sheet is not None:
            opened = OpenedSheet(lesson.envelope.id, lesson.line, sheet)
            held = call_of(calls, opened.lesson)
            if lesson.record.get(CALL_FIELD) == OWED and (held is None or held.stands not in _ON_ITS_WAY) and not any(
                    same_line(line, later, versions) for later in settled):
                return Waiting(opened, True, late=latest is not None)
            latest = latest or opened
        if sheet is not None or lesson.outcome is Outcome.DONE:
            settled.append(line)
    return Waiting(latest, False) if latest is not None else None
