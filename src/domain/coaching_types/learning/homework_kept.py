"""The homework of the lessons held: which one waits for the learner's answer, and which was written and not given
(COACHING_PLATFORM_RFC §5.4.9, §5.6.2). Pure.

A close may write the homework as a message of its own, which code gives the learner a little later. Until then it is on
the lesson as a kept text (`kept_text.py`), not on its record: it is not set, nobody has it to do, and no card says that it
waits. When the post broke off nobody knows whether they have it, so it counts as homework they may answer and is never
called set.

**A lesson with a call of its own** (`lesson_rule.CALL_FIELD`) has that call for its homework, and the call alone answers it:
what stands on its record is the task the learner was given for it. So such a lesson waits for no answer here, and a word
that they did it answers nothing. Once the call is in (`homework_is_in`) the homework is done: no task of it is given any
more, none is asked for, and none is written on it, whoever ends the lesson.

An answer (`homework_done`) belongs to the lesson that set the homework. The learner says "done" and names no lesson, so
code finds it: the latest one whose homework has no answer yet, one of today included, since homework that arrives after
the goodbye is often done the same evening. The lesson still open comes last: its homework was set minutes ago, and what
they tell of at its beginning is the one before.

Public interface:
    kept_homework(lesson) -> KeptText | None         its homework, written and not known to be given
    homework_is_in(record) -> bool                   the lesson's call, which was its homework, is in
    has_homework(lesson) -> bool                     the learner has some of it, or may have
    owes_its_call(lesson) -> bool                    it has a call of its own, and that is not in
    sets_homework(lesson) -> bool                    it has some that an answer is waited for
    answers(facts) -> frozenset of ids               the lessons whose homework has an answer, as the facts hold them
    answered_of(sittings, today, answered) -> id | None     the lesson an answer given now is about
    goes_by_itself(kept, facts) -> bool              whether code will still give it
"""
from __future__ import annotations

from datetime import date
from typing import Any, Collection, FrozenSet, Mapping, Optional, Sequence

from ...coaching.api import Facts, KeptState, KeptText, SittingRecord
from .lesson_ops import HOMEWORK_PARAM, homework_set
from .lesson_rule import CALL_FIELD, IN, OWED
from .vocabulary import HOMEWORK_DONE


def homework_is_in(record: Mapping[str, Any]) -> bool:
    return record.get(CALL_FIELD) == IN


def kept_homework(lesson: SittingRecord) -> Optional[KeptText]:
    kept = lesson.to_be_given if not homework_is_in(lesson.record) else None
    return kept if kept is not None and kept.field == HOMEWORK_PARAM else None


def has_homework(lesson: SittingRecord) -> bool:
    kept = kept_homework(lesson)
    return bool(homework_set(lesson.record)) or kept is not None and kept.state is KeptState.POSTING


def owes_its_call(lesson: SittingRecord) -> bool:
    return lesson.record.get(CALL_FIELD) == OWED


def sets_homework(lesson: SittingRecord) -> bool:
    return has_homework(lesson) and not lesson.record.get(CALL_FIELD)


def answers(facts: Facts) -> FrozenSet[str]:
    extra = facts.standing.extra if facts.standing is not None else None
    last = facts.latest_evidence.get(HOMEWORK_DONE)
    found = (*(extra.evidence.get(HOMEWORK_DONE, ()) if extra is not None else ()), *((last,) if last is not None else ()))
    return frozenset(about for e in found for about in e.about)


def answered_of(sittings: Sequence[SittingRecord], today: date, answered: Collection[str]) -> Optional[str]:
    """`sittings`: the lessons of the last weeks, the oldest first. With every homework answered, the last one that set
    any; with none set at all, the last lesson of an earlier day. None of those with a call of their own."""
    sittings = [s for s in sittings if not s.record.get(CALL_FIELD)]
    ended = [s for s in sittings if s.closed_at is not None]
    given = [*(s for s in sittings if s.closed_at is None and has_homework(s)), *(s for s in ended if has_homework(s))]
    waits = [s for s in given if s.envelope.id not in answered]
    found = waits or given or [s for s in ended if s.performed_on < today]
    return found[-1].envelope.id if found else None


def goes_by_itself(kept: KeptText, facts: Facts) -> bool:
    open_now = facts.standing is not None and facts.standing.open_sitting is not None
    return not open_now and kept.looked_after(facts.day)
