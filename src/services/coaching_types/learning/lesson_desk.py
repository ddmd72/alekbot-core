"""The lesson's desk (COACHING_PLATFORM_RFC §5.6.2): what `learner_record` does to a course's lesson in one run. The op
`lesson` opens it, records what the learner did, closes it and reports one told of later; a phrase added for a lesson
and tonight's phrase sheet keep it too, so an evening whose tutor forgot to open one is still on record.

**What each call does, by where the evening stands** (the line's outcome and the pointer's move are
the kernel's, `line_rule.py` and `sittings.py`, over what `lesson_rule.py` declares):

| Call | No lesson today | Open today | Closed today | Course paused or stopped |
|---|---|---|---|---|
| any, with `evidence` | written | written; a `record` or a `close` that names another line than the open one is refused after it | written | written |
| `open`, no line named | opens the next line, with the plan sent, and names its parts by their ids; the trial during the intake; refused without a plan | says it is open; a plan sent becomes its plan when it had none | opens another | refused: end the pause first |
| `open`, a line named | opens it, when the plan in force holds it | the same line: says it is open; another: refused, naming the open one | as with none | refused |
| `record` | kept, for the lesson opened or reported later that day: says to open or report it | counts for it; names what is neither on its line nor in its plan; a plan sent changes the lesson's | judged again with it | kept, on no lesson |
| `record`, with `homework` | refused: names the last lesson | on its record at once; a close that names homework too writes the same field, and one that says none leaves what is there | on the record of the day's last lesson | as the state of the lesson |
| `close` | refused: names `report`, and the last lesson | closed by the tutor | judged again with what is given | as the state of the lesson |
| `report`, today | written whole, closed | closed by the tutor | judged again with what is given | written whole |
| `report`, a line named | that line's lesson of the day, as the rows here say; when the day had none of it, written whole beside what the day had | the open one's: closed by the tutor; another: as with none, and says which lesson is still open | as with none | as with none |
| `report`, a day before | that day's lesson (of the line named) judged again with what is given, or, when it had none, written whole; asks for the line once a later lesson or a new plan may have moved the course | the same | the same | the same |
| a phrase added for a lesson | opens one (`fallback`) on the line `open` would take, the phrase on it | the phrase goes on it | the phrase goes on it, judged again | the phrase is kept, on no lesson, unless one was held today |
| a word added with no block | the word is kept, on no lesson | the word goes on it: one that mends a mistake carries no block | as with none | as with none |
| the sheet of a lesson of today | as a phrase, then closed by the sheet | closed by the sheet, which says the line was run | changes nothing | changes nothing |
| the sheet of an earlier lesson | changes nothing | changes nothing | changes nothing | changes nothing |

A lesson left open since an earlier day is no state of the evening: the kernel closes it by that day's end when a run
starts, and again before anything opens.

**The lesson's plan** (`lesson_plan`) is the kernel's to check and keep (`sitting_plan.py`), and the summary's to show. The
desk hands it on, with the ids Learning vouches for (`known`: the learner's words, and what the packs teach), which are
read only when a plan was sent. A lesson that code opened, by a phrase or a sheet, has none until the tutor sends one, and
one reported whole or held in a call has none at all: a plan sent there is said not to be kept, and nothing else of the
call waits for it. One sent with a close is put on the lesson first; refused, it is said so and the lesson closes; kept
while the close itself is refused or fails, both are said.

**What always holds.**
- The evidence of a call is written first and whatever becomes of the rest, and the answer says so first: a refusal
  never asks for an answer the learner gave. An item refused is refused alone.
- A lesson is closed on the word of a call about its own line, never of one that names another.
- An answer to a thing that neither the lesson's line nor its plan names is said to be beside it, with the line that
  names it; an id is the plan's own when it differs by its case alone.
- A close of today's lesson hands over the scene that now waits with Lelik (`scene_handed.py`), once for each scene.
- What the summary shows under the next message, the plan, what the line still lacks, the days it was begun on, is not
  repeated in an answer; a close names what is lacking, since that is why the line stays.
- One lesson is open at a time, and none is opened a second time by the same turn run again on another provider.
- A lesson is opened, closed and reported only in a run the learner is in, on their own turn. A call's review adds
  phrases of a call, which are no lesson's.
- Nothing here loses the phrase or the sheet it came with: a failure to keep the lesson is logged and said, and what was
  written stays.

The words and phrases of a lesson are merged in the write itself (`SittingInterface.feed`), so the lesson holds them
whoever closes it.

Public interface:
    LessonAnswer(text, failed)
    LessonDesk(sittings, programme, learner_present, known=…)
        .op(args) -> LessonAnswer               the op `lesson`; never raises
        .phrase_added(word_id, phrase, of_block=True) -> str   what the answer of the add says of the lesson; never raises
        .words_held() -> tuple[str, ...]        the words on the record of today's lessons, for their sheet; never raises
        .sheet_sent(day, phrases, today) -> str what the sheet's answer says of the lesson; never raises
"""
from dataclasses import dataclass, replace
from datetime import date
from typing import Any, Awaitable, Callable, Collection, Mapping, Optional, Tuple, Union

from ....domain.coaching.api import (NEXT_LINE_FIELD, RAN_FIELD, TRIAL_LINE, BoundProgramme, Outcome, SittingAnswer,
                                     SittingInterface, SittingLine, SittingRecord, SittingStanding, SittingView,
                                     WriteAnswer, missing_things, modality_refusals)
from ....domain.coaching_types.learning import lesson_texts as texts
from ....domain.coaching_types.learning.boxes import LESSON, LESSON_BOX
from ....domain.coaching_types.learning.lesson_ops import (CLOSE, HOMEWORK_PARAM, OPEN, RECORD, LessonCall, homework_set, names_none,
                                                           lesson_evidence, parse_lesson)
from ....domain.coaching_types.learning.lesson_rule import LESSON_THINGS, SHEET, TUTOR, beside, counts
from ....domain.coaching_types.learning.scene_handed import scene_handed
from ....utils.logger import logger

_CHAT, _INTAKE, _FALLBACK = "chat", "intake", "fallback"
SITTING_STEP, SPOKEN = "sitting", "spoken"
Line = Union[SittingLine, str]
Written = Tuple[str, ...]                       # the ids of the evidence a call wrote
Phrases = Tuple[Tuple[str, str], ...]           # (word id, the phrase as the learner saw it), in the order added
Known = Callable[[], Awaitable[Collection[str]]]    # the ids Learning vouches for in a lesson's plan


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
                 known: Known = _none_known) -> None:
        self._sittings = sittings
        self._known = known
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
            if call.action == OPEN:
                text = await self._open(call, standing, written)
            elif call.action == RECORD:
                if evidence is None and call.plan is None and HOMEWORK_PARAM not in call.fields:
                    raise _Refused(texts.REASON_NO_EVIDENCE)
                planned, refused = await self._planned(call, standing)
                if HOMEWORK_PARAM in call.fields:
                    planned += await self._homework(call, standing)
                if evidence is None or evidence.failed and not kept:
                    # A spoken answer is not sent again, so nothing failed.
                    failed = refused or (evidence is not None and evidence.refused > spoken)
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
        return LessonAnswer(texts.answer(said, text))

    async def _evidence(self, args: Mapping[str, Any], standing: Optional[SittingStanding]) -> Optional[WriteAnswer]:
        """The call's evidence, written as the coaching tool writes it; None when it has none."""
        items = self._items(args, standing)
        return await self._write({"step": SITTING_STEP, "records": list(items)}) if items else None

    @staticmethod
    def _items(args: Mapping[str, Any], standing: Optional[SittingStanding]) -> Tuple[Any, ...]:
        before, known = None, []
        if standing is not None:
            earlier = [s for s in standing.sittings if s.performed_on < standing.today]
            set_by = [s for s in earlier if homework_set(s.record)]
            before = next((s.envelope.id for s in reversed(set_by or earlier)), None)
            known = [i for line in standing.outline for i in LESSON_THINGS.ids(line)]
        return lesson_evidence(args, before, known)

    async def _open(self, call: LessonCall, standing: SittingStanding, written: Written) -> str:
        held = self._opened_by_this_turn(standing, call.line) or standing.open_now
        if held is not None and call.line in ("", _name(held.line)):
            return await self._open_already(held, call, written, standing)
        line = self._line(standing, call.line)
        if held is not None:
            raise _Refused(texts.reason_other_open(_name(held.line), _name(line)))
        if not standing.active:
            raise _Refused(texts.reason_not_active(standing.status))
        return await self._opened(await self._new(standing, line, plan=call.plan), False, written, standing)

    async def _open_already(self, held: SittingRecord, call: LessonCall, written: Written,
                            standing: SittingStanding) -> str:
        """An opening of the lesson that is open: it opens nothing, and gives the lesson a plan when it has none."""
        plan = ""
        if held is standing.open_now and call.plan is not None:
            record = await self._new(standing, held.line, plan=call.plan)
            plan = texts.PLAN_STAYS if held.plan is not None else self._plan_now(record, held)
            held = record
        elif held is standing.open_now and held.plan is None:
            plan = texts.NO_PLAN_YET
        return await self._opened(held, True, written, standing) + plan

    async def _planned(self, call: LessonCall, standing: SittingStanding) -> Tuple[str, bool]:
        """What became of the plan sent with a call about today's lesson ("": none was sent), and whether it was refused."""
        held = standing.open_now
        if call.plan is None:
            return "", False
        if held is None or call.line not in ("", _name(held.line)):
            return texts.PLAN_NEEDS_OPEN, True
        done = await self._sittings.change_plan(self._run, LESSON, call.plan, await self._known())
        return (texts.plan_refused(done), True) if isinstance(done, str) else (self._plan_now(done.record, held), False)

    async def _homework(self, call: LessonCall, standing: SittingStanding) -> str:
        """The homework of a `record`, put on the lesson it was set in: today's open one, else the day's last. The close
        writes the same field, so homework is on a lesson once."""
        homework = {HOMEWORK_PARAM: call.fields[HOMEWORK_PARAM]}
        kept = texts.NO_HOMEWORK_KEPT if names_none(str(homework[HOMEWORK_PARAM])) else texts.HOMEWORK_KEPT
        if standing.open_now is not None:
            self._took(await self._sittings.feed(self._run, LESSON, lambda held: homework))
            return kept
        held = self._of(standing, standing.today, call.line)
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
                   plan: Optional[Mapping[str, Any]] = None) -> SittingRecord:
        opened = await self._sittings.open(
            self._run, LESSON, origin or (_INTAKE if line == TRIAL_LINE else _CHAT), line, standing.today, plan,
            await self._known() if plan is not None else ())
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
            fields = dict(call.fields)
            if homework_set(standing.open_now.record) and names_none(str(fields.get(HOMEWORK_PARAM) or "")):
                fields.pop(HOMEWORK_PARAM, None)            # none more: the learner has what was set in the evening
            done = self._took(await self._sittings.close(self._run, LESSON, TUTOR, fields))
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
        if RAN_FIELD not in call.fields:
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
            spoken=self._run.modality.value == SPOKEN, pointer=after + self._scene(done, standing, amended)) + self._beside_line(
                record, view, written, standing)

    def _scene(self, done: SittingAnswer, standing: SittingStanding, amended: bool) -> str:
        """The scene that waits with Lelik now. The lesson is closed already, so a failure costs these words alone."""
        now = done.pointer or standing.pointer
        if now is None or done.view is None:
            return ""
        try:
            return scene_handed(self._programme.facts, standing, done.record, done.view.line_fields, now.line, amended)
        except Exception as e:
            self._failed("told of the scene that waits", e)
            return ""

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
            if standing.open_now is None:
                await self._fallback(standing)
            # A day may hold two lessons, and its sheet the phrases of both: each stays on the record it is on.
            known = {word for s in standing.sittings for word in s.record.get("words") or ()}
            await self._feed(tuple(p for p in held if p[0] not in known))
            done = self._took(await self._sittings.close(self._run, LESSON, SHEET, {}))
            return self._closed(done, standing) + ("" if done.record.record.get(HOMEWORK_PARAM) else texts.SHEET_HOMEWORK)

        return await self._beside(close, phrases, texts.sheet_alone)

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

