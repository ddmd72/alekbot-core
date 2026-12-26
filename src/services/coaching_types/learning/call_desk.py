"""The desk of a sent call's review (COACHING_PLATFORM_RFC §5.6.2): what `learner_record`'s op `lesson` does in the run
that reviews a call of a course. The run is not the learner's own turn, and what it rests on is one call, kept as a
file: its day is the call's, and its evidence quotes the learner's lines of that file alone.

**When a call is a lesson.** Only when it was given the task of a plan line (`kept_call.CallTask`, read from the file) and
the review says how the line ran. Any other call is practice: what the learner did in it is evidence, and no lesson.

| Call of the tool | The call had no task | The line's lesson of that day is open in the chat | It is closed | There is none |
|---|---|---|---|---|
| any, with `evidence` | written | written, and in that lesson | written | written |
| `record` | on no lesson | says whose it is | that lesson judged again with it | says to close with `line_ran` |
| `close`, `report` | refused: practice | not closed: the chat closes its own lesson, or the day's end | judged again; `yes` is added when said | a lesson of the line written whole on the call's day, closed; `line_ran` is asked for |
| `open` | refused | refused | refused | refused |
| naming another line than the task's, or another day than the call's | refused, naming the right one | refused | refused | refused |

**What always holds.**
- The evidence is written first, and stays whatever becomes of the rest.
- A call never takes from a lesson: `cut_short` said of a call does not lower what the lesson has, and a lesson closed
  before keeps its homework and its next line as they were given.
- It never sets the course back: the review may run after lessons that came after the call, so the next line it names
  counts only while the course still stands on the task's line; else it is left out, and the answer says so.
- A lesson held as a call ends as any other: the review that writes it is asked once for what its end leaves out, and its
  `homework_message` is kept with the lesson for code to give. A lesson of the line closed before takes one when it has
  none; with a later lesson held or one open in the chat, homework goes with that one's end.
- It closes no lesson but the one it writes itself, and leaves a lesson open on another line as it is.
- A lesson held in a pause is kept as one, as a report of the tutor's is.
- A call that was never sent has no run, so nothing here can count it as missed.
- It plans no lesson: one written from a call is told whole at once, and a plan sent here is said not to be kept.
- A piece an earlier, failed review of this call wrote is not written again (`call_evidence.already_held`); the answer
  says so, and the rest goes on.
- One `learning:call_result` a call: the first time a sample of the learner's speech is written from it, with the task's
  words when it had one. It rests on the longest line the learner said, not on the sample chosen, so the same call
  reviewed again finds it written.
- How the call's task went is the call's own record, `learning:call_task`, written as soon as a close says it: the day's
  lesson may be open in the chat or closed before, and takes little or nothing of it. One an earlier review of this call
  left stands.

Public interface:
    CallDesk(sittings, programme, call_lines, task, held)       `held`: what stood of the call when the run began
        .op(args) -> LessonAnswer        never raises; phrases and sheets keep no lesson here
"""
from typing import Any, List, Mapping, Optional, Tuple

from ....domain.coaching.api import (NEXT_LINE_FIELD, RAN_FIELD, BoundProgramme, SittingAnswer, SittingInterface, SittingLine,
                                         SittingRecord, SittingStanding, WriteAnswer)
from ....domain.coaching_types.learning import call_desk_texts as call_texts
from ....domain.coaching_types.learning import lesson_texts as texts
from ....domain.coaching_types.learning.boxes import LESSON
from ....domain.coaching_types.learning.call_evidence import HeldPiece, already_held
from ....domain.coaching_types.learning.kept_call import CallTask, longest_line
from ....domain.coaching_types.learning.lesson_ops import HOMEWORK_PARAM, OPEN, RECORD, LessonCall, parse_lesson
from ....domain.coaching_types.learning.lesson_rule import TUTOR, YES
from ....domain.coaching_types.learning.vocabulary import CALL_RESULT, CALL_TASK, SAMPLE, SENT_CALL_ORIGIN, TASK_DONE, TASK_PARTLY
from .lesson_desk import SITTING_STEP, Keep, LessonAnswer, LessonDesk, Written, _Refused

_SPEAKING = "speaking"


def _speech(item: Any) -> bool:
    return isinstance(item, dict) and item["kind"] == SAMPLE and item["fields"].get("skill") == _SPEAKING


class CallDesk(LessonDesk):
    """See the module docstring; one per run."""

    def __init__(self, sittings: SittingInterface, programme: BoundProgramme, call_lines: str,
                 task: Optional[CallTask], held: Tuple[HeldPiece, ...] = (), keep: Optional[Keep] = None) -> None:
        super().__init__(sittings, programme, learner_present=False, keep=keep)
        self._lines = call_lines
        self._task = task
        self._task_line = task.line if task is not None else None
        self._held = held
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
        written = evidence.written if evidence is not None else ()
        kept = bool(written)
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
            text = await self._of_call(call, standing, written) + (call_texts.CALL_KEEPS_NO_PLAN if call.plan else "")
        except _Refused as refusal:
            return LessonAnswer(texts.answer(said, texts.not_done(str(refusal), kept)), failed=True)
        except Exception as e:
            self._failed("written", e)
            return LessonAnswer(texts.answer(said, texts.not_done(texts.REASON_STORE, kept)), failed=True)
        return LessonAnswer(texts.answer(said, text))

    async def _of_call(self, call: LessonCall, standing: SittingStanding, written: Written) -> str:
        if call.action == OPEN:
            raise _Refused(call_texts.CALL_OPENS_NONE)
        if call.day != standing.today:
            raise _Refused(call_texts.call_other_day(standing.today.isoformat()))
        line = self._task_line
        if line is None:
            if call.action == RECORD:
                return call_texts.CALL_RECORDED_ALONE
            raise _Refused(call_texts.CALL_HAS_NO_TASK)
        if call.line not in ("", line.line):
            raise _Refused(call_texts.call_other_line(line.line, call.line))
        await self._task_went(call.fields.get(RAN_FIELD) or "")
        held = self._lesson_of_line(standing)
        if held is not None and held is standing.open_now:
            return call_texts.call_fed_open(line.line) + self._task_kept()
        if held is not None:
            given = self._end_fields(call, held.record)
            fields = {RAN_FIELD: YES} if given.get(RAN_FIELD) == YES and held.record.get(RAN_FIELD) != YES else {}
            if given.get(HOMEWORK_PARAM) and not held.record.get(HOMEWORK_PARAM):
                fields[HOMEWORK_PARAM] = given[HOMEWORK_PARAM]
            message = await self._message(call, held, standing) if call.action != RECORD else ""
            if not fields and not written:
                return (message.lstrip() or texts.NOTHING_TO_ADD) + self._task_kept()
            return await self._again(held, fields, call_texts.CALL_WHY, standing, written) + message
        if call.action == RECORD:
            return call_texts.call_recorded(line.line)
        if RAN_FIELD not in call.fields:
            raise _Refused(texts.REASON_SAY_LINE_RAN)
        fields, left = self._end_fields(call, {}), ""
        if NEXT_LINE_FIELD in fields and not self._stands_on(standing, line):
            left = call_texts.CALL_COURSE_WENT_ON
            del fields[NEXT_LINE_FIELD]
        if not any(s.performed_on > standing.today or s is standing.open_now for s in standing.sittings):
            await self._ask_once(fields, None)
        done = self._took(await self._sittings.report(self._run, LESSON, TUTOR, standing.today, fields,
                                                      call.why or call_texts.CALL_WHY, SENT_CALL_ORIGIN, line, of_line=True))
        self._came_back = None
        return self._closed(done, standing, written) + left + await self._message(call, done.record, standing)

    @staticmethod
    def _stands_on(standing: SittingStanding, line: SittingLine) -> bool:
        at = standing.pointer
        return at is not None and (at.plan, at.version, at.attempt, at.line) == (
            line.plan, line.version, line.attempt, line.line)

    def _scene(self, done: SittingAnswer, standing: SittingStanding, amended: bool) -> str:
        """Whom they get when they ring next is the word of a lesson's end, not of a call's review."""
        return ""

    def _message_lost(self) -> str:
        return call_texts.CALL_MESSAGE_NOT_KEPT

    def _still_open(self, line: str) -> str:
        return call_texts.call_beside_open(line)

    def _lesson_of_line(self, standing: SittingStanding) -> Optional[SittingRecord]:
        """The latest lesson of the call's day that runs the task's line, of the plan version the call had it from."""
        return next((s for s in reversed(standing.sittings) if self._task_line is not None
                     and s.performed_on == standing.today and s.line == self._task_line), None)

    async def _result(self, held: Tuple[Any, ...], new: List[Any], evidence: Optional[WriteAnswer]) -> None:
        """The call's own result beside its first sample of speech (module docstring). A sample `held` stands already."""
        if self._result_written:
            return
        samples = [item for item in new if _speech(item)]
        if evidence is not None and evidence.failed:        # which of the items was refused is told apart by asking
            samples = [s for s in samples if not (await self._sent([s])).failed]    # again: a piece written is found so
        if not samples and not any(map(_speech, held)):
            return
        fields = {"task": self._task.text} if self._task is not None else {}
        answer = await self._sent([{"op": "observe", "kind": CALL_RESULT, "fields": fields,
                                    "quote": longest_line(self._lines), "why": call_texts.CALL_RESULT_WHY}])
        self._result_written = not answer.failed

    async def _task_went(self, ran: str) -> None:
        """How the task went, on the call's own record (module docstring). `_task_said` is what stands of it; a close of
        this run that says otherwise than one before it is written beside that one, and the later is read."""
        outcome = TASK_DONE if ran == YES else TASK_PARTLY
        if not ran or outcome == self._task_said or any(h.kind == CALL_TASK for h in self._held):
            return
        answer = await self._sent([{"op": "observe", "kind": CALL_TASK, "fields": {"outcome": outcome},
                                    "quote": longest_line(self._lines), "why": call_texts.CALL_TASK_WHY}])
        self._task_said = "" if answer.failed else outcome

    def _task_kept(self) -> str:
        return call_texts.CALL_TASK_KEPT if self._task_said else ""

    async def _sent(self, records: List[Any]) -> WriteAnswer:
        return await self._write({"step": SITTING_STEP, "records": records})
