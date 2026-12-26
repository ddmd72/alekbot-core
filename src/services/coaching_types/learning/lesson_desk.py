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
| any, with `asked_once` | the question is marked on the last lesson's record; refused when there is none | on its record, before a close | on the record of the day's last lesson | as the state of the lesson |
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
- **The end is one call.** The close of a lesson of today, or the report that writes one whole, says why the line stopped,
  brings the last answers, and brings the homework as a message to the learner (`homework_message`), or their word that
  they want none. The first in a run that leaves some of it out is refused once with what it lacks and why; the next is
  taken as it comes, so no lesson hangs open. A one-time question that still waits (`ask_once.py`) is none of these: the state
  carries it into the next lesson, and `asked_once` with the close marks it. That it was asked is kept on the desk, so a turn run again is asked anew. The
  sheet of the same reply, sent after a close that came back, closes with that close's words. Homework is owed after every
  lesson with work of the learner's in it, whatever the line names, unless it is on the record or agreed to be none.
- **A homework message** is kept on the lesson once it is closed, written and not given (`KeptTexts`, §5.4.9), and only while
  it is the last lesson; code gives it and then puts it on the record. A failure to keep it says who gives it then. Without a
  task queue (`keep` None) the desk asks for nothing and says so of a message sent.
- A `homework_done` is about the last lesson whose homework has no answer yet (`homework_kept.answered_of`).
- One lesson is open at a time, and none is opened a second time by the same turn run again on another provider.
- A lesson is opened, closed and reported only in a run the learner is in, on their own turn. A call's review adds
  phrases of a call, which are no lesson's.
- Nothing here loses the phrase or the sheet it came with: a failure to keep the lesson is logged and said, and what was
  written stays.

The words and phrases of a lesson are merged in the write itself (`SittingInterface.feed`), so the lesson holds them
whoever closes it.

Public interface:
    LessonAnswer(text, failed)
    Keep                                    keeps a text for code to give
    LessonDesk(sittings, programme, learner_present, known=…, keep=None)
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
                                     WriteAnswer, missing_things, modality_refusals)
from ....domain.coaching_types.learning import lesson_texts as texts
from ....domain.coaching_types.learning.ask_once import marked, named, waiting
from ....domain.coaching_types.learning.boxes import LESSON, LESSON_BOX
from ....domain.coaching_types.learning.homework_kept import answered_of, answers
from ....domain.coaching_types.learning.homework_tonight import agreed_none
from ....domain.coaching_types.learning.lesson_ops import (CLOSE, HOMEWORK_PARAM, OPEN, RECORD, LessonCall, homework_set, names_none,
                                                           lesson_evidence, parse_lesson, wants_none)
from ....domain.coaching_types.learning.lesson_rule import LESSON_THINGS, SHEET, TUTOR, YES, beside, counts, is_word, worked, worked_unanswered
from ....domain.coaching_types.learning.scene_handed import scene_handed
from ....domain.coaching_types.learning.vocabulary import HOMEWORK_DONE
from ....utils.logger import logger

_CHAT, _INTAKE, _FALLBACK = "chat", "intake", "fallback"
SITTING_STEP, SPOKEN = "sitting", "spoken"
Line = Union[SittingLine, str]
Written = Tuple[str, ...]                       # the ids of the evidence a call wrote
Phrases = Tuple[Tuple[str, str], ...]           # (word id, the phrase as the learner saw it), in the order added
Known = Callable[[], Awaitable[Collection[str]]]    # the ids Learning vouches for in a lesson's plan
# Keeps a text on a closed sitting for code to give: (user, project, the sitting's key, the record field it fills, the text) ->
# whether the sitting took it (`KeptTexts.keep`).
Keep = Callable[[str, str, str, str, str], Awaitable[bool]]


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
                 known: Known = _none_known, keep: Optional[Keep] = None) -> None:
        self._sittings = sittings
        self._known = known
        self._keep = keep
        self._came_back: Optional[Mapping[str, Any]] = None     # what the close said that was asked for more
        self._answered = False                                  # this run wrote evidence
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
        self._answered = self._answered or kept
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
                text = await self._open(call, standing, written) + (texts.MESSAGE_AT_THE_END if call.message else "")
            elif call.action == RECORD:
                if evidence is None and call.plan is None and HOMEWORK_PARAM not in call.fields and not call.asked:
                    raise _Refused(texts.REASON_MESSAGE_AT_THE_END if call.message else texts.REASON_NO_EVIDENCE)
                planned, refused = await self._planned(call, standing)
                if HOMEWORK_PARAM in call.fields:
                    planned += await self._homework(call, standing)
                planned += texts.MESSAGE_AT_THE_END if call.message else ""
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
            held = standing.open_now
            fields = self._end_fields(call, held.record)
            await self._ask_once(call, fields, held, written)
            done = self._took(await self._sittings.close(self._run, LESSON, TUTOR, fields))
            self._came_back = None
            return self._closed(done, standing, written) + await self._message(call, done.record, standing)
        held_today = self._of(standing, standing.today, call.line)
        if held_today is not None:
            return await self._add(held_today, call, standing, written)
        if call.action == CLOSE:
            raise _Refused(texts.reason_none_open(_named(standing.last) if standing.last is not None else "",
                                                  call.line))
        return await self._report(call, standing, written)

    async def _add(self, held: SittingRecord, call: LessonCall, standing: SittingStanding, written: Written) -> str:
        """What a call adds to the closed lesson `held`: it is judged again, unless a homework message alone was sent."""
        fields = self._end_fields(call, held.record)
        said = "" if fields or written else texts.NOTHING_TO_ADD
        if fields or written:
            said = await self._again(held, fields, call.why or texts.REPORT_WHY, standing, written)
        kept = await self._message(call, held, standing)
        return kept.lstrip() if kept and said == texts.NOTHING_TO_ADD else said + kept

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
        if call.day == standing.today:
            await self._ask_once(call, fields, None, written)
        done = self._took(await self._sittings.report(
            self._run, LESSON, TUTOR, call.day, fields, call.why or texts.REPORT_WHY,
            _INTAKE if line == TRIAL_LINE else _CHAT, line, of_line=True))
        self._came_back = None
        return self._closed(done, standing, written) + await self._message(call, done.record, standing)

    # ------------------------------------------------------------------------- the end's duties

    @staticmethod
    def _end_fields(call: LessonCall, record: Mapping[str, Any]) -> Dict[str, Any]:
        """The record fields of a call that ends or completes a lesson. Homework on the record stays when the call says
        none: no more is meant, and the learner has what was set in the evening. A message that says none is on the record at
        once; one to the learner is put there when it is given, so nothing else fills the field before."""
        fields = dict(call.fields)
        if homework_set(record) and names_none(str(fields.get(HOMEWORK_PARAM) or "")):
            fields.pop(HOMEWORK_PARAM, None)
        if call.message and not record.get(HOMEWORK_PARAM):
            if wants_none(call.message):
                fields.setdefault(HOMEWORK_PARAM, call.message)
            else:
                fields.pop(HOMEWORK_PARAM, None)
        return fields

    async def _ask_once(self, call: LessonCall, fields: Mapping[str, Any], held: Optional[SittingRecord],
                        written: Written) -> None:
        """Refuse a close that leaves something of the end out, the first time in this run. Kept on the desk and nowhere
        else: a turn run again, on another provider too, is another writer, who has not been asked. `held`: the lesson
        open now; None for one reported whole. Without `keep` nothing gives a message, and the close is taken as it comes."""
        if self._keep is None or self._came_back is not None:
            return
        homework, reason, unanswered = await self._left_out(call, fields, held, written)
        if homework or reason or unanswered:
            self._came_back = fields
            raise _Refused(texts.close_owes(homework, reason, unanswered))

    async def _left_out(self, call: LessonCall, fields: Mapping[str, Any], held: Optional[SittingRecord],
                        written: Written) -> Tuple[bool, bool, Tuple[str, ...]]:
        view = await self._sittings.look(self._run, held) if held is not None else None
        record = {**(held.record if held is not None else {}), **fields}
        worked_on = (bool(written) or self._answered or view is not None and worked(view)
                     or held is not None and bool(worked_unanswered(held, ())))
        homework = worked_on and not call.message and not record.get(HOMEWORK_PARAM) and not self._agreed_none()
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
        return homework, reason, unanswered

    def _agreed_none(self) -> bool:
        return agreed_none(self._programme.facts)

    async def _message(self, call: LessonCall, record: SittingRecord, standing: SittingStanding) -> str:
        """What became of the homework message sent with the end of the lesson `record`, which is closed by now ("": none
        was sent). A failure costs the message alone, and says who gives it then."""
        if not call.message or wants_none(call.message):
            return ""
        if any(s.envelope.id != record.envelope.id and not s.by_code_alone and (
                s is standing.open_now or (s.performed_on, s.opened_at) > (record.performed_on, record.opened_at))
               for s in standing.sittings):
            return texts.MESSAGE_LESSON_OVER
        if record.record.get(HOMEWORK_PARAM):
            return texts.MESSAGE_NOT_TAKEN
        try:
            if self._keep is not None:
                taken = await self._keep(self._run.user_id, self._run.slug, record.envelope.id, HOMEWORK_PARAM, call.message)
                return texts.MESSAGE_KEPT if taken else texts.MESSAGE_NOT_TAKEN
        except Exception as e:
            self._failed("given its homework message", e)
        return self._message_lost()

    def _message_lost(self) -> str:
        return texts.MESSAGE_NOT_KEPT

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
            if self._came_back is not None:     # the close before it, asked for more: the sheet does not say another end
                done = self._took(await self._sittings.close(self._run, LESSON, TUTOR, self._came_back))
                self._came_back = None
                return self._closed(done, standing) + texts.CLOSED_AS_SAID
            done = self._took(await self._sittings.close(self._run, LESSON, SHEET, {}))
            return self._closed(done, standing) + self._sheet_owes(done)

        return await self._beside(close, phrases, texts.sheet_alone)

    def _sheet_owes(self, done: SittingAnswer) -> str:
        """The sheet closes with no word of homework, so its answer asks for it."""
        if done.record.record.get(HOMEWORK_PARAM):
            return ""
        if self._keep is None:
            return texts.SHEET_HOMEWORK
        return texts.SHEET_OWES_HOMEWORK if not self._agreed_none() else ""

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

