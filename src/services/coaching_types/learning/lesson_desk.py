"""The lesson's desk (COACHING_PLATFORM_RFC §5.6.2): what `learner_record` does to a course's lesson in one run. The op
`lesson` opens it, records what the learner did, closes it and reports one told of later; a phrase added for a lesson
and tonight's phrase sheet keep it too, so an evening whose tutor forgot to open one is still on record.

**What each call does, by where the evening stands** (the line's own outcome is `lesson_rule.py`'s, the pointer's move the
kernel's, `sittings.py`):

| Call | No lesson today | Open today | Closed today | Course paused or stopped |
|---|---|---|---|---|
| any, with `evidence` | written | written, but for a `record` or a `close` that names another line than the open one: refused whole, before anything is written | written | written |
| `open`, no line named | opens the next line; the trial during the intake | says it is open | opens another | refused: end the pause first |
| `open`, a line named | opens it, when the plan in force holds it | the same line: says it is open; another: refused, naming the open one | as with none | refused |
| `record` | kept, for the lesson opened or reported later that day: says to open or report it | counts for it; names what has no answer yet, and what is not on its line | judged again with it | kept, on no lesson |
| `close` | refused: names `report`, and the last lesson | closed by the tutor | judged again with what is given | as the state of the lesson |
| `report`, today | written whole, closed | closed by the tutor | judged again with what is given | written whole |
| `report`, a line named | that line's lesson of the day, as the rows here say; when the day had none of it, written whole beside what the day had | the open one's: closed by the tutor; another: as with none, and says which lesson is still open | as with none | as with none |
| `report`, a day before | that day's lesson (of the line named) judged again with what is given, or, when it had none, written whole; asks for the line once a later lesson or a new plan may have moved the course | the same | the same | the same |
| a phrase added for a lesson | opens one (`fallback`) on the line `open` would take, the phrase on it | the phrase goes on it | the phrase goes on it, judged again | the phrase is kept, on no lesson, unless one was held today |
| the sheet of a lesson of today | as a phrase, then closed by the sheet | closed by the sheet, which says the line was run | changes nothing | changes nothing |
| the sheet of an earlier lesson | changes nothing | changes nothing | changes nothing | changes nothing |

A lesson left open since an earlier day is no state of the evening: the kernel closes it by that day's end when a run
starts, and again before anything opens.

**What always holds.**
- The evidence of a call is written first and whatever becomes of the rest, and the answer says so first: a refusal
  never asks for an answer the learner gave. An item refused is refused alone. The one call refused whole (another line
  than the open one's) says so, and is sent again in the same turn.
- A lesson is closed on the word of a call about its own line, never of one that names another.
- An answer that belongs to no item of the lesson's line is said to, with the line that names it; an id is the plan's
  own when it differs by its case alone.
- One lesson is open at a time, and none is opened a second time by the same turn run again on another provider.
- A lesson is opened, closed and reported only in a run the learner is in, on their own turn. A call's review adds
  phrases of a call, which are no lesson's.
- Nothing here loses the phrase or the sheet it came with: a failure to keep the lesson is logged and said, and what was
  written stays.

The words and phrases of a lesson are merged in the write itself (`SittingInterface.feed`), so the lesson holds them
whoever closes it.

Public interface:
    LessonAnswer(text, failed)
    LessonDesk(sittings, programme, learner_present)
        .op(args) -> LessonAnswer               the op `lesson`; never raises
        .phrase_added(word_id, phrase) -> str   what the answer of the add says of the lesson; never raises
        .sheet_sent(day, phrases, today) -> str what the sheet's answer says of the lesson; never raises
"""
from dataclasses import dataclass, replace
from datetime import date
from typing import Any, Awaitable, Callable, Mapping, Optional, Tuple, Union

from ....domain.coaching.api import (NEXT_LINE_FIELD, TRIAL_LINE, BoundProgramme, Outcome, SittingAnswer,
                                     SittingInterface, SittingLine, SittingRecord, SittingStanding, SittingView,
                                     WriteAnswer,
                                     modality_refusals)
from ....domain.coaching_types.learning import lesson_texts as texts
from ....domain.coaching_types.learning.boxes import LESSON
from ....domain.coaching_types.learning.lesson_ops import (CLOSE, OPEN, RECORD, LessonCall, lesson_evidence,
                                                           parse_lesson)
from ....domain.coaching_types.learning.lesson_rule import SHEET, TUTOR, beside, missing, named_by
from ....utils.logger import logger

_CHAT, _INTAKE, _FALLBACK = "chat", "intake", "fallback"
_SITTING_STEP, SPOKEN = "sitting", "spoken"
Line = Union[SittingLine, str]
Written = Tuple[str, ...]                       # the ids of the evidence a call wrote
Phrases = Tuple[Tuple[str, str], ...]           # (word id, the phrase as the learner saw it), in the order added


@dataclass(frozen=True)
class LessonAnswer:
    text: str
    failed: bool = False


class _Refused(Exception):
    """Why the lesson part of a call was not done (a sentence)."""


def _name(line: Line) -> str:
    return line.line if isinstance(line, SittingLine) else str(line)


def _named(record: SittingRecord) -> str:
    return texts.lesson_named(_name(record.line), record.performed_on.isoformat())


def _with_phrases(phrases: Phrases) -> Callable[[Mapping[str, Any]], Mapping[str, Any]]:
    """The record fields that put `phrases` on a lesson that holds them not yet."""

    def add(held: Mapping[str, Any]) -> Mapping[str, Any]:
        words = tuple(held.get("words") or ())
        new = [(word_id, phrase) for word_id, phrase in phrases if word_id not in words]
        shown = [str(held["phrases"])] if held.get("phrases") else []
        return {"words": words + tuple(word_id for word_id, _ in new),
                "phrases": "; ".join(shown + [phrase for _, phrase in new])} if new else {}

    return add


class LessonDesk:
    """See the module docstring; one per run."""

    def __init__(self, sittings: SittingInterface, programme: BoundProgramme, learner_present: bool) -> None:
        self._sittings = sittings
        self._run = programme.run
        self._write = programme.write
        self._present = learner_present

    # ------------------------------------------------------------------------- the op

    async def op(self, args: Mapping[str, Any]) -> LessonAnswer:
        try:
            standing: Optional[SittingStanding] = await self._sittings.standing(self._run, LESSON)
        except Exception as e:                  # the evidence is written all the same
            self._failed("read", e)
            standing = None
        call = parse_lesson(args, standing.today) if standing is not None else texts.REASON_STORE
        if isinstance(call, LessonCall) and (wrong := self._another_is_open(call, standing)):
            return LessonAnswer(texts.answer("", texts.not_done(wrong, False)), failed=True)
        evidence = await self._evidence(args, standing)
        spoken = modality_refusals(evidence.text, SPOKEN) if evidence is not None else 0
        said = texts.evidence_written(evidence.text, spoken > 0) if evidence is not None else ""
        written = evidence.written if evidence is not None else ()
        kept = bool(written)
        try:
            if standing is None or isinstance(call, str):
                raise _Refused(str(call))
            if not self._present:
                raise _Refused(texts.REASON_LEARNER_AWAY)
            if call.action == OPEN:
                text = await self._open(call, standing, written)
            elif call.action == RECORD:
                if evidence is None:
                    raise _Refused(texts.REASON_NO_EVIDENCE)
                if evidence.failed and not kept:        # a spoken answer is not sent again, so nothing failed
                    return LessonAnswer(texts.answer(said, ""), failed=evidence.refused > spoken)
                text = await self._record(call, standing, written)
            elif call.action == CLOSE or call.day == standing.today:
                text = await self._close(call, standing, written)
            else:
                text = await self._report(call, standing, written)
        except _Refused as refusal:
            return LessonAnswer(texts.answer(said, texts.not_done(str(refusal), kept)), failed=True)
        except Exception as e:
            self._failed("written", e)
            return LessonAnswer(texts.answer(said, texts.not_done(texts.REASON_STORE, kept)), failed=True)
        return LessonAnswer(texts.answer(said, text))

    @staticmethod
    def _another_is_open(call: LessonCall, standing: Optional[SittingStanding]) -> str:
        """Why a record or a close that names a line is not the open lesson's. "" when it is, or none is open."""
        held = standing.open_now if standing is not None and call.day == standing.today else None
        if held is None or call.action not in (RECORD, CLOSE) or call.line in ("", _name(held.line)):
            return ""
        return texts.reason_line_is_open(_name(held.line), call.line)

    async def _evidence(self, args: Mapping[str, Any], standing: Optional[SittingStanding]) -> Optional[WriteAnswer]:
        """The call's evidence, written as the coaching tool writes it; None when it has none."""
        before, known = None, []
        if standing is not None:
            before = next((s.envelope.id for s in reversed(standing.sittings) if s.performed_on < standing.today), None)
            known = [i for line in standing.outline for i in named_by(line)]
        items = lesson_evidence(args, before, known)
        return await self._write({"step": _SITTING_STEP, "records": list(items)}) if items else None

    async def _open(self, call: LessonCall, standing: SittingStanding, written: Written) -> str:
        held = self._opened_by_this_turn(standing, call.line) or standing.open_now
        if held is not None and call.line in ("", _name(held.line)):
            return await self._opened(held, True, written, standing)
        line = self._line(standing, call.line)
        if held is not None:
            raise _Refused(texts.reason_other_open(_name(held.line), _name(line)))
        if not standing.active:
            raise _Refused(texts.reason_not_active(standing.status))
        return await self._opened(await self._new(standing, line), False, written, standing)

    def _opened_by_this_turn(self, standing: SittingStanding, line: str) -> Optional[SittingRecord]:
        """The lesson an earlier attempt of this same turn opened, which this attempt would open again."""
        turn = self._run.turn
        if turn is None or turn.attempt < 2:
            return None
        return next((s for s in reversed(standing.sittings) if s.envelope.turn is not None
                     and s.envelope.turn.id == turn.id and line in ("", _name(s.line))), None)

    @staticmethod
    def _line(standing: SittingStanding, named: str) -> Line:
        """The line a lesson of today runs: the one named, else the next one; the trial during the intake."""
        intake = standing.bound_for == _INTAKE
        if named == TRIAL_LINE or (not named and intake):
            if not intake:
                raise _Refused(texts.REASON_NO_TRIAL)
            return TRIAL_LINE
        line = standing.at(named) if named else standing.next
        if line is not None:
            return line
        if not standing.lines:
            raise _Refused(texts.REASON_NO_PLAN)
        raise _Refused(texts.reason_unknown_line(named, standing.lines) if named else texts.REASON_NO_LINE)

    async def _new(self, standing: SittingStanding, line: Line, origin: str = "") -> SittingRecord:
        origin = origin or (_INTAKE if line == TRIAL_LINE else _CHAT)
        return self._took(await self._sittings.open(self._run, LESSON, origin, line, standing.today)).record

    async def _opened(self, record: SittingRecord, again: bool, written: Written, standing: SittingStanding) -> str:
        view = await self._sittings.look(self._run, record)
        before = tuple(dict.fromkeys(s.performed_on.isoformat() for s in view.earlier))
        return texts.opened(_name(record.line), before, missing(view), again) + self._beside_line(view, written, standing)

    @staticmethod
    def _of(standing: SittingStanding, day: date, line: str) -> Optional[SittingRecord]:
        """The latest lesson of `day`, of the line named when one is."""
        return next((s for s in reversed(standing.sittings) if s.performed_on == day
                     and line in ("", _name(s.line))), None)

    async def _record(self, call: LessonCall, standing: SittingStanding, written: Written) -> str:
        if standing.open_now is not None:
            view = await self._sittings.look(self._run, standing.open_now)
            return texts.recorded(_name(standing.open_now.line), missing(view)) + self._beside_line(view, written, standing)
        held = self._of(standing, standing.today, call.line)
        if held is None:
            return texts.RECORDED_ALONE
        return await self._again(held, {}, texts.REPORT_WHY, standing, written)

    async def _close(self, call: LessonCall, standing: SittingStanding, written: Written) -> str:
        """A close, and a report of today."""
        if standing.open_now is not None and call.line in ("", _name(standing.open_now.line)):
            done = self._took(await self._sittings.close(self._run, LESSON, TUTOR, call.fields))
            return self._closed(done, standing, written)
        held = self._of(standing, standing.today, call.line)
        if held is not None:
            if not call.fields and not written:
                return texts.NOTHING_TO_ADD
            return await self._again(held, call.fields, call.why or texts.REPORT_WHY, standing, written)
        if call.action == CLOSE:
            raise _Refused(texts.reason_none_open(_named(standing.last) if standing.last is not None else "",
                                                  call.line))
        return await self._report(call, standing, written)

    async def _report(self, call: LessonCall, standing: SittingStanding, written: Written) -> str:
        """A lesson of the day `call.day`: that day's record (of the line named) judged again, or, when it had none,
        written closed."""
        held = self._of(standing, call.day, call.line)
        if held is not None:
            return await self._again(held, call.fields, call.why or texts.REPORT_WHY, standing, written)
        if "ran" not in call.fields:
            raise _Refused(texts.REASON_SAY_LINE_RAN)
        line = self._line(standing, call.line)
        moved = (standing.plan_day or call.day) > call.day or any(s.performed_on > call.day for s in standing.sittings)
        if moved and not call.line and line != TRIAL_LINE:      # the next line may not be the one that came next then
            raise _Refused(texts.reason_which_line(call.day.isoformat(), standing.lines))
        done = await self._sittings.report(self._run, LESSON, TUTOR, call.day, call.fields,
                                           call.why or texts.REPORT_WHY, _INTAKE if line == TRIAL_LINE else _CHAT, line,
                                           of_line=True)
        return self._closed(self._took(done), standing, written)

    async def _again(self, held: SittingRecord, fields: Mapping[str, Any], why: str, standing: SittingStanding,
                     written: Written) -> str:
        """The lesson `held` judged again. An amendment names a field, so one that brings evidence alone names the items
        recorded so far, which the rule writes afresh: what was said of the line stays as it was."""
        fields = fields or {"items": tuple(held.record.get("items") or ())}
        done = await self._sittings.report(self._run, LESSON, TUTOR, held.performed_on, fields, why, _CHAT, held.line,
                                           of_line=True)
        again = self._took(done)
        wanted = fields.get(NEXT_LINE_FIELD) or ""
        if held.outcome is Outcome.DONE and again.record.outcome is not Outcome.DONE:
            wanted = wanted or _name(held.line)         # the course went on, and only the opening of a lesson goes back
        return self._closed(again, standing, written, amended=True, wanted=wanted)

    def _closed(self, done: SittingAnswer, standing: SittingStanding, written: Written = (), amended: bool = False,
                wanted: str = "") -> str:
        """`wanted`: the line the tutor means to take next, which an amendment does not move the course to."""
        record, view = done.record, done.view
        lacks = missing(view) if view is not None else ()
        stays = standing.pointer.line if standing.pointer is not None else None
        after = texts.pointer_moved(done.pointer.line) if done.pointer is not None else texts.pointer_stays(stays)
        if done.pointer is not None and done.pointer.line and isinstance(record.line, SittingLine):
            after_it = replace(record.line, line=done.pointer.line)
            taught = next((s for s in standing.sittings if s.line == after_it and s.outcome is Outcome.DONE), None)
            if taught is not None:
                after += texts.taught_already(after_it.line, taught.performed_on.isoformat())
        held = standing.open_now
        if held is not None and held.envelope.id != record.envelope.id:
            after += texts.still_open(_name(held.line))
        if wanted and wanted != (done.pointer.line if done.pointer is not None else stays):
            after += texts.line_by_hand(wanted)
        return texts.closed(
            _named(record), record.outcome.value if record.outcome is not None else "unknown", amended=amended,
            ran=record.record.get("ran"), missing=lacks, nothing_tonight=not record.record.get("items"),
            spoken=self._run.modality.value == SPOKEN, pointer=after) + self._beside_line(view, written, standing)

    @staticmethod
    def _beside_line(view: Optional[SittingView], written: Written, standing: SittingStanding) -> str:
        lines = {i: line for line, fields in zip(standing.lines, standing.outline) for i in named_by(fields)}
        return texts.beside_line(beside(view, written), lines) if view is not None else ""

    @staticmethod
    def _took(answer: Union[SittingAnswer, str]) -> SittingAnswer:
        if isinstance(answer, str):
            raise _Refused(answer)
        return answer

    # ------------------------------------------------------------------------- what a phrase and a sheet do

    async def phrase_added(self, word_id: str, phrase: str) -> str:
        return await self._beside(self._phrase, ((word_id, phrase),), texts.phrase_alone)

    async def sheet_sent(self, day: date, phrases: Phrases, today: date) -> str:
        """`day`: the day the sheet's phrases were added, `today` that of the words ledger. It changes at midnight and
        the course's day some hours later, so a lesson that runs past midnight is of either."""
        async def close(held: Phrases) -> str:
            standing = await self._sittings.standing(self._run, LESSON)
            if day not in (standing.today, today):
                return texts.SHEET_OF_ANOTHER_DAY
            if standing.open_now is None and standing.last is not None and standing.last.performed_on == standing.today:
                return texts.SHEET_CLOSED_ALREADY
            if standing.open_now is None:
                await self._fallback(standing)
            # A day may hold two lessons, and its sheet the phrases of both: each stays on the record it is on.
            known = {word for s in standing.sittings for word in s.record.get("words") or ()}
            await self._feed(tuple(p for p in held if p[0] not in known))
            return self._closed(self._took(await self._sittings.close(self._run, LESSON, SHEET, {})), standing)

        return await self._beside(close, phrases, texts.sheet_alone)

    async def _phrase(self, phrases: Phrases) -> str:
        standing = await self._sittings.standing(self._run, LESSON)
        held = standing.last
        if standing.open_now is not None:
            await self._feed(phrases)
            return ""
        if held is not None and held.performed_on == standing.today:
            self._took(await self._sittings.report(self._run, LESSON, TUTOR, held.performed_on,
                                                   _with_phrases(phrases)(held.record), texts.WORDS_WHY, _CHAT, held.line,
                                                   of_line=True))
            return texts.PHRASE_LATE
        opened = await self._fallback(standing)
        await self._feed(phrases)
        return texts.phrase_opened(_name(opened.line))

    async def _fallback(self, standing: SittingStanding) -> SittingRecord:
        """A lesson nobody opened, on the line `open` would take."""
        if not standing.active:
            raise _Refused(f"the course is {standing.status} today")
        return await self._new(standing, self._line(standing, ""), _FALLBACK)

    async def _feed(self, phrases: Phrases) -> None:
        self._took(await self._sittings.feed(self._run, LESSON, _with_phrases(phrases)))

    async def _beside(self, keep: Callable[[Phrases], Awaitable[str]], phrases: Phrases,
                      alone: Callable[[str], str]) -> str:
        """What a phrase or a sheet does to the lesson, once it is itself done; nothing in a run the learner is not in."""
        if not self._present:
            return ""
        try:
            return await keep(phrases)
        except _Refused as refusal:
            return alone(str(refusal))
        except Exception as e:
            self._failed("kept beside a phrase or a sheet", e)
            return texts.LESSON_NOT_KEPT

    def _failed(self, what: str, e: Exception) -> None:
        logger.error("[LessonDesk] %s:%s the lesson was not %s: %s: %s", self._run.user_id[:8], self._run.slug, what,
                     type(e).__name__, e, exc_info=True)

