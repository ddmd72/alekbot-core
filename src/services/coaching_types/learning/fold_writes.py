"""Learning's half of the fold (COACHING_PLATFORM_RFC §5.7, hooks 8 and 9; the kernel's `TypeFold`): the places code found
where the record may lack something of the talk, with the course's typical mistakes before them, and
the records the fold asks for, each judged by the rules of `domain/coaching_types/learning/fold_writes.py` and written only
when they let it.

What the record holds wrong or unfinished stands behind the places (`fold_gaps.py`), with the forms of the objects that put it
right (`fold_amends.py`): it needs the labels and the reasons for which gaps were left before, read anew each time
(`shelf`), so an item sees what the one before it wrote. Without a shelf nothing of it is shown and no such object is taken.

The end of a lesson nobody ended is the kernel's to write (`FoldItem.end`), once `fold_end.py` has judged the item; the sheet of its call may look for a word of the learner's, so the ids of the words file go with
the judging.

A phrase or its result goes the way of the tutor's own (`WordsLedgerService.learner_record`), dated the day of the
message; words.md is read anew for each item, so two items of one fold see each other, and a fold applied again
finds what the first try wrote. A phrase the fold adds belongs to no block, so it is of no lesson: neither its sheet
nor the phrases a call is told of are changed by it. Evidence goes through the run of its message (`item.programme.write`).

The fold may name the typical mistake an error is a case of, by an id it has read, and it can open no page. So the text of
the course's page stands before the places. It is read only for a talk that has places, once a fold.

**A finished assessment meeting is read once more** (the kernel's `ReadsTalk`; `services/coaching/talk_read_task.py`): the intake's sittings,
the ones without a plan line, and no lesson yet. The list of the bricks goes out in one call or two (`talk_list.py`) with the same talk
(`talk_shown.py`); each quote comes back as an item of the kind `brick`, judged and written like the fold's; the labels follow by rule from
what is on record then (`brick_label.py`). Without a shelf nobody knows how a brick stands, so no talk is read.

**With `lessons` the lessons are read too** (`COACHING_TALK_READ`), every one somebody held: a day of words alone, for which code opened
one, is none. The list is then a shorter one, what was missed gets a day to be asked again, and the request says what an exercise does not prove. The labels
of forms and phrases in writing have one writer from there on. So a fold leaves it the gaps it will be asked about, and them alone (`_to_read`, `fold_gaps.ToRead`): which
sittings are read, and what is on the list, is known at the fold from the records and the turns. A turn kept from the fold before, read already, counts as
read again there, so a gap on it may be named one fold late. When a reading comes to nothing, the next fold names what is still without a label. A talk that holds a meeting of the intake beside a
lesson is read as the meeting is. Only for such a meeting does a plan wait (`plan_awaits`): what one lesson shows changes no map.

A refusal, the write's own among them, is a reason in the kernel's log line and nothing else: ids, never the learner's words.

Public interface:
    LearningFold(record_word, ledger, things, mistakes=None, shelf=None, lessons_read=False)      the kernel's `TypeFold`, `KeepsGaps`, `ReadsTalk`
                                                                  and `PlanAwaitsReading`;
                                                                  `mistakes`: the text of the page for a programme, its
                                                                  facts and the level answered (None: no list); `shelf`: see above
        .answer_kinds
        .gaps(talk) -> tuple of Gap              awaitable
        .places(talk) -> str                     awaitable
        .write(item) -> FoldResult               awaitable
        .reads_sitting(sitting), .requests(talk, reading), .items(…), .labels(…)      `ReadsTalk`
        .plan_awaits(sitting) -> bool
        .brick_sources() -> BrickSources | None      the same for whoever counts the bricks of a call (`call_bricks.py`); None
                                                  without a shelf
    BrickSources(things, shelf, rows)             what the packs teach, the labels in force, and the phrases of the course
    READER_LANGUAGE, READER_BRICKS, READER_NOTE               what `TalkRequest.given` holds for the reader's call
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Awaitable, Callable, FrozenSet, Mapping, Optional, Set, Tuple, Union

from ....domain.coaching.api import (TRIAL_LINE, Facts, FoldItem, FoldResult, FoldTalk, FoldWrite, Gap, ProgrammeRef,
                                     SittingRecord, TalkReading, TalkRequest, sitting_numbers)
from ....domain.coaching_types.learning.boxes import LESSON
from ....domain.coaching_types.learning.brick_label import brick_labels
from ....domain.coaching_types.learning.call_course import course_language
from ....domain.coaching_types.learning.fold_amends import FACT, LEAVE, Amended, amended
from ....domain.coaching_types.learning.fold_end import LESSON_END, End
from ....domain.coaching_types.learning.fold_gaps import Shelf, ToRead, amend_text, lacks
from ....domain.coaching_types.learning.fold_places import fold_places
from ....domain.coaching_types.learning.fold_writes import ALREADY, ANSWER_KINDS, Judged, Observation, Refusal, judged
from ....domain.coaching_types.learning.learner_record_texts import LEARNER_RECORD_TOOL
from ....domain.coaching_types.learning.lesson_ops import HOMEWORK_PARAM
from ....domain.coaching_types.learning.lesson_rule import FOLD, CourseThings
from ....domain.coaching_types.learning.pages import WORDS_LEDGER
from ....domain.coaching_types.learning.talk_answer import brick_writes, read_answer
from ....domain.coaching_types.learning.talk_list import brick_calls
from ....domain.coaching_types.learning.talk_shown import of_lessons, talk_text
from ....domain.workspace import WorkspaceCall, WorkspaceResult
from ....utils.logger import logger
from .lesson_desk import SITTING_STEP

FOLD_ORIGIN = "background:project_fold"
_ALL_ROWS = 100_000                          # every phrase of the course: a cut list would call a kept one new
_WORDS_REFUSED, _EVIDENCE_REFUSED = "the words file did not take it", "the record did not take it"

READER_LANGUAGE, READER_BRICKS, READER_NOTE, _IDS = "language", "bricks", "note", "ids"

RecordWord = Callable[..., Awaitable[WorkspaceResult]]              # `WordsLedgerService.learner_record`
Ledger = Callable[[ProgrammeRef, str, int], Awaitable[Tuple[Mapping[str, Any], ...]]]  # `LearningServices.ledger`
# the page `typical-mistakes.md` (`typical_mistakes.py`), by the highest level an answer on record is of
Mistakes = Callable[[ProgrammeRef, Facts, str], Awaitable[str]]
ReadShelf = Callable[[ProgrammeRef], Awaitable[Shelf]]


@dataclass(frozen=True)
class BrickSources:
    """See the module docstring."""

    things: CourseThings
    shelf: ReadShelf
    rows: Callable[[ProgrammeRef], Awaitable[Tuple[Mapping[str, Any], ...]]]


def _is_lesson(sitting: SittingRecord) -> bool:
    return sitting.box == LESSON and not sitting.by_code_alone


def _reading(talk: FoldTalk, takes: Callable[[SittingRecord], bool], numbers: FrozenSet[int]) -> TalkReading:
    """What of `numbers` is a sitting's that `takes` names, as the kernel finds it for a reading (`talk_read_queue.read_sittings`)."""
    held = [(s, own) for s in talk.facts.recent_sittings if takes(s) and (own := sitting_numbers(s, talk.turns) & numbers)]
    return TalkReading(tuple(s for s, _ in held), frozenset(n for _, own in held for n in own))


class LearningFold:
    """See the module docstring; one serves every course."""

    answer_kinds: FrozenSet[str] = ANSWER_KINDS

    def __init__(self, record_word: RecordWord, ledger: Ledger, things: CourseThings,
                 mistakes: Optional[Mistakes] = None, shelf: Optional[ReadShelf] = None,
                 lessons_read: bool = False) -> None:
        self._record_word = record_word
        self._ledger = ledger
        self._things = things
        self._mistakes = mistakes
        self._shelf = shelf
        self._lessons_read = lessons_read

    def brick_sources(self) -> Optional[BrickSources]:
        return BrickSources(self._things, self._shelf, self._rows) if self._shelf is not None else None

    async def _rows(self, programme: ProgrammeRef) -> Tuple[Mapping[str, Any], ...]:
        return await self._ledger(programme, WORDS_LEDGER, _ALL_ROWS)

    async def _held(self, read: ReadShelf, programme: ProgrammeRef) -> Shelf:
        return replace(await read(programme), read_apart=self._lessons_read)

    async def _held_at(self, read: ReadShelf, talk: FoldTalk) -> Shelf:
        """The same at a fold, with what the reading after it will get."""
        shelf = await self._held(read, talk.programme)
        return replace(shelf, to_read=self._to_read(talk, shelf)) if self._lessons_read else shelf

    def _to_read(self, talk: FoldTalk, shelf: Shelf) -> ToRead:
        reading = _reading(talk, self.reads_sitting, frozenset(turn.number for turn in talk.turns))
        if not reading.sittings:
            return ToRead()
        calls = brick_calls(talk, self._things, shelf, reading.numbers, self._lessons_alone(reading))
        return ToRead(frozenset(i for call in calls for i in call.ids),
                      frozenset(e.envelope.id for n in reading.numbers for e in talk.on_record.get(n, ())),
                      frozenset(s.envelope.id for s in reading.sittings))

    async def places(self, talk: FoldTalk) -> str:
        places = fold_places(talk)
        if places and self._shelf is not None:
            places = f"{places}\n\n{amend_text(talk, self._things, await self._held_at(self._shelf, talk))}"
        if not places or self._mistakes is None:
            return places
        answered = self._things.level_answered(talk.facts, talk.evidence)
        return f"{(await self._mistakes(talk.programme, talk.facts, answered)).strip()}\n\n{places}"

    async def gaps(self, talk: FoldTalk) -> Tuple[Gap, ...]:
        if self._shelf is None:
            return ()
        return tuple(lack.gap for lack in lacks(talk, self._things, await self._held_at(self._shelf, talk)))

    async def write(self, item: FoldItem) -> FoldResult:
        programme = item.talk.programme
        verdict: Union[Judged, Amended]
        if self._shelf is not None and (item.write.record or item.write.kind == FACT):
            rows = await self._rows(programme) if item.write.kind == LESSON_END else ()
            verdict = amended(item, self._things, await self._held_at(self._shelf, item.talk), tuple(str(row["id"]) for row in rows))
        else:
            verdict = judged(item, await self._rows(programme), self._things)
        if isinstance(verdict, Refusal):
            return FoldResult(refused=verdict.value)
        if verdict is ALREADY:
            return FoldResult(already=True)
        if isinstance(verdict, End):
            if item.end is None:
                return FoldResult(refused=Refusal.KIND.value)
            return await item.end(item.write.record, FOLD, verdict.fields,
                                  (HOMEWORK_PARAM, verdict.message) if verdict.message else None)
        if isinstance(verdict, Observation):
            answer = await item.programme.write({"step": SITTING_STEP, "records": [verdict.record]})
            return FoldResult(written=answer.written, left=item.write.kind == LEAVE) if answer.written else FoldResult(
                refused=_EVIDENCE_REFUSED if answer.failed else "", already=not answer.failed, broken=answer.broken)
        done = await self._record_word(WorkspaceCall(programme.user_id, FOLD_ORIGIN), programme.slug, LEARNER_RECORD_TOOL,
                                       verdict.args, item.day, capped=False)
        return FoldResult(refused=_WORDS_REFUSED) if done.failed else FoldResult(written=(str(verdict.args.get("id") or "word"),))

    # ------------------------------------------------------------------------- a finished sitting read once more

    def reads_sitting(self, sitting: SittingRecord) -> bool:
        return self._shelf is not None and (sitting.line == TRIAL_LINE or (
            self._lessons_read and _is_lesson(sitting)))

    def plan_awaits(self, sitting: SittingRecord) -> bool:
        return sitting.line == TRIAL_LINE

    @staticmethod
    def _lessons_alone(reading: TalkReading) -> bool:
        return all(sitting.line != TRIAL_LINE for sitting in reading.sittings)

    @staticmethod
    def _of_lessons(talk: FoldTalk, reading: TalkReading) -> FrozenSet[int]:
        """The turns read that are a lesson's: all but a meeting's own."""
        trial: Set[int] = set()
        lessons: Set[int] = set()
        for sitting in reading.sittings:
            (trial if sitting.line == TRIAL_LINE else lessons).update(sitting_numbers(sitting, talk.turns))
        if all(sitting.line == TRIAL_LINE for sitting in reading.sittings):
            return frozenset()
        return reading.numbers - (trial - lessons)

    async def requests(self, talk: FoldTalk, reading: TalkReading) -> Tuple[TalkRequest, ...]:
        if self._shelf is None:
            return ()
        calls = brick_calls(talk, self._things, await self._held(self._shelf, talk.programme), reading.numbers,
                            self._lessons_alone(reading))
        text, language = talk_text(talk, reading), course_language(talk.facts)
        note = of_lessons(self._of_lessons(talk, reading))
        return tuple(TalkRequest(text, f"{n} of {len(calls)}", {READER_LANGUAGE: language, READER_BRICKS: tuple(call.text.split("\n")),
                                                               **({READER_NOTE: note} if note else {}), _IDS: call.ids}) for n, call in enumerate(calls, start=1))

    def items(self, talk: FoldTalk, reading: TalkReading, request: TalkRequest,
              answer: Mapping[str, Any]) -> Tuple[FoldWrite, ...]:
        found = read_answer(answer, request.given[_IDS])
        if found.unlisted or found.unread:
            logger.info("[LearningFold] %s:%s call %s: bricks=%d, left out: not listed %d, not readable %d",
                        talk.programme.user_id[:8], talk.programme.slug, request.name, len(found.bricks), found.unlisted,
                        found.unread)
        return brick_writes(found)

    async def labels(self, talk: FoldTalk, reading: TalkReading, requests: Tuple[TalkRequest, ...],
                     answers: Tuple[Mapping[str, Any], ...]) -> Tuple[FoldWrite, ...]:
        if self._shelf is None:
            return ()
        readings = [brick for request, answer in zip(requests, answers) for brick in read_answer(answer, request.given[_IDS]).bricks]
        return brick_labels(talk, self._things, await self._held(self._shelf, talk.programme), readings, reading.numbers,
                            self._of_lessons(talk, reading))
