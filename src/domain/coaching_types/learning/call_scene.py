"""What code knows of the scene a call of a course plays (COACHING_PLATFORM_RFC §5.6.2). Pure: stdlib and domain.

A scene is a plan line's `call`, or its `practice` (`plan_scenes.py`): words for the voice partner, which code never
interprets. What can be said of it without
guessing comes from records that name each other.

**Which scene waits** (`waiting`), the first row that holds. `call_course.py` puts the intake before them and a spent unit's
final task before the third:

| The scene | Of which line |
|---|---|
| the `call` of today's lesson, while it was not held as a call | that line; the call is the lesson |
| the `call` that is due | an agreed call's line (below); else the last line with a `call` the course has reached (`_due`); the call is the lesson |
| the `practice` of the lesson held last, or its `call`, which was held by then or waits no longer | that line; a practice. A `call` that names check tasks is passed over for the lesson before it: a check is run once |
| nothing of these, as before any lesson, after the trial alone, or after a first line that was a check: the coming line's `call`, or its `practice` | that line; the first is the lesson, the second a practice |

**A `call` not held goes on waiting, and never for ever** (`_due`). The coming line's is due once an agreed lesson day has
come since the last lesson (any later day, when none are agreed): before that the learner still has the last lesson's
matter to practise. One the course has left behind stays due until the next line with a `call` is reached, whatever became
of that one, or until lessons were held on `LET_GO_AFTER` lines after it, since a plan the learner's word keeps free of
calls has no next one. **A plan from before the two fields** has lines without a scene: one held then leaves nothing to practise,
and the coming line's `call` is given as it was, from the day after.

**A call that was sent and that nobody has read yet** (`call_unread.py`) was held, though no lesson of its line is on record.
While the bot still tries to read it the line counts as called, so its `call` is not asked for a second time; the call that
comes meanwhile is a practice. Given up, it leaves its line with no judgement, and the `call` waits again, told as a repeat.
Its mark names the line of the plan version the call was held by: a newer version made since, inside that day, asks for the
`call` again.

**Which line's scene an agreed call plays** (`agreed_line`). A plan dates no line, since a missed day only moves it. A
call agreed for a day stands apart, as an entry of `events` with its date, and the event names no line. So:

| Asked | Answered by |
|---|---|
| is an event a call? | its text names the voice partner by his name, in Latin or Cyrillic letters, in any case. Nothing else in the records says it: an agreement worded without the name is no call here, and the call has the scene it had without this |
| does it stand for today? | its date is today or past, it has no outcome, and no call since that date is on record |
| which line is it of? | the first line from the pointer on whose `call` was not held yet, when the plan in force cites the event, or when no more lines stand before it than lesson days were agreed from the plan's day to the call's: had each been held, the line's turn would have come. A line further on is not of this call: its lessons were never due |

With no such event or line a call has the scene it had without this (`call_course.py`'s table).

**Which phrases belong to a scene** (`scene_of`, `Scene.holds`), each by an exact name and none by a likeness of words:

| A phrase belongs when | Read from |
|---|---|
| a lesson brought it that ran this line, or one before it since the unit's last call | the `words` of the lesson's record, and the line it ran |
| the line, or one of those before it, words it among the phrases it brings | the line's `to_say` (`word_lists.to_say`) |
| it stands in quotes in a phrase item the line names | the pack's copy |

A lesson on a line the plan in force no longer has led to no scene of that plan. The theme a phrase is filed under is no
sign, since one theme holds many scenes.

**Whether a scene was played before** (`UnitPlan.was_played`, `played`): a lesson held as a call is on record for its line; a call of
it was sent and not read; the last call reviewed
names its task; an unsent call is kept a week with what it opened with (`lesson_call.py`). One older than that, or whose
scene the coach has written anew since, is not known, and nothing is said of it. That a call opened with a scene does not say how far it
got, so what is told is no more than that.

**What the call is told of itself** (`first_call`, `agreed_words`, `real_talk`): that no call of the course is on record; the
event in its own words, where a length agreed stands, which no field holds; and the dated situation the plan in force, or
the event, cites, while it is at most `TALK_NEAR` days ahead. No field has its hour, so on its own day it is told that the
talk may be over.

Public interface:
    CourseLine = (SittingLine, its fields)
    UnitPlan(on, lines, ran, cites, last, unread)       the plan in force: its day, its lines, the unit's sittings, each with the id its
                                                line has in this plan ("": none), and what it cites; `last`: the lesson held last and its
                                                line, of an earlier unit when this one had none yet
                                                `unread`: `call_unread.unread_lines`
        .called(line_id), .was_called(line), .was_played(line) -> bool;  .left_unread(line) -> Optional[date]
        .after(line) -> Optional[CourseLine]
    Waiting(line, text, practice)               a scene, the line it is of, and whether playing it is a practice
    scene_text(fields) -> str                   a line's `call`, else its `practice`
    waiting(facts, unit, today, had_today, coming, agreed) -> Optional[Waiting]      the first two rows
    last_lessons(unit, today, coming) -> Optional[Waiting]                the last two
    played(facts, kept, text) -> bool           whether the last call reviewed, or one of `kept`, the scenes of the calls kept
                                                unsent, opened with it
    Scene(words, phrases)                       .holds(record_id, word) -> bool
    first_call(facts, unit) -> bool
    last_call(facts, unit) -> Optional[date]    the day of the last call on record
    agreed_call(facts, unit) -> Optional[ValueRecord]
    agreed_line(facts, unit, coming, agreed) -> Optional[CourseLine]
    scene_of(line, unit, phrase_records) -> Scene
    agreed_words(agreed) -> str
    real_talk(facts, unit, agreed) -> str
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Final, FrozenSet, Iterable, Iterator, Mapping, Optional, Tuple

from ...code_signal import cut_at_word
from ...coaching.api import Facts, SittingLine, SittingRecord, ValueRecord, agreed_days
from .card_facts import away, said_day, undecided
from .course_cards import TALK_NEAR
from .vocabulary import CALL_PACE, CALL_RESULT, CALL_TASK, CALL_UNREAD, SENT_CALL_ORIGIN
from .word_lists import quoted, same_phrase, to_say

CourseLine = Tuple[SittingLine, Mapping[str, Any]]
EVENTS, SITUATIONS = "events", "situations"
WORDS_MAX: Final[int] = 200
LET_GO_AFTER: Final[int] = 3
_CALL, _PRACTICE = "call", "practice"
_PARTNER: Final = re.compile(r"\b(?:l[eé]l[iy]k|л[еёє]л[иі]к|льол[иі]к)", re.IGNORECASE)
_MAY_BE_OVER: Final[str] = " (it may be over by the time of this call)"
_OF_CALLS: Final[Tuple[str, ...]] = (CALL_RESULT, CALL_TASK, CALL_PACE, CALL_UNREAD)


@dataclass(frozen=True)
class UnitPlan:
    """See the module docstring."""

    on: Optional[date] = None
    lines: Tuple[CourseLine, ...] = ()
    ran: Tuple[Tuple[str, SittingRecord], ...] = ()
    cites: Tuple[str, ...] = ()
    last: Optional[Tuple[CourseLine, SittingRecord]] = None
    unread: Tuple[Tuple[SittingLine, Optional[date]], ...] = ()

    def called(self, line: str) -> bool:
        """Whether a call is on record as a lesson of the line, or was sent for it and is still to be read."""
        return any(i == line and s.origin == SENT_CALL_ORIGIN for i, s in self.ran) or any(
            over is None and self.id_of(at) == line for at, over in self.unread)

    def was_called(self, at: SittingLine) -> bool:
        """The same of a line as a sitting names it, whichever version of the plan that is."""
        mine = self.id_of(at)
        runs = (*self.ran, *((("", self.last[1]),) if self.last is not None else ()))
        return any((s.line == at or i and i == mine) and s.origin == SENT_CALL_ORIGIN for i, s in runs) or (at, None) in self.unread

    def left_unread(self, at: SittingLine) -> Optional[date]:
        """The day a call sent for the line was given up unread; None for no such call."""
        return next((over for line, over in reversed(self.unread) if line == at), None)

    def was_played(self, at: SittingLine) -> bool:
        return self.was_called(at) or self.left_unread(at) is not None

    def id_of(self, at: SittingLine) -> str:
        """The id the line has in this plan; "" when it has none, or nothing ran it."""
        return next((i for i, s in self.ran if i and s.line == at), at.line if any(at == a for a, _ in self.lines) else "")

    def after(self, line: CourseLine) -> Optional[CourseLine]:
        """The line that follows `line`; `line` itself when this plan does not hold it."""
        n = next((n for n, (at, _) in enumerate(self.lines) if at == line[0]), None)
        return line if n is None else next(iter(self.lines[n + 1:]), None)


@dataclass(frozen=True)
class Scene:
    """What names the phrases of a scene: the ids its lessons brought, and the phrases its line words."""

    words: FrozenSet[str] = frozenset()
    phrases: Tuple[str, ...] = ()

    def holds(self, record_id: str, word: str) -> bool:
        return record_id in self.words or any(same_phrase(said, word) for said in self.phrases)


@dataclass(frozen=True)
class Waiting:
    """See the module docstring."""

    line: CourseLine
    text: str
    practice: bool


def _said(fields: Mapping[str, Any], name: str) -> str:
    return " ".join(str(fields.get(name) or "").split())


def scene_text(fields: Mapping[str, Any]) -> str:
    return _said(fields, _CALL) or _said(fields, _PRACTICE)


def _asks_a_call(fields: Mapping[str, Any]) -> bool:
    return bool(_said(fields, _CALL))


def first_call(facts: Facts, unit: UnitPlan) -> bool:
    """Only a review quotes a file, so evidence quoted from one is of a call. One never sent is on no record."""
    return not (any(kind in facts.latest_evidence for kind in _OF_CALLS)
                or any(e.source.file for e in facts.latest_evidence.values())
                or any(s.origin == SENT_CALL_ORIGIN for _, s in unit.ran))


def _call_days(facts: Facts, unit: UnitPlan) -> Iterator[date]:
    yield from (e.envelope.on for kind, e in facts.latest_evidence.items() if kind in _OF_CALLS or e.source.file)
    yield from (s.performed_on for _, s in unit.ran if s.origin == SENT_CALL_ORIGIN)


def last_call(facts: Facts, unit: UnitPlan) -> Optional[date]:
    return max(_call_days(facts, unit), default=None)


def agreed_call(facts: Facts, unit: UnitPlan) -> Optional[ValueRecord]:
    """The agreed call that stands for today: of several the latest, since a call held since it was held for them all."""
    due = [(on, e) for on, e in undecided(facts, EVENTS) if on <= facts.day and _PARTNER.search(str(e.fields.get("text") or ""))]
    if not due or any(day >= due[-1][0] for day in _call_days(facts, unit)):
        return None
    return due[-1][1]


def _cited(cites: Iterable[str]) -> FrozenSet[str]:
    """What is cited, `<attribute>:<key>`, without the version of it that was cited."""
    return frozenset(cite.partition("=")[0] for cite in cites)


def agreed_line(facts: Facts, unit: UnitPlan, coming: Optional[CourseLine],
                agreed: Optional[ValueRecord]) -> Optional[CourseLine]:
    ids = [at.line for at, _ in unit.lines]
    if agreed is None or coming is None or coming[0].line not in ids:
        return None
    here = ids.index(coming[0].line)
    found = next((n for n in range(here, len(ids)) if _asks_a_call(unit.lines[n][1]) and not unit.called(ids[n])), None)
    if found is None:
        return None
    due = len(agreed_days(facts, unit.on, agreed.fields["date"] - timedelta(days=1))) if unit.on is not None else 0
    return unit.lines[found] if found <= max(here, due) or f"{EVENTS}:{agreed.key}" in _cited(unit.cites) else None


def _turn_has_come(facts: Facts, unit: UnitPlan) -> bool:
    """Whether a lesson day has come since the lesson held last, or since the plan was made."""
    last = unit.last[1].performed_on if unit.last is not None else None
    since = max((d for d in (last, unit.on - timedelta(days=1) if unit.on is not None else None) if d is not None), default=None)
    if since is None or since >= facts.day:
        return True
    week = [since + timedelta(days=n) for n in range(1, 8)]
    return bool(agreed_days(facts, week[0], facts.day)) or not agreed_days(facts, week[0], week[-1])


def _due(facts: Facts, unit: UnitPlan, had_today: bool, coming: Optional[CourseLine]) -> Optional[CourseLine]:
    ids = [at.line for at, _ in unit.lines]
    if coming is None or coming[0].line not in ids:
        return None
    here = ids.index(coming[0].line)
    held = {ids.index(i) for i, _ in unit.ran if i in ids}
    reached = [n for n, (_, fields) in enumerate(unit.lines) if _asks_a_call(fields) and (
        n < here or n in held or n == here and not had_today and _turn_has_come(facts, unit))]
    if not reached or unit.called(ids[reached[-1]]):
        return None
    return unit.lines[reached[-1]] if len([n for n in held if n > reached[-1]]) < LET_GO_AFTER else None


def waiting(facts: Facts, unit: UnitPlan, today: Optional[CourseLine], had_today: bool, coming: Optional[CourseLine],
            agreed: Optional[CourseLine]) -> Optional[Waiting]:
    """The scene of a call that is a lesson (the first two rows); `today`: the line of today's lesson, None for one of no
    line."""
    own = today if today is not None and not unit.was_called(today[0]) else None
    for line in (own, agreed, _due(facts, unit, had_today, coming)):
        if line is not None and _asks_a_call(line[1]):
            return Waiting(line, _said(line[1], _CALL), False)
    return None


def _to_practise(line: CourseLine) -> Optional[Waiting]:
    """A `call` read here was held, or it no longer waits for its lesson: `waiting` had it first."""
    fields = line[1]
    text = _said(fields, _PRACTICE) or ("" if fields.get("check_tasks") else _said(fields, _CALL))
    return Waiting(line, text, True) if text else None


def last_lessons(unit: UnitPlan, today: Optional[CourseLine], coming: Optional[CourseLine]) -> Optional[Waiting]:
    """The last two rows."""
    last = today or (unit.last[0] if unit.last is not None else None)
    if last is not None and scene_text(last[1]):
        by_id = {at.line: (at, fields) for at, fields in unit.lines}
        earlier = (by_id[i] for i, s in reversed(unit.ran) if i in by_id and s.line != last[0])
        found = next((w for w in map(_to_practise, (last, *earlier)) if w is not None), None)
        if found is not None:
            return found
    if today is not None and not scene_text(today[1]):
        return None                                     # a plan from before the two fields
    text = scene_text(coming[1]) if coming is not None else ""
    return Waiting(coming, text, not _asks_a_call(coming[1])) if coming is not None and text else None


def played(facts: Facts, kept: Iterable[str], text: str) -> bool:
    result = facts.latest_evidence.get(CALL_RESULT)
    named = (*kept, *((str(result.fields.get("task") or ""),) if result is not None else ()))
    return any(" ".join(said.split()) == text for said in named)


def _leading(unit: UnitPlan, line: str) -> Tuple[CourseLine, ...]:
    """The lines of the plan before `line`, back to the last one whose call was held."""
    ids = [at.line for at, _ in unit.lines]
    end = ids.index(line) if line in ids else 0
    begin = max((n + 1 for n in range(end) if unit.called(ids[n])), default=0)
    return unit.lines[begin:end]


def scene_of(line: CourseLine, unit: UnitPlan, phrase_records: Iterable[Mapping[str, Any]]) -> Scene:
    at, fields = line
    here = unit.id_of(at)
    before = _leading(unit, here)
    of = {here, *(a.line for a, _ in before)} - {""}
    words = frozenset(str(w) for i, s in unit.ran if i in of or s.line == at for w in s.record.get("words") or ())
    said = [p for f in (fields, *(f for _, f in before)) for p in to_say(f.get("to_say"))]
    return Scene(words, tuple(dict.fromkeys([*said, *quoted(fields.get("items") or (), phrase_records)])))


def agreed_words(agreed: Optional[ValueRecord]) -> str:
    return cut_at_word(" ".join(str(agreed.fields.get("text") or "").split()), WORDS_MAX) if agreed is not None else ""


def real_talk(facts: Facts, unit: UnitPlan, agreed: Optional[ValueRecord]) -> str:
    """The soonest one cited, with its day."""
    cited = _cited((*unit.cites, *(agreed.cites if agreed is not None else ())))
    for on, v in undecided(facts, SITUATIONS):
        if f"{SITUATIONS}:{v.key}" in cited and 0 <= (on - facts.day).days <= max(TALK_NEAR):
            said = cut_at_word(" ".join(str(v.fields.get("text") or "").split()), WORDS_MAX)
            return f"{said_day(on)}, {away(facts, on)}{_MAY_BE_OVER if on == facts.day else ''}: {said}"
    return ""
