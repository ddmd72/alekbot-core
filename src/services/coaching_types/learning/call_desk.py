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
- It closes no lesson but the one it writes itself, and leaves a lesson open on another line as it is.
- A lesson held in a pause is kept as one, as a report of the tutor's is.
- A call that was never sent has no run, so nothing here can count it as missed.
- It plans no lesson: one written from a call is told whole at once, and a plan sent here is said not to be kept.
- One `learning:call_result` a call: the first time a sample of the learner's speech is written from it, with the task's
  words when it had one. It rests on the longest line the learner said, not on the sample chosen, so the same call
  reviewed again finds it written.

Public interface:
    CallDesk(sittings, programme, call_lines, task)
        .op(args) -> LessonAnswer        never raises; phrases and sheets keep no lesson here
"""
from typing import Any, List, Mapping, Optional, Tuple

from ....domain.coaching.api import RAN_FIELD, BoundProgramme, SittingInterface, SittingRecord, SittingStanding, WriteAnswer
from ....domain.coaching_types.learning import lesson_texts as texts
from ....domain.coaching_types.learning.boxes import LESSON
from ....domain.coaching_types.learning.kept_call import CallTask, longest_line
from ....domain.coaching_types.learning.lesson_ops import OPEN, RECORD, LessonCall, parse_lesson
from ....domain.coaching_types.learning.lesson_rule import TUTOR, YES
from ....domain.coaching_types.learning.vocabulary import CALL_RESULT, SAMPLE, SENT_CALL_ORIGIN
from .lesson_desk import SITTING_STEP, LessonAnswer, LessonDesk, Written, _Refused

_SPEAKING = "speaking"


class CallDesk(LessonDesk):
    """See the module docstring; one per run."""

    def __init__(self, sittings: SittingInterface, programme: BoundProgramme, call_lines: str,
                 task: Optional[CallTask]) -> None:
        super().__init__(sittings, programme, learner_present=False)
        self._lines = call_lines
        self._task = task
        self._result_written = False

    async def op(self, args: Mapping[str, Any]) -> LessonAnswer:
        standing: Optional[SittingStanding] = None
        try:
            standing = await self._sittings.standing(self._run, LESSON)
        except Exception as e:                  # the evidence is written all the same
            self._failed("read", e)
        evidence = await self._evidence(args, standing)
        said = texts.evidence_written(evidence.text, False) if evidence is not None else ""
        written = evidence.written if evidence is not None else ()
        kept = bool(written)
        try:
            if evidence is not None:
                await self._result(self._items(args, standing), evidence)
            if standing is None:
                raise _Refused(texts.REASON_STORE)
            call = parse_lesson(args, standing.today)
            if isinstance(call, str):
                raise _Refused(call)
            if call.action == RECORD and evidence is None:
                raise _Refused(texts.REASON_NO_EVIDENCE)
            if call.action == RECORD and not kept:      # refused, or on record already: no lesson has anything new
                failed = evidence is not None and evidence.failed
                return LessonAnswer(texts.answer(said, ""), failed=failed)
            text = await self._of_call(call, standing, written) + (texts.CALL_KEEPS_NO_PLAN if call.plan else "")
        except _Refused as refusal:
            return LessonAnswer(texts.answer(said, texts.not_done(str(refusal), kept)), failed=True)
        except Exception as e:
            self._failed("written", e)
            return LessonAnswer(texts.answer(said, texts.not_done(texts.REASON_STORE, kept)), failed=True)
        return LessonAnswer(texts.answer(said, text))

    async def _of_call(self, call: LessonCall, standing: SittingStanding, written: Written) -> str:
        if call.action == OPEN:
            raise _Refused(texts.CALL_OPENS_NONE)
        if call.day != standing.today:
            raise _Refused(texts.call_other_day(standing.today.isoformat()))
        if self._task is None:
            if call.action == RECORD:
                return texts.CALL_RECORDED_ALONE
            raise _Refused(texts.CALL_HAS_NO_TASK)
        line = self._task.line
        if call.line not in ("", line.line):
            raise _Refused(texts.call_other_line(line.line, call.line))
        held = self._lesson_of_line(standing)
        if held is not None and held is standing.open_now:
            return texts.call_fed_open(line.line)
        if held is not None:
            fields = {RAN_FIELD: YES} if call.fields.get(RAN_FIELD) == YES and held.record.get(RAN_FIELD) != YES else {}
            if not fields and not written:
                return texts.NOTHING_TO_ADD
            return await self._again(held, fields, texts.CALL_WHY, standing, written)
        if call.action == RECORD:
            return texts.call_recorded(line.line)
        if RAN_FIELD not in call.fields:
            raise _Refused(texts.REASON_SAY_LINE_RAN)
        done = await self._sittings.report(self._run, LESSON, TUTOR, standing.today, call.fields,
                                           call.why or texts.CALL_WHY, SENT_CALL_ORIGIN, line, of_line=True)
        return self._closed(self._took(done), standing, written)

    def _still_open(self, line: str) -> str:
        return texts.call_beside_open(line)

    def _lesson_of_line(self, standing: SittingStanding) -> Optional[SittingRecord]:
        """The latest lesson of the call's day that runs the task's line, of the plan version the call had it from."""
        return next((s for s in reversed(standing.sittings) if self._task is not None
                     and s.performed_on == standing.today and s.line == self._task.line), None)

    async def _result(self, items: Tuple[Any, ...], evidence: WriteAnswer) -> None:
        """The call's own result beside its first sample of speech (module docstring)."""
        if self._result_written:
            return
        samples = [item for item in items if isinstance(item, dict) and item["kind"] == SAMPLE
                   and item["fields"].get("skill") == _SPEAKING]
        if evidence.failed and samples:         # which of the items was refused is told apart by asking again: a
            samples = [s for s in samples if not (await self._sent([s])).failed]     # piece written is found written
        if not samples:
            return
        fields = {"task": self._task.text} if self._task is not None else {}
        answer = await self._sent([{"op": "observe", "kind": CALL_RESULT, "fields": fields,
                                    "quote": longest_line(self._lines), "why": texts.CALL_RESULT_WHY}])
        self._result_written = not answer.failed

    async def _sent(self, records: List[Any]) -> WriteAnswer:
        return await self._write({"step": SITTING_STEP, "records": records})
