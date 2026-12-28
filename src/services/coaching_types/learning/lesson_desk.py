"""The lesson's desk (COACHING_PLATFORM_RFC §5.6.2): what `learner_record` does to a course's lesson in one run. The op
`lesson` opens it, records what the learner did, closes it and reports one told of later; a phrase added for a lesson
and tonight's phrase sheet keep it too, so an evening whose tutor forgot to open one is still on record.

**What each call does, by where the evening stands** (the line's outcome and the pointer's move are
the kernel's, `line_rule.py` and `sittings.py`, over what `lesson_rule.py` declares):

| Call | No lesson today | Open today | Closed today | Course paused or stopped |
|---|---|---|---|---|
| any, with `evidence` | written | written; a `record` or a `close` that names another line than the open one is refused after it | written | written |
| `open`, no line named | opens the next line, with the plan and the call's sheet sent, and names its parts by their ids; the trial during the intake; refused without a plan, or, on a plan's line, without a sheet that holds | says it is open; a plan sent becomes its plan when it had none, a sheet its sheet | opens another | refused: end the pause first |
| `open`, a line named | opens it, when the plan in force holds it | the same line: says it is open; another: refused, naming the open one | as with none | refused |
| `record` | kept, for the lesson opened or reported later that day: says to open or report it | counts for it; names what is neither on its line nor in its plan; a plan sent changes the lesson's | judged again with it | kept, on no lesson |
| `record`, with `homework` | refused: names the last lesson | on its record at once; a close that names homework too writes the same field, and one that says none leaves what is there | on the record of the day's last lesson | as the state of the lesson |
| any but `open`, with `call_sheet` | not kept | takes the place of the sheet the lesson had | added to the day's last lesson | as the state of the lesson |
| any, with `call_steps` | not kept; left out when no intake is going on | takes the place of the text the meeting of the intake had; of a lesson: left out | added to the day's last meeting; sent for a meeting of another day while the open one has its own, it takes the place of that | as the state of the lesson |
| any, with `asked_once` | the question is marked on the last lesson's record; refused when there is none | on its record, before a close | on the record of the day's last lesson | as the state of the lesson |
| `close` | refused: names `report`, and the last lesson | closed by the tutor | judged again with what is given | as the state of the lesson |
| `report`, today | written whole, closed | closed by the tutor | judged again with what is given | written whole |
| `report`, a line named | that line's lesson of the day, as the rows here say; when the day had none of it, written whole beside what the day had | the open one's: closed by the tutor; another: as with none, and says which lesson is still open | as with none | as with none |
| `report`, a day before | that day's lesson (of the line named) judged again with what is given, or, when it had none, written whole; asks for the line once a later lesson or a new plan may have moved the course | the same | the same | the same |
| a phrase added for a lesson | opens one (`fallback`) on the line `open` would take, the phrase on it; in the intake none: the phrase is kept, on no lesson | the phrase goes on it | the phrase goes on it, judged again | the phrase is kept, on no lesson, unless one was held today |
| a word added with no block | the word is kept, on no lesson | the word goes on it: one that mends a mistake carries no block | as with none | as with none |
| the sheet of a lesson of today | as a phrase, then closed by the sheet | closed by the sheet, which says nothing of the line | changes nothing | changes nothing |
| the sheet of an earlier lesson | changes nothing | changes nothing | changes nothing | changes nothing |

A lesson left open since an earlier day is no state of the evening: the kernel closes it by that day's end when a run
starts, and again before anything opens.

**The lesson's plan** (`lesson_plan`) is the kernel's to check and keep (`sitting_plan.py`), and the summary's to show. The
desk hands it on, with the ids Learning vouches for: what an answer may be of (`known`: the learner's words, and what the
packs teach) and what is only named (`named_beside`: the typical mistakes). The sheet of the call takes the same ids
(`SittingInterface.nameable`). They are read only when a plan or a sheet was sent. A lesson that code opened, by a phrase or a sheet, has none until the tutor sends one, and
one reported whole or held in a call has none at all: a plan sent there is said not to be kept, and nothing else of the
call waits for it. One sent with a close is put on the lesson first; refused, it is said so and the lesson closes; kept
while the close itself is refused or fails, both are said.

**What always holds.**
- The evidence of a call is written first and whatever becomes of the rest, and the answer says so first: a refusal
  never asks for an answer the learner gave. An item refused is refused alone.
- A lesson is closed on the word of a call about its own line, never of one that names another.
- An answer to a thing that neither the lesson's line nor its plan names is said to be beside it, with the line that
  names it; an id is the plan's own when it differs by its case alone.
- What the summary shows under the next message, the plan, what the line still lacks, the days it was begun on, is not
  repeated in an answer; a close names what is lacking, since that is why the line stays.
- **The end is one call.** The close of a lesson of today, or the report that writes one whole, says why the line stopped
  and brings the last answers; of a lesson that owes its call (`lesson_rule.py`) it brings the task as the goodbye gives it
  (`homework`) and the call's sheet written anew, from what was really met; of a meeting of the intake what Lelik is to ask in its
  call (`call_steps`), unless it has one or its `homework` says that they want none. The first in a run that leaves one of these out is
  refused once with all that it lacks and why; the next is taken as it comes, so no lesson hangs open. A one-time question
  that still waits (`ask_once.py`) is none of these: the state carries it into the next lesson, and `asked_once` with the
  close marks it. That it was asked is kept on the desk, so a turn run again is asked anew. The phrase sheet
  sent after a close that came back goes out and ends nothing: the lesson is open, as that close said, until the close
  sent again, or, when none is, until the fold once they are quiet.
- **The sheet of the call** (`lesson_sheet.py`) is refused by itself when it does not hold, but for the opening's: the
  lesson closes all the same. The end's is written after the close, as an addition to the lesson: by that the fold knows
  that it is no longer the one the lesson was planned with (`fold_end.py`). A lesson that owes no call, the trial or one
  from before calls were owed, takes none.
- **The task of an intake's call** (`call_steps.py`) goes the same way: refused by itself when it is too long, taken by a
  meeting of an intake that is going on, written after the close.
- A `homework_done` is about the last lesson whose homework has no answer yet (`homework_kept.answered_of`); a lesson with a
  call is answered by the call alone.
- One lesson is open at a time, and none is opened a second time by the same turn run again on another provider.
- A lesson is opened, closed and reported only in a run the learner is in, on their own turn. A call's review adds
  phrases of a call, which are no lesson's.
- Nothing here loses the phrase or the sheet it came with: a failure to keep the lesson is logged and said, and what was
  written stays.

The words and phrases of a lesson are merged in the write itself (`SittingInterface.feed`), so the lesson holds them
whoever closes it.

Public interface:
    LessonAnswer(text, failed)
    LessonDesk(sittings, programme, learner_present, known=…, named_beside=())
        .op(args) -> LessonAnswer               the op `lesson`; never raises
        .phrase_added(word_id, phrase, of_block=True) -> str   what the answer of the add says of the lesson; never raises
        .words_held() -> tuple[str, ...]        the words on the record of today's lessons, for their sheet; never raises
        .sheet_sent(day, phrases, today) -> str what the sheet's answer says of the lesson; never raises
"""
from dataclasses import dataclass, replace
from datetime import date
from typing import Any, Awaitable, Callable, Collection, Dict, Mapping, Optional, Set, Tuple, Union

from ....domain.coaching.api import (NEXT_LINE_FIELD, RAN_FIELD, STOPPED_FIELD, STOPPED_WORDS_FIELD, TRIAL_LINE,
                                     BoundProgramme, Outcome, SittingAnswer,
                                     SittingInterface, SittingLine, SittingRecord, SittingStanding, SittingView,
                                     WriteAnswer, missing_things, modality_refusals, owes, owes_alone)
from ....domain.coaching_types.learning import lesson_texts as texts
from ....domain.coaching_types.learning.ask_once import marked, named, waiting
from ....domain.coaching_types.learning.boxes import LESSON, LESSON_BOX
from ....domain.coaching_types.learning.call_steps import STEPS_FIELD, STEPS_MAX, of_intake, stands_open
from ....domain.coaching_types.learning.homework_kept import answered_of, answers, homework_is_in
from ....domain.coaching_types.learning.lesson_ops import (CLOSE, HOMEWORK_PARAM, OPEN, RECORD, LessonCall, homework_set,
                                                           lesson_evidence, names_none, parse_lesson)
from ....domain.coaching_types.learning.lesson_rule import (CALL_FIELD, LESSON_THINGS, SHEET, SHEET_FIELD, TUTOR, YES, beside, counts,
                                                            is_word, worked_unanswered)
from ....domain.coaching_types.learning.lesson_sheet import Sheet, parse_sheet, sheet_text
from ....domain.coaching_types.learning.vocabulary import HOMEWORK_DONE
from ....utils.logger import logger

_CHAT, _INTAKE, _FALLBACK = "chat", "intake", "fallback"
SITTING_STEP, SPOKEN = "sitting", "spoken"
Line = Union[SittingLine, str]
Written = Tuple[str, ...]                       # the ids of the evidence a call wrote
Phrases = Tuple[Tuple[str, str], ...]           # (word id, the phrase as the learner saw it), in the order added
Known = Callable[[], Awaitable[Collection[str]]]    # the ids Learning vouches for in a lesson's plan and its call's sheet
Sent = Optional[Mapping[str, Any]]              # a call's sheet as it came


async def _none_known() -> Collection[str]:
    return ()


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

    def __init__(self, sittings: SittingInterface, programme: BoundProgramme, learner_present: bool,
                 known: Known = _none_known, named_beside: Collection[str] = ()) -> None:
        self._sittings = sittings
        self._known = known
        self._named_beside = named_beside
        self._came_back: Optional[Mapping[str, Any]] = None     # what the close said that was asked for more
        self._came_sheet: Sent = None           # and the call's sheet it brought
        self._came_steps = ""                   # and the task of an intake's call
        self._homework_answered: Set[str] = set()               # the lessons whose homework this run recorded an answer to
        self._run = programme.run
        self._write = programme.write
        self._programme = programme
        self._present = learner_present

    # ------------------------------------------------------------------------- the op

    async def op(self, args: Mapping[str, Any]) -> LessonAnswer:
        try:
            standing: Optional[SittingStanding] = await self._sittings.standing(self._run, LESSON)
        except Exception as e:                  # the evidence is written all the same
            self._failed("read", e)
            standing = None
        call = parse_lesson(args, standing.today) if standing is not None else texts.REASON_STORE
        evidence = await self._evidence(args, standing)
        spoken = modality_refusals(evidence.text, SPOKEN) if evidence is not None else 0
        said = texts.evidence_written(evidence.text, spoken > 0) if evidence is not None else ""
        written = evidence.written if evidence is not None else ()
        kept = bool(written)
        planned, refused = "", False            # known to a refusal too: a plan is put on the lesson before the rest
        try:
            if standing is None or isinstance(call, str):
                raise _Refused(str(call))
            if not self._present:
                raise _Refused(texts.REASON_LEARNER_AWAY)
            held = standing.open_now
            if held is not None and call.action in (RECORD, CLOSE) and call.line not in ("", _name(held.line)):
                raise _Refused(texts.reason_line_is_open(_name(held.line), call.line))
            unmarked = False
            if call.asked and call.action in (RECORD, CLOSE):       # before the close, which it does not wait for
                mark, unmarked = await self._marked(call.asked, standing)
                said += mark
            if call.action == OPEN:
                text = await self._open(call, standing, written)
            elif call.action == RECORD:
                if (evidence is None and call.plan is None and call.sheet is None and not call.steps
                        and HOMEWORK_PARAM not in call.fields and not call.asked):
                    raise _Refused(texts.REASON_NO_EVIDENCE)
                planned, refused = await self._planned(call, standing)
                of_today = standing.open_now or self._of(standing, standing.today, call.line)
                sheet, unkept = await self._sheet_put(call.sheet, of_today)
                steps, left_out = await self._steps_put(call.steps, of_today, standing)
                planned, refused = planned + sheet + steps, refused or unkept or left_out
                if HOMEWORK_PARAM in call.fields:
                    planned += await self._homework(call, standing)
                if evidence is None or evidence.failed and not kept:
                    # A spoken answer is not sent again, so nothing failed.
                    failed = refused or unmarked or (evidence is not None and evidence.refused > spoken)
                    return LessonAnswer(texts.answer(said, planned.lstrip()), failed=failed)
                return LessonAnswer(texts.answer(said, await self._record(call, standing, written) + planned),
                                    failed=refused)
            elif call.action == CLOSE or call.day == standing.today:
                planned, refused = await self._planned(call, standing)
                text = await self._close(call, standing, written) + planned
            else:
                text = await self._report(call, standing, written) + (texts.PLAN_NEEDS_OPEN if call.plan else "")
        except _Refused as refusal:
            return LessonAnswer(texts.answer(said, texts.not_done(str(refusal), kept, planned, bool(planned) and not refused)),
                                failed=True)
        except Exception as e:
            self._failed("written", e)
            return LessonAnswer(texts.answer(said, texts.not_done(texts.REASON_STORE, kept, planned,
                                                                  bool(planned) and not refused)), failed=True)
        if call.asked and call.action not in (RECORD, CLOSE):
            text += f" {(await self._marked(call.asked, None))[0]}"
        return LessonAnswer(texts.answer(said, text))

    async def _marked(self, asked: str, standing: Optional[SittingStanding]) -> Tuple[str, bool]:
        """The one-time question `asked` marked on the open lesson, else on the last one: what is said of it, and whether it
        was left unmarked. `standing`: None after a call that moved the lesson, so it is read again. The rest of the
        call never waits for it."""
        try:
            now = standing or await self._sittings.standing(self._run, LESSON)
            facts = self._programme.facts
            question = named(asked, facts, dict(zip(now.lines, now.outline)))
            if question is None:
                return texts.no_such_question(asked, [q.name for q in waiting(facts)]), True
            text, last = question.text, now.last
            if now.open_now is not None:
                done = await self._sittings.feed(self._run, LESSON, lambda held: marked(held, text))
            elif last is not None:
                done = await self._sittings.report(self._run, LESSON, TUTOR, last.performed_on, marked(last.record, text),
                                                   texts.REPORT_WHY, _CHAT, last.line, of_line=True)
            else:
                return texts.question_unmarked(texts.REASON_NOTHING_MARKED), True
            return (texts.question_unmarked(done), True) if isinstance(done, str) else (texts.QUESTION_MARKED, False)
        except Exception as e:
            self._failed("marked with its question", e)
            return texts.question_unmarked(texts.REASON_MARK_UNWRITTEN), True

    async def _evidence(self, args: Mapping[str, Any], standing: Optional[SittingStanding]) -> Optional[WriteAnswer]:
        """The call's evidence, written as the coaching tool writes it; None when it has none."""
        items = self._items(args, standing)
        answer = await self._write({"step": SITTING_STEP, "records": list(items)}) if items else None
        if answer is not None and answer.written:
            self._homework_answered |= {i for item in items if isinstance(item, dict) and item["kind"] == HOMEWORK_DONE
                                        for i in item["about"]}
        return answer

    def _items(self, args: Mapping[str, Any], standing: Optional[SittingStanding]) -> Tuple[Any, ...]:
        of, known = None, []
        if standing is not None:
            of = answered_of(standing.sittings, standing.today, answers(self._programme.facts) | self._homework_answered)
            known = [i for line in standing.outline for i in LESSON_THINGS.ids(line)]
        return lesson_evidence(args, of, known)

    async def _open(self, call: LessonCall, standing: SittingStanding, written: Written) -> str:
        held = self._opened_by_this_turn(standing, call.line) or standing.open_now
        if held is not None and call.line in ("", _name(held.line)):
            return await self._open_already(held, call, written, standing)
        line = self._line(standing, call.line)
        if held is not None:
            raise _Refused(texts.reason_other_open(_name(held.line), _name(line)))
        if not standing.active:
            raise _Refused(texts.reason_not_active(standing.status))
        of_plan = isinstance(line, SittingLine)
        known = await self._ids(line) if call.plan is not None or call.sheet is not None else ()
        sheet = parse_sheet(call.sheet, known) if of_plan and call.sheet is not None else None
        if of_plan and not isinstance(sheet, Sheet):
            raise _Refused(texts.reason_opens_with(call.plan, sheet or ""))
        record = await self._new(standing, line, plan=call.plan, sheet=sheet if isinstance(sheet, Sheet) else None, known=known)
        return await self._opened(record, False, written, standing) + (
            texts.SHEET_NOT_OWED if call.sheet is not None and not of_plan else "") + (
            await self._steps_put(call.steps, record, standing))[0]

    async def _open_already(self, held: SittingRecord, call: LessonCall, written: Written,
                            standing: SittingStanding) -> str:
        """An opening of the lesson that is open: it opens nothing, gives the lesson a plan when it has none, and its call's
        sheet when one was sent."""
        plan, open_now = "", held is standing.open_now
        if held is standing.open_now and call.plan is not None:
            record = await self._new(standing, held.line, plan=call.plan, known=await self._vouched())
            plan = texts.PLAN_STAYS if held.plan is not None else self._plan_now(record, held)
            held = record
        elif held is standing.open_now and held.plan is None:
            plan = texts.NO_PLAN_YET
        if open_now and call.sheet is not None:
            plan += (await self._sheet_put(call.sheet, held))[0]
        elif open_now and owes(LESSON_BOX, held.record) and not held.record.get(SHEET_FIELD):
            plan += texts.NO_SHEET_YET
        plan += (await self._steps_put(call.steps, held, standing))[0]
        return await self._opened(held, True, written, standing) + plan

    async def _vouched(self) -> Tuple[str, ...]:
        return (*await self._known(), *self._named_beside)

    async def _ids(self, line: Line) -> Tuple[str, ...]:
        """What the plan of a lesson on `line` and the sheet of its call may name: one reading for both."""
        return await self._sittings.nameable(self._run, LESSON, line, await self._vouched())

    async def _sheet_put(self, sent: Sent, held: Optional[SittingRecord]) -> Tuple[str, bool]:
        """What became of the sheet sent for the lesson `held` ("": none was sent), and whether it was not kept. It never
        takes the rest of the call with it."""
        if sent is None:
            return "", False
        if held is None:
            return texts.SHEET_NEEDS_LESSON, True
        if not held.record.get(CALL_FIELD):
            return texts.SHEET_NOT_OWED, True
        try:
            sheet = parse_sheet(sent, await self._ids(held.line))
            if not isinstance(sheet, Sheet):
                return texts.sheet_refused(str(sheet)), True
            fields = {SHEET_FIELD: sheet_text(sheet)}
            done = (await self._sittings.feed(self._run, LESSON, lambda record: fields) if held.closed_at is None else
                    await self._sittings.amend(self._run, LESSON, held.envelope.id, fields, texts.SHEET_WHY))
            return (texts.sheet_refused(done), True) if isinstance(done, str) else (
                texts.SHEET_FOR_PRACTICE if homework_is_in(held.record) else texts.SHEET_KEPT, False)
        except Exception as e:
            self._failed("given its call's sheet", e)
            return texts.sheet_refused(texts.REASON_SHEET_UNWRITTEN), True

    async def _steps_put(self, sent: str, held: Optional[SittingRecord], standing: SittingStanding) -> Tuple[str, bool]:
        """The same of the task of an intake's call, sent for the meeting `held`. The one written last is played, so while
        another meeting is open with a text of its own, this one takes its place there."""
        if not sent:
            return "", False
        if not of_intake(held.line if held is not None else TRIAL_LINE, standing.bound_for):
            return texts.STEPS_NOT_HERE, True
        if held is None:
            return texts.STEPS_NEED_MEETING, True
        if len(sent) > STEPS_MAX:
            return texts.steps_refused(texts.reason_steps_long(len(sent))), True
        now = standing.open_now
        elsewhere = now is not None and now.envelope.id != held.envelope.id and stands_open(now)
        kept = (texts.steps_wait(standing.status) if not standing.active else
                texts.STEPS_ON_OPEN if elsewhere else texts.STEPS_KEPT)
        try:
            fields = {STEPS_FIELD: sent}
            done = (await self._sittings.feed(self._run, LESSON, lambda record: fields)
                    if elsewhere or held.closed_at is None else
                    await self._sittings.amend(self._run, LESSON, held.envelope.id, fields, texts.STEPS_WHY))
            return (texts.steps_refused(done), True) if isinstance(done, str) else (kept, False)
        except Exception as e:
            self._failed("given the task of its call", e)
            return texts.steps_refused(texts.REASON_STEPS_UNWRITTEN), True

    async def _planned(self, call: LessonCall, standing: SittingStanding) -> Tuple[str, bool]:
        """What became of the plan sent with a call about today's lesson ("": none was sent), and whether it was refused."""
        held = standing.open_now
        if call.plan is None:
            return "", False
        if held is None or call.line not in ("", _name(held.line)):
            return texts.PLAN_NEEDS_OPEN, True
        done = await self._sittings.change_plan(self._run, LESSON, call.plan, await self._vouched())
        return (texts.plan_refused(done), True) if isinstance(done, str) else (self._plan_now(done.record, held), False)

    async def _homework(self, call: LessonCall, standing: SittingStanding) -> str:
        """The homework of a `record`, put on the lesson it was set in: today's open one, else the day's last. The close
        writes the same field, so homework is on a lesson once."""
        homework = {HOMEWORK_PARAM: call.fields[HOMEWORK_PARAM]}
        kept = texts.NO_HOMEWORK_KEPT if names_none(str(homework[HOMEWORK_PARAM])) else texts.HOMEWORK_KEPT
        held = standing.open_now or self._of(standing, standing.today, call.line)
        if held is not None and homework_is_in(held.record):
            return texts.HOMEWORK_IS_IN
        if standing.open_now is not None:
            self._took(await self._sittings.feed(self._run, LESSON, lambda held: homework))
            return kept
        if held is None:
            raise _Refused(texts.reason_homework_of_no_lesson(_named(standing.last) if standing.last is not None else ""))
        self._took(await self._sittings.report(self._run, LESSON, TUTOR, held.performed_on, homework,
                                               call.why or texts.REPORT_WHY, _CHAT, held.line, of_line=True))
        return kept

    @staticmethod
    def _plan_now(record: SittingRecord, before: SittingRecord) -> str:
        parts = [part.id for part in record.plan.parts_now] if record.plan is not None else []
        return texts.plan_now(parts, before.plan is None, record.plan == before.plan)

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

    async def _new(self, standing: SittingStanding, line: Line, origin: str = "",
                   plan: Optional[Mapping[str, Any]] = None, sheet: Optional[Sheet] = None,
                   known: Collection[str] = ()) -> SittingRecord:
        opened = await self._sittings.open(
            self._run, LESSON, origin or (_INTAKE if line == TRIAL_LINE else _CHAT), line, standing.today, plan,
            known,
            {SHEET_FIELD: sheet_text(sheet)} if sheet is not None else None)
        if isinstance(opened, str) and not origin and not (plan or {}).get("parts"):
            raise _Refused(texts.reason_opens_with_plan(opened))
        return self._took(opened).record

    async def _opened(self, record: SittingRecord, again: bool, written: Written, standing: SittingStanding) -> str:
        said = texts.opened(_name(record.line), again, [] if again or record.plan is None else
                            [part.id for part in record.plan.parts_now])
        if not written:
            return said
        return said + self._beside_line(record, await self._sittings.look(self._run, record), written, standing)

    @staticmethod
    def _of(standing: SittingStanding, day: date, line: str) -> Optional[SittingRecord]:
        """The latest lesson of `day`, of the line named when one is."""
        return next((s for s in reversed(standing.sittings) if s.performed_on == day
                     and line in ("", _name(s.line))), None)

    async def _record(self, call: LessonCall, standing: SittingStanding, written: Written) -> str:
        if standing.open_now is not None:
            view = await self._sittings.look(self._run, standing.open_now)
            return texts.recorded(_name(standing.open_now.line), counts(view, written)) + self._beside_line(
                standing.open_now, view, written, standing)
        held = self._of(standing, standing.today, call.line)
        if held is None:
            return texts.RECORDED_ALONE
        return await self._again(held, {}, texts.REPORT_WHY, standing, written)

    async def _close(self, call: LessonCall, standing: SittingStanding, written: Written) -> str:
        """A close, and a report of today."""
        if standing.open_now is not None and call.line in ("", _name(standing.open_now.line)):
            held = standing.open_now
            fields = self._end_fields(call, held.record)
            sheet, steps = await self._ask_once(fields, call, held, held.line, standing)
            done = self._took(await self._sittings.close(self._run, LESSON, TUTOR, fields))
            self._came_back = None
            return self._closed(done, standing, written) + self._untaken(call, held.record) + (
                await self._sheet_put(sheet, done.record))[0] + (await self._steps_put(steps, done.record, standing))[0]
        held_today = self._of(standing, standing.today, call.line)
        if held_today is not None:
            return await self._add(held_today, call, standing, written)
        if call.action == CLOSE:
            raise _Refused(texts.reason_none_open(_named(standing.last) if standing.last is not None else "",
                                                  call.line))
        return await self._report(call, standing, written)

    async def _add(self, held: SittingRecord, call: LessonCall, standing: SittingStanding, written: Written) -> str:
        """What a call adds to the closed lesson `held`: it is judged again, unless what its call plays was sent alone."""
        fields = self._end_fields(call, held.record)
        said = await self._again(held, fields, call.why or texts.REPORT_WHY, standing, written) if fields or written else ""
        said += self._untaken(call, held.record) + (await self._sheet_put(call.sheet, held))[0] + (
            await self._steps_put(call.steps, held, standing))[0]
        return said.lstrip() or texts.NOTHING_TO_ADD

    async def _report(self, call: LessonCall, standing: SittingStanding, written: Written) -> str:
        """A lesson of the day `call.day`: that day's record (of the line named) judged again, or, when it had none,
        written closed."""
        held = self._of(standing, call.day, call.line)
        if held is not None:
            return await self._add(held, call, standing, written)
        if RAN_FIELD not in call.fields:
            raise _Refused(texts.REASON_SAY_LINE_RAN)
        line = self._line(standing, call.line)
        moved = (standing.plan_day or call.day) > call.day or any(s.performed_on > call.day for s in standing.sittings)
        if moved and not call.line and line != TRIAL_LINE:      # the next line may not be the one that came next then
            raise _Refused(texts.reason_which_line(call.day.isoformat(), standing.lines))
        fields = self._end_fields(call, {})
        sheet, steps = (await self._ask_once(fields, call, None, line, standing) if call.day == standing.today
                        else (call.sheet, call.steps))
        done = self._took(await self._sittings.report(
            self._run, LESSON, TUTOR, call.day, fields, call.why or texts.REPORT_WHY,
            _INTAKE if line == TRIAL_LINE else _CHAT, line, of_line=True))
        self._came_back = None
        return self._closed(done, standing, written) + (await self._sheet_put(sheet, done.record))[0] + (
            await self._steps_put(steps, done.record, standing))[0]

    # ------------------------------------------------------------------------- the end's duties

    @staticmethod
    def _end_fields(call: LessonCall, record: Mapping[str, Any]) -> Dict[str, Any]:
        """The record fields of a call that ends or completes a lesson. Homework on the record stays when the call says
        none: no more is meant, and the learner has what was set in the evening. None is taken once its call is in."""
        fields = dict(call.fields)
        if homework_is_in(record) or homework_set(record) and names_none(str(fields.get(HOMEWORK_PARAM) or "")):
            fields.pop(HOMEWORK_PARAM, None)
        return fields

    @staticmethod
    def _untaken(call: LessonCall, record: Mapping[str, Any]) -> str:
        return texts.HOMEWORK_IS_IN if homework_is_in(record) and HOMEWORK_PARAM in call.fields else ""

    async def _ask_once(self, fields: Mapping[str, Any], call: LessonCall, held: Optional[SittingRecord], line: Line,
                        standing: SittingStanding) -> Tuple[Sent, str]:
        """Refuse a close that leaves something of the end out, the first time in this run; else the call's sheet it brings and
        the task of an intake's call, each that of the close which came back when it has none itself. Kept on the desk and
        nowhere else: a turn run again, on another provider too, is another writer, who has not been asked. `held`: the lesson
        open now; None for one reported whole, on `line`."""
        sheet, steps = call.sheet, call.steps
        if self._came_back is not None:
            return sheet if sheet is not None else self._came_sheet, steps or self._came_steps
        reason, unanswered = await self._left_out(fields, held)
        record = {**(held.record if held is not None else {}), **fields}
        owed = owes(LESSON_BOX, record) if held is not None else isinstance(line, SittingLine)
        no_task, no_sheet = owed and not homework_set(record), owed and sheet is None
        no_calls = bool(record.get(HOMEWORK_PARAM)) and not homework_set(record)        # their word, on record
        no_steps = of_intake(line, standing.bound_for) and not (steps or record.get(STEPS_FIELD) or no_calls)
        if reason or unanswered or no_task or no_sheet or no_steps:
            self._came_back, self._came_sheet, self._came_steps = fields, sheet, steps
            raise _Refused(texts.close_owes(reason, unanswered, no_task, no_sheet, no_steps))
        return sheet, steps

    async def _left_out(self, fields: Mapping[str, Any],
                        held: Optional[SittingRecord]) -> Tuple[bool, Tuple[str, ...]]:
        view = await self._sittings.look(self._run, held) if held is not None else None
        record = {**(held.record if held is not None else {}), **fields}
        ran = record.get(RAN_FIELD)
        reason = ran != YES and not (record.get(STOPPED_FIELD) or record.get(STOPPED_WORDS_FIELD))
        unanswered: Tuple[str, ...] = ()
        if view is not None and self._run.modality.value != SPOKEN:     # a spoken answer is not stored
            asked = set(await self._known())
            told = LESSON_THINGS.here(view).union(*(LESSON_THINGS.answered(e.kind, e.corrected) for e in view.evidence
                                                    if e.corrected is not None))       # a corrected answer is one too
            of_parts = worked_unanswered(held, told) if held is not None else ()
            unanswered = tuple(dict.fromkeys((
                *(missing_things(LESSON_BOX, view) if ran == YES and not fields.get(NEXT_LINE_FIELD) else ()),
                *(i for i in of_parts if i in asked and not is_word(i)))))
        return reason, unanswered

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
        lacks = missing_things(LESSON_BOX, view) if view is not None else ()
        stays = standing.pointer.line if standing.pointer is not None else None
        about = {line: str(fields.get("what") or "") for line, fields in zip(standing.lines, standing.outline)}
        after = (texts.pointer_moved(done.pointer.line, about.get(done.pointer.line or "", ""))
                 if done.pointer is not None else texts.pointer_stays(stays, about.get(stays or "", "")))
        if done.pointer is not None and done.pointer.line and isinstance(record.line, SittingLine):
            after_it = replace(record.line, line=done.pointer.line)
            taught = next((s for s in standing.sittings if s.line == after_it and s.outcome is Outcome.DONE), None)
            if taught is not None:
                after += texts.taught_already(after_it.line, taught.performed_on.isoformat())
        held = standing.open_now
        if held is not None and held.envelope.id != record.envelope.id:
            after += self._still_open(_name(held.line))
        if wanted and wanted != (done.pointer.line if done.pointer is not None else stays):
            after += texts.line_by_hand(wanted)
        return texts.closed(
            _named(record), record.outcome.value if record.outcome is not None else "unknown", amended=amended,
            ran=record.record.get(RAN_FIELD), missing=lacks, nothing_tonight=not LESSON_THINGS.ids(record.record),
            spoken=self._run.modality.value == SPOKEN, pointer=after, call=str(record.record.get(CALL_FIELD) or ""),
            call_alone=owes_alone(LESSON_BOX, record)) + self._beside_line(record, view, written, standing)

    def _still_open(self, line: str) -> str:
        return texts.still_open(line)

    @staticmethod
    def _beside_line(record: SittingRecord, view: Optional[SittingView], written: Written,
                     standing: SittingStanding) -> str:
        """What the call answered that neither the line nor the lesson's plan names."""
        if view is None:
            return ""
        lines = {i: line for line, fields in zip(standing.lines, standing.outline) for i in LESSON_THINGS.ids(fields)}
        meant = record.plan.touches if record.plan is not None else ()
        return texts.beside_line([i for i in beside(view, written) if i not in meant], lines)

    @staticmethod
    def _took(answer: Union[SittingAnswer, str]) -> SittingAnswer:
        if isinstance(answer, str):
            raise _Refused(answer)
        return answer

    # ------------------------------------------------------------------------- what a phrase and a sheet do

    async def phrase_added(self, word_id: str, phrase: str, of_block: bool = True) -> str:
        return await self._beside(self._phrase if of_block else self._word, ((word_id, phrase),), texts.phrase_alone)

    async def words_held(self) -> Tuple[str, ...]:
        """A failure leaves the sheet with the phrases of its block, and is logged."""
        if not self._present:
            return ()
        try:
            standing = await self._sittings.standing(self._run, LESSON)
        except Exception as e:
            self._failed("read for its sheet", e)
            return ()
        return tuple(word for s in standing.sittings if s.performed_on == standing.today
                     for word in s.record.get("words") or ())

    async def sheet_sent(self, day: date, phrases: Phrases, today: date) -> str:
        """`day`: the day the sheet's phrases were added, `today` that of the words ledger. It changes at midnight and
        the course's day some hours later, so a lesson that runs past midnight is of either."""
        async def close(held: Phrases) -> str:
            standing = await self._sittings.standing(self._run, LESSON)
            if day not in (standing.today, today):
                return texts.SHEET_OF_ANOTHER_DAY
            if standing.open_now is None and standing.last is not None and standing.last.performed_on == standing.today:
                return texts.SHEET_CLOSED_ALREADY
            if standing.open_now is None and self._came_back is not None:
                return texts.CLOSE_STILL_OWED
            if standing.open_now is None:
                await self._fallback(standing)
            # A day may hold two lessons, and its sheet the phrases of both: each stays on the record it is on.
            known = {word for s in standing.sittings for word in s.record.get("words") or ()}
            await self._feed(tuple(p for p in held if p[0] not in known))
            if self._came_back is not None:
                return texts.CLOSE_STILL_OWED
            done = self._took(await self._sittings.close(self._run, LESSON, SHEET, {}))
            return self._closed(done, standing) + self._sheet_owes(done)

        return await self._beside(close, phrases, texts.sheet_alone)

    def _sheet_owes(self, done: SittingAnswer) -> str:
        """The phrase sheet closes with no word of the end, so its answer asks for what the lesson is still owed."""
        record = done.record.record
        if owes(LESSON_BOX, record):
            return texts.sheet_owes(not homework_set(record))
        return "" if homework_is_in(record) or record.get(HOMEWORK_PARAM) else texts.SHEET_HOMEWORK

    async def _word(self, phrases: Phrases) -> str:
        """Without a block nothing says that the word was taught, so it opens no lesson and joins none that is closed."""
        if (await self._sittings.standing(self._run, LESSON)).open_now is not None:
            await self._feed(phrases)
        return ""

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
        """A lesson nobody opened, on the line `open` would take; a meeting of the intake is never opened so."""
        if not standing.active:
            raise _Refused(f"the course is {standing.status} today")
        line = self._line(standing, "")
        if line == TRIAL_LINE:
            raise _Refused(texts.REASON_IN_INTAKE)
        return await self._new(standing, line, _FALLBACK)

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

