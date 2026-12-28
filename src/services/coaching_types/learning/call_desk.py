"""The desk of a sent call's review (COACHING_PLATFORM_RFC §5.6.2): what `learner_record`'s op `lesson` does in the run
that reviews a call of a course. The run is not the learner's own turn, and what it rests on is one call, kept as a
file: its day is the call's, and its evidence quotes the learner's lines of that file alone.

**What a call is to a lesson.** A lesson of a plan line owes one call, and is done only when that call is in
(`lesson_rule.py`). A call opens with a sheet and takes it along with the lesson it is of (`lesson_sheet.OpenedSheet`), so
the review never looks for the lesson: it is found by its key, whatever its day and whatever was held since. `line_ran`
answers one question here: whether what the call was for (the sheet's `call_gives`) came up. Everything else of the lesson
is the evening's own: a call says nothing of how the line ran, of homework or of the line that comes next.

| What the review says | The lesson is open in the chat today | It is closed | Its call is in already |
|---|---|---|---|
| evidence, with any action | written | written | written |
| `record` | nothing more | nothing more | nothing more |
| `close` or `report`, `yes` | its call is in | its call is in, and it is judged again with the answers of this run | stays in, and what this run wrote is added |
| the same, `cut_short` | goes on owing the call, by the new sheet when one came, unless the lesson's own is no longer the one the call opened with: a sheet of the goodbye stands | the same, and it is judged again with the answers | stays in, and what this run wrote is added |
| the same, `line_ran` left out | refused | refused | refused |
| `open`; another line than the sheet's; another day than the call's | refused | refused | refused |

A call that opened with no sheet (the intake's, a unit's final task, one kept before there were sheets, one of a lesson that
owed none) is evidence, and no lesson is written or judged by it.

**What always holds.**
- The evidence is written first, and stays whatever becomes of the rest.
- A call never takes from a lesson and never sets the course back: an amendment moves it only from its own line.
- A call that was never sent has no run, so nothing here can count it as missed.
- A piece an earlier, failed review of this call wrote is not written again (`call_evidence.already_held`); the answer
  says so, and the rest goes on.
- One `learning:call_result` a call: the first time a sample of the learner's speech is written from it, with what the call
  was for when it had that. It rests on the longest line the learner said, not on the sample chosen, so the same call
  reviewed again finds it written.
- How the call went is the call's own record, `learning:call_task`, about its lesson, written before the lesson is changed:
  by it a call is known to have been read (`kept_calls.py`). One an earlier review of this call left stands.

Public interface:
    CallDesk(sittings, programme, call_lines, *, opened, task, held, known, named_beside)
        opened: the sheet the call opened with and its lesson; task: what an older file, or a call with no sheet, says it
        was for; held: what stood of the call when the run began; known, named_beside: the ids a
        sheet may name beside the course's own (`LessonDesk`)
        .op(args) -> LessonAnswer        never raises; phrases and phrase sheets keep no lesson here
"""
from typing import Any, Collection, List, Mapping, Optional, Tuple

from ....domain.coaching.api import (NEXT_LINE_FIELD, RAN_FIELD, BoundProgramme, SittingAnswer, SittingInterface,
                                         SittingRecord, SittingStanding, WriteAnswer, missing_things)
from ....domain.coaching_types.learning import call_desk_texts as call_texts
from ....domain.coaching_types.learning import lesson_texts as texts
from ....domain.coaching_types.learning.boxes import LESSON, LESSON_BOX
from ....domain.coaching_types.learning.call_evidence import HeldPiece, already_held
from ....domain.coaching_types.learning.kept_call import CallTask, longest_line
from ....domain.coaching_types.learning.lesson_ops import HOMEWORK_PARAM, OPEN, RECORD, LessonCall, parse_lesson
from ....domain.coaching_types.learning.lesson_rule import CALL_FIELD, IN, OWED, SHEET_FIELD, YES
from ....domain.coaching_types.learning.lesson_sheet import OpenedSheet, parse_sheet, sheet_of, sheet_text
from ....domain.coaching_types.learning.vocabulary import CALL_RESULT, CALL_TASK, SAMPLE, TASK_DONE, TASK_PARTLY
from .lesson_desk import SITTING_STEP, Known, LessonAnswer, LessonDesk, _none_known, _Refused

_SPEAKING = "speaking"


def _speech(item: Any) -> bool:
    return isinstance(item, dict) and item["kind"] == SAMPLE and item["fields"].get("skill") == _SPEAKING


class CallDesk(LessonDesk):
    """See the module docstring; one per run."""

    def __init__(self, sittings: SittingInterface, programme: BoundProgramme, call_lines: str, *,
                 opened: Optional[OpenedSheet] = None, task: Optional[CallTask] = None,
                 held: Tuple[HeldPiece, ...] = (), known: Known = _none_known,
                 named_beside: Collection[str] = ()) -> None:
        super().__init__(sittings, programme, learner_present=False, known=known, named_beside=named_beside)
        self._lines = call_lines
        self._opened_with = opened
        self._for = opened.sheet.call_gives if opened is not None else task.text if task is not None else ""
        self._told_task = opened is not None or task is not None and task.line is not None
        self._held = held
        self._small = ""                        # the sheet this run gave for what is missing
        self._wrote = False                     # whether this run wrote any evidence of the call
        self._result_written = False
        self._task_said = next((str(h.fields.get("outcome")) for h in held if h.kind == CALL_TASK), "")

    async def op(self, args: Mapping[str, Any]) -> LessonAnswer:
        standing: Optional[SittingStanding] = None
        try:
            standing = await self._sittings.standing(self._run, LESSON)
        except Exception as e:                  # the evidence is written all the same
            self._failed("read", e)
        items = self._items(args, standing)
        held = tuple(item for item in items if already_held(item, self._held, self._lines))
        new = [item for item in items if item not in held]
        evidence = await self._sent(new) if new else None
        said = texts.evidence_written(evidence.text, False) if evidence is not None else ""
        said += call_texts.call_held_already(len(held)) if held else ""
        kept = evidence is not None and bool(evidence.written)
        self._wrote = self._wrote or kept
        try:
            if items:
                await self._result(held, new, evidence)
            if standing is None:
                raise _Refused(texts.REASON_STORE)
            call = parse_lesson(args, standing.today)
            if isinstance(call, str):
                raise _Refused(call)
            if call.action == RECORD and not items:
                raise _Refused(texts.REASON_NO_EVIDENCE)
            if call.action == RECORD and not kept:      # refused, or on record already: no lesson has anything new
                failed = evidence is not None and evidence.failed
                return LessonAnswer(texts.answer(said, ""), failed=failed)
            text = await self._of_call(call, standing) + self._not_the_calls(call)
        except _Refused as refusal:
            return LessonAnswer(texts.answer(said, texts.not_done(str(refusal), kept)), failed=True)
        except Exception as e:
            self._failed("written", e)
            return LessonAnswer(texts.answer(said, texts.not_done(texts.REASON_STORE, kept)), failed=True)
        return LessonAnswer(texts.answer(said, text))

    @staticmethod
    def _not_the_calls(call: LessonCall) -> str:
        """What was sent beside it that a call does not say of its lesson."""
        evenings = HOMEWORK_PARAM in call.fields or NEXT_LINE_FIELD in call.fields
        return (call_texts.CALL_KEEPS_NO_PLAN if call.plan else "") + (call_texts.CALL_LEAVES_THE_EVENING if evenings else "") + (
            texts.STEPS_NOT_HERE if call.steps else "")

    async def _of_call(self, call: LessonCall, standing: SittingStanding) -> str:
        if call.action == OPEN:
            raise _Refused(call_texts.CALL_OPENS_NONE)
        if call.day != standing.today:
            raise _Refused(call_texts.call_other_day(standing.today.isoformat()))
        opened, ran = self._opened_with, str(call.fields.get(RAN_FIELD) or "")
        if opened is not None and call.line not in ("", opened.line.line):
            raise _Refused(call_texts.call_other_line(opened.line.line, call.line))
        if call.action == RECORD:
            return call_texts.CALL_RECORDED_ALONE if opened is None else call_texts.call_recorded(opened.line.line)
        if opened is None:
            await self._task_went(ran)
            return call_texts.CALL_RECORDED_ALONE
        if not ran:
            raise _Refused(call_texts.CALL_SAY_IT_CAME_UP)
        await self._task_went(ran)
        return await self._counts(opened, ran == YES, call, standing)

    async def _counts(self, opened: OpenedSheet, came_up: bool, call: LessonCall, standing: SittingStanding) -> str:
        """What the call is to its lesson (module docstring)."""
        lesson = next((s for s in standing.sittings if s.envelope.id == opened.lesson), None)
        was_in = later = False
        small = ""

        def counted(held: Mapping[str, Any]) -> Mapping[str, Any]:
            nonlocal was_in, later
            was_in = held.get(CALL_FIELD) != OWED
            later = sheet_of(held.get(SHEET_FIELD)) != opened.sheet and held.get(SHEET_FIELD) != self._small
            waits = not came_up and not was_in
            return {CALL_FIELD: OWED if waits else IN, **({SHEET_FIELD: small} if small and waits and not later else {})}

        if lesson is not None:
            counted(lesson.record)
        if call.sheet is not None and not (came_up or was_in or later):
            sheet = parse_sheet(call.sheet, {*await self._ids(opened.line), *opened.sheet.ids})
            if isinstance(sheet, str):
                raise _Refused(call_texts.sheet_not_taken(sheet))
            small = self._small = sheet_text(sheet)
        if lesson is not None and was_in and not self._brings(lesson):
            stands = "" if lesson is standing.open_now else self._stands(
                SittingAnswer(lesson, view=await self._sittings.look(self._run, lesson)), True)
            return call_texts.call_in_already(opened.line.line, lesson.performed_on.isoformat()) + stands + (
                call_texts.CALL_SHEET_NOT_KEPT if call.sheet is not None else "")
        done: Optional[SittingAnswer] = None
        if lesson is not None and lesson is standing.open_now:
            fed = await self._sittings.feed(self._run, LESSON, counted)
            done = None if isinstance(fed, str) else fed            # closed meanwhile: it is judged again below
        still_open = done is not None
        if done is None:
            judged = await self._sittings.amend(self._run, LESSON, opened.lesson, counted, call.why or call_texts.CALL_WHY)
            if isinstance(judged, str):
                if lesson is None:
                    return call_texts.call_lesson_gone(opened.line.line)
                raise _Refused(judged)
            done = judged
        named = opened.line.line, done.record.performed_on.isoformat()
        said = (call_texts.call_in_already(*named) if was_in else call_texts.call_came_up(*named) if came_up
                else call_texts.call_did_not(*named, bool(small) and not later, later))
        left = "" if call.sheet is None else (
            call_texts.CALL_SHEET_NOT_KEPT if came_up or was_in else call_texts.CALL_SHEET_LATER if later else "")
        return said + (call_texts.CALL_LESSON_OPEN if still_open else self._stands(done, came_up or was_in)) + left

    def _brings(self, lesson: SittingRecord) -> bool:
        """Whether answers of this call wait to be taken by `lesson`: those of this run, or those an earlier review wrote and
        failed before it got to the lesson."""
        turn = self._run.turn.id if self._run.turn is not None else ""
        return self._wrote or bool(self._held) and all(a.turn != turn for a in lesson.amendments)

    @staticmethod
    def _stands(done: SittingAnswer, call_in: bool) -> str:
        """How the lesson, judged again, stands."""
        missing = missing_things(LESSON_BOX, done.view) if done.view is not None else ()
        if missing:
            return call_texts.lesson_lacks(missing)
        if done.record.outcome is not None and done.record.outcome.value == "done":
            return call_texts.lesson_done(done.pointer.line or "" if done.pointer is not None else None)
        return call_texts.LESSON_SHORT if call_in else ""

    async def _result(self, held: Tuple[Any, ...], new: List[Any], evidence: Optional[WriteAnswer]) -> None:
        """The call's own result beside its first sample of speech (module docstring). A sample `held` stands already."""
        if self._result_written:
            return
        samples = [item for item in new if _speech(item)]
        if evidence is not None and evidence.failed:        # which of the items was refused is told apart by asking
            samples = [s for s in samples if not (await self._sent([s])).failed]    # again: a piece written is found so
        if not samples and not any(map(_speech, held)):
            return
        fields = {"task": self._for} if self._for else {}
        answer = await self._sent([{"op": "observe", "kind": CALL_RESULT, "fields": fields,
                                    "quote": longest_line(self._lines), "why": call_texts.CALL_RESULT_WHY}])
        self._result_written = not answer.failed

    async def _task_went(self, ran: str) -> None:
        """Whether what the call was for came up, on the call's own record (module docstring). `_task_said` is what stands of
        it; a close of this run that says otherwise than one before it is written beside that one, and the later is read."""
        outcome = TASK_DONE if ran == YES else TASK_PARTLY
        if not (ran and self._told_task) or outcome == self._task_said or any(h.kind == CALL_TASK for h in self._held):
            return
        about = {"about": [self._opened_with.lesson]} if self._opened_with is not None else {}
        answer = await self._sent([{"op": "observe", "kind": CALL_TASK, "fields": {"outcome": outcome}, **about,
                                    "quote": longest_line(self._lines), "why": call_texts.CALL_TASK_WHY}])
        self._task_said = "" if answer.failed else outcome

    async def _sent(self, records: List[Any]) -> WriteAnswer:
        return await self._write({"step": SITTING_STEP, "records": records})
