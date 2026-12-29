"""What only a language course has to say of how it goes: its sections among the kernel's strands of a chat's summary
(COACHING_PLATFORM_RFC §5.3.4, §5.6.1; the course, the last lessons, the learner's dates and wishes are the kernel's).
Pure.

Under each message the tutor decides how much of today goes to words that wait, which form is due a check, and which kind
of work was left long ago. Each section gives the number, which way it moves and what is stuck, as facts, never as an
instruction, and names the page that holds more.

| Section | What it says |
|---|---|
| `words` | how many are due, how many some days ago, how many are new, what was answered today; the ones that keep failing; the longest due by name (`word_lists.words_going`) |
| `forms` | the checks set for a form that have come due, and all of the nearest day to come |
| `kinds_of_work` | the last day each skill was worked at, and those of `ASKED_SKILLS` left out for long |
| `homework` | of the lessons without a call of their own: what came of the homework set last, or that nothing is recorded of it yet; or that it was written at a close and is not given, or not surely (`homework_kept.py`); with a lesson open, in which the last lessons are not shown, only the second, with the homework's words |
| `on_hold` | the phrases on hold (`item_clock.py`): put right in a talk, and not said right in a call since. Whoever writes a call's sheet can let one be needed there |
| `call_sheet` | of the sheet of the open lesson's call what it is for and what it looks for, or that there is none yet; with none open the same of the sheet that waits (`lesson_sheet.sheet_waiting`), and which of those things have nothing on record since that day. Whole it stands where nothing is cut (`whole_call_sheet`): whoever is in the talk wrote it, and it is as long as the rest of the summary |
| `lesson_forms` | with a lesson open, a check due on a form of its line, or on one its plan works on beside it; and of those held in part the corner not seen (`brick_label.py`), so that a task can call for it |
| `lesson` | with a lesson open, how the words its plan works on were answered today; the words added in it, and those answered today |

How a word was answered stands in `words.md` and never in the evidence, so the kernel says nothing of the words of a
lesson's plan (`NamedThings.own_ledger`), and this section does.

`voice_tutor` is no section: the line that says whether the voice tutor is bound to the project takes its parts from here
(`learner_record_texts.tutor_binding_line`). It stands under every message, so it holds facts alone, each only while it
is true: how the call of the lesson held last stands while the lesson owes it (`lesson_sheet.HeldCall`, which whoever reads
the learner's inbox and code's marks tells), and that of the open lesson once it was rung for; the last call reviewed, or that
none was, with the number of lessons held (left out in a course older than the look-back, whose first ones are not read);
and the day of the nearest situation. A call of no lesson that
was made and not reviewed leaves no record, so it says "reviewed"; one whose review failed leaves code's mark, and is named
as sent and not read, once. Before the first lesson is closed it says nothing but how the open one's call stands.

`Tasks` stands beside the plan of the open lesson: the pack's own words of each can-do and check task that a part not yet
finished names, once each. The plan carries bare ids, and an answer is judged by what the task asks. The words are those
of the pack the process holds, so no read is added.

**What is not here, because no record holds it**: the time the learner agreed to give the words a day, so a number of
words has no norm beside it (`_load` is where minutes go once it is recorded). A skill's last day before the evidence window is not read: the
skill is named as absent. A skill the course leaves for later (`LATER_SKILLS`) never is: nobody asks for it, so the line
would stand for ever and push to what cannot be done; the day's message names no skill as absent either.

**Each falls alone.** What a section needs and could not be read is said to be not computed, there and nowhere else
(`PageExtra.unread`). With no word kept there is nothing to say of the words, so the section is not there.

Public interface:
    READS                                                   what these read beside the facts, each with its window
    WORKED                                                  the kinds of evidence among them
    last_call(facts, evidence) -> Optional[EvidenceRecord]  the newest evidence of the call reviewed last
    call_reviewed(facts) -> str                             its day, or that there was none; "" when that was not read
    voice_tutor(facts, calls=()) -> Tuple[str, ...]         what the summary's line on the voice tutor says beside the binding;
                                                            `calls`: those whose review has not brought them in
    owing_lesson(facts) -> Optional[SittingRecord]          the lesson held last, while it owes its call
    beside_line(facts, line) -> str                         what a plan line that waits for a call alone says of it; "" for none
    waiting_homework(facts) -> Optional[SittingRecord]      the lesson whose homework has nothing recorded of it
    homework_words(lesson) -> str                           the homework it set, quoted, cut at a word
    words, forms, kinds_of_work, homework, on_hold_words, call_sheet, whole_call_sheet, lesson_forms, lesson(facts) -> str       a section's text, "" for none
    Tasks(things)(facts) -> str                                       the same
"""
from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any, Callable, Dict, Final, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from ...code_signal import cut_at_word, signal_value
from ...coaching.api import (RECENT_DAYS, EvidenceRecord, Facts, KeptState, PageExtra, PageRead, PageSource, PartStands,
                              SittingLine, SittingRecord, ValueRecord, owes_alone)
from .boxes import LESSON_BOX
from .brick_label import CORNER
from .call_evidence import before_review
from .call_unread import unread_calls
from .card_facts import away, held, times, undecided, whole
from .homework_kept import answers, goes_by_itself, has_homework, kept_homework, owes_its_call, sets_homework
from .item_clock import on_hold
from .learning_signal_finders import known_words
from .lesson_call import LESSON_CALL_KEEP
from .lesson_ops import homework_set
from .lesson_rule import CALL_FIELD, IN_PART, LESSON_THINGS, SHEET_FIELD, CourseThings, is_word, item_labels
from .lesson_sheet import GIVES, LOOK_FOR, CallStands, HeldCall, Sheet, Waiting, call_of, left_open, sheet_of, sheet_text, sheet_waiting
from .line_state import LINE_READS
from .pages import ITEMS_FOLDER, NO_CORNER, WORDS_LEDGER, WORDS_PAGE
from .practice import LESSON, last_lessons
from .vocabulary import (ASKED_SKILLS, CALL_PACE, CALL_RESULT, CALL_TASK, CALL_UNREAD, CAN_DO_ATTEMPT, CHECK_TASK, ERROR, HOMEWORK_DONE, ITEM_LABEL, NOT_FOLLOWED,
                         SAMPLE, SKILLS, TASK_STEP, VERDICT)
from .word_leech import RECENT_WINDOW, LeechReason
from .word_lists import Failing, WordsGoing, word_records, words_going
from .word_schedule import DueWord

EVIDENCE_DAYS: Final[int] = RECENT_DAYS     # the kernel's window for the answers: one read serves both
WORKED: Final[Tuple[str, ...]] = (VERDICT, CAN_DO_ATTEMPT, TASK_STEP, CHECK_TASK, ERROR, SAMPLE, NOT_FOLLOWED)


def _labels_of(line: Mapping[str, Any]) -> Tuple[str, ...]:
    """The keys of the labels of a line's items, in every skill (`vocabulary.yaml`)."""
    return tuple(key for item in line.get("items") or () for key in item_labels(item))


def _labels_of_plan(touched: Tuple[str, ...]) -> Tuple[str, ...]:
    """The same of what the plan of the open lesson works on. Its can-dos and words have no such label, and are read as
    little: a key that is not there costs nothing."""
    return tuple(key for thing in touched if not is_word(thing) for key in item_labels(thing))


READS: Final[Tuple[PageRead, ...]] = (
    PageRead(PageSource.LEDGER, WORDS_LEDGER), PageRead(PageSource.DUE_VALUES, ITEM_LABEL, line_keys=_labels_of,
                                                             plan_keys=_labels_of_plan),
    *LINE_READS,
    *(PageRead(PageSource.EVIDENCE, kind, days=EVIDENCE_DAYS) for kind in (*WORKED, CALL_UNREAD, HOMEWORK_DONE)))

TASK_CAP: Final[int] = 400                  # of a task's words: longer than any of a pack
_WORD_CAP: Final[int] = 60                  # characters of one quoted word
_CORNER_CAP: Final[int] = 100               # and of a corner not seen
_HOMEWORK_CAP: Final[int] = 200             # of the homework's, in an open lesson
_KEPT_CAP: Final[int] = 900                 # of a homework message not given yet: whole, since it is still to be given
_BY_ITSELF: Final[str] = (
    "written, not given yet: code posts it as a message of its own once they have been quiet for a few minutes, so say "
    "nothing of it; give it yourself only if they ask for it now, and record it in that same reply, or they get it twice")
_BY_DAY: Final[str] = (
    "written, not given yet: code posts it as a message of its own in the hours of the daily message, so say nothing of it; "
    "give it yourself only if they ask for it now, and record it in that same reply, or they get it twice")
_NOT_GIVEN: Final[str] = (
    "written, never given: it does not go out by itself any more, and they do not know of it. In a talk with them, give it "
    "if it still fits, in your own words, and then report that lesson, by its day and its line, with homework")
_NOT_SURE: Final[str] = (
    "written, and nobody knows whether they have it: the post broke off. Do not speak as if it was set. In a talk with "
    "them, ask whether it arrived, or give it anew, and then report that lesson, by its day and its line, with homework")
# What came of it, where the stored word alone would not say it: "not, recorded on" reads as not recorded.
_CAME: Final[Mapping[str, str]] = {"not": "not done", "": "how it went was not said"}
_DUE_NAMED, _FAILING_NAMED, _CHECKS_NAMED = 10, 5, 8
_PAGE: Final[str] = " → client/"
_NOT_READ: Final[str] = "not computed"
_NO_CALL: Final[str] = "no call reviewed yet"
_SHEET_CAP: Final[int] = 4000               # past the longest part of a sheet (`lesson_sheet.py`): none is cut here
_WHOLE_SHEET: Final[str] = "the whole sheet stands in client/now.md"
# How a lesson's call stands (`lesson_sheet.CallStands`); an open lesson's is spoken of only once it was rung for.
_NOT_RUNG: Final[str] = "nobody has rung for it yet, and the lesson counts once it is held, sent and read"
_UNSENT: Final[str] = ("held on {on} and not sent: it lies with them until {until}; one press sends it, and once it is read the "
                       "lesson counts")
_SENT: Final[str] = "held on {on}, sent, and being read now: nothing is needed of them, and what was heard in it is not known yet"
_UNREAD: Final[str] = ("held on {on} and sent, but reading it failed: code tries again by itself until {until}, and nothing is "
                       "needed of them")
_GIVEN_UP: Final[str] = ("held on {on} and sent, but it could not be read, and nothing tries again by itself: when they send it "
                         "once more, new tries begin")
_NOT_UP: Final[str] = ("held on {on}, sent and read, but what it was for did not come up in it: the lesson counts once a call in which "
                       "it does is held, sent and read")
_READ: Final[str] = ("held on {on}, sent and read, but the lesson was not judged by it: it counts once another call of it is held, sent "
                     "and read")
_STANDS: Final[Mapping[CallStands, str]] = {CallStands.UNSENT: _UNSENT, CallStands.SENT: _SENT, CallStands.UNREAD: _UNREAD,
                                            CallStands.GIVEN_UP: _GIVEN_UP, CallStands.NOT_UP: _NOT_UP, CallStands.READ: _READ}
_MORE_LACKS: Final[str] = (", but the call alone does not make it count: its line was not run to its end or still lacks an answer")
_DROPPED: Final[str] = (". One they held and did not send within its week is dropped and leaves no trace, so take their word "
                        "for it if they say so")
_NO_TRACE: Final[str] = ("owed still, and nothing of the last two weeks shows a call of it: the lesson counts once they ring, send the "
                         "call, and it is read")
_PLAYS: Final[str] = "what Lelik plays from, until you send another; the learner does not see it"
_PLAYS_DEBT: Final[str] = ("a call still owed: what Lelik plays from now that no later lesson's waits, but for the final task of a unit "
                           "whose lines are run; the learner does not see it")
_PLAYS_NOW: Final[str] = "rung now, Lelik plays the sheet of the lesson of {day}{how}: {gives}"
_LINE_WAITS: Final[str] = ("all of it is answered, and it stays only because the call of the lesson of {day} is owed: Lelik plays that "
                           "once the last lesson's own is in")
_LINE_WAITS_NOW: Final[str] = "all of it is answered, and it stays only because the call of the lesson of {day} is owed"


def _day(day: date) -> str:
    return f"{day.strftime('%a')} {day.isoformat()}"


def _some(shown: Sequence[str], cap: int) -> str:
    """The first `cap` of them, and how many more there are."""
    more = [f"{len(shown) - cap} more"] if len(shown) > cap else []
    return " · ".join([*shown[:cap], *more])


def _block(title: str, parts: Iterable[str], *lines: str, page: str = "") -> str:
    held = [p for p in parts if p]
    below = [f"  {line}" for line in lines if line]
    if not held and not below:
        return ""
    return "\n".join([" · ".join([f"{title}{_PAGE}{page}" if page else title, *held]), *below])


def _extra(facts: Facts, *names: str) -> Optional[PageExtra]:
    """What was read beside the facts; None when one of `names`, which the caller needs, was not."""
    extra = facts.standing.extra if facts.standing is not None else None
    return extra if extra is not None and not set(names) & set(extra.unread) else None


# ----------------------------------------------------------------------------- the words


def _going(facts: Facts) -> Optional[WordsGoing]:
    """How the words go; None when the words were not read."""
    extra = _extra(facts, WORDS_LEDGER)
    if extra is None:
        return None
    return words_going(word_records(extra.ledgers.get(WORDS_LEDGER, ())), facts.day)


def _word(word: DueWord) -> str:
    return f"{word.record_id} {signal_value(word.word, _WORD_CAP)}"


def _load(due: int) -> str:
    """How much waits today. The one place where minutes, and the time the learner agreed to give the words a day, are
    said beside the number once that time is recorded."""
    return f"{due} due today"


def _answered_words(going: WordsGoing) -> str:
    count = len(going.passed) + len(going.missed)
    if not count:
        return "answered today: none"
    missed = f"; missed: {', '.join(_word(w) for w in going.missed)}" if going.missed else ""
    return f"answered today: {count}, {len(going.passed)} right{missed}"


def _missed(failing: Failing) -> str:
    """The misses its rule counted, and over what (`word_leech.LeechReason`)."""
    fails, latest = failing.finding.fails, min(RECENT_WINDOW, len(failing.word.clock.history))
    over = {LeechReason.FAILS_AFTER_PASS: "times since it was first recalled", LeechReason.RECENT_FAILS: f"of the last {latest}",
            LeechReason.FAILED_AGAIN: "times since the last measure"}[failing.finding.reason]
    return f"{_word(failing.word)}, missed {fails} {over}"


def words(facts: Facts) -> str:
    going = _going(facts)
    if going is None:
        due = facts.type_facts.typed.get("words_due")
        return _block("WORDS", [f"due today: {_NOT_READ}" if due is None else _load(int(due))], page=WORDS_PAGE)
    if not going.kept:
        return ""
    before = f"{going.before} on {_day(going.before_on)}" if going.before is not None and going.before_on else ""
    failing = [_missed(f) for f in going.failing]
    return _block(
        "WORDS", [_load(len(going.due)), before, f"new in two weeks: {len(going.new)}", _answered_words(going)],
        f"keep failing, {len(failing)}: {_some(failing, _FAILING_NAMED)}" if failing else "",
        f"longest due first: {_some([_word(w) for w in going.due], _DUE_NAMED)}" if going.due else "", page=WORDS_PAGE)


# ----------------------------------------------------------------------------- the forms, and the kinds of work


def _checks(facts: Facts) -> Optional[Tuple[List[ValueRecord], List[ValueRecord]]]:
    """The checks set for a form, however long ago: those due by today and those to come, the earliest first; None when
    not read. With a lesson open these are its line's, all of them; else beyond the read's limit the later ones are left
    out."""
    extra = _extra(facts, ITEM_LABEL)
    if extra is None:
        return None
    held = [v for v in extra.values.get(ITEM_LABEL, ())
            if isinstance(v.fields.get("next_check"), date) and not v.fields.get("excused")]
    held.sort(key=lambda v: (v.fields["next_check"], v.key or ""))
    return ([v for v in held if v.fields["next_check"] <= facts.day],
            [v for v in held if v.fields["next_check"] > facts.day])


def _check(value: ValueRecord, word: str) -> str:
    item, _, skill = (value.key or "").partition(":")
    name, label = f"{item} ({skill})" if skill else item, value.fields.get("value")
    return " ".join(p for p in (name, f"{label}," if label else "", word,
                                _day(value.fields["next_check"])) if p)


def forms(facts: Facts) -> str:
    """The checks due by today and, of those to come, every one of the nearest day; when the read ended inside that day,
    their number is said as the least there are."""
    checks = _checks(facts)
    if checks is None:
        return _block("FORMS", [f"checks: {_NOT_READ}"]) if facts.standing is not None else ""
    due, ahead = checks
    if not due and not ahead:
        return ""
    extra = _extra(facts, ITEM_LABEL)
    cut = extra is not None and ITEM_LABEL in extra.cut
    count = f"{len(due)}{' or more' if not ahead and cut else ''}"
    shown = f"checks due, {count}: {_some([_check(v, 'since') for v in due], _CHECKS_NAMED)}" if due else "no check due"
    nearest = [_check(v, "on") for v in ahead if v.fields["next_check"] == ahead[0].fields["next_check"]]
    least = f", {len(nearest)} or more" if cut and len(nearest) == len(ahead) else ""
    title = f"next check{'s' if len(nearest) > 1 or least else ''}{least}"
    following = f"{title}: {_some(nearest, _CHECKS_NAMED)}" if nearest else ""
    return _block("FORMS", [shown, following], page=ITEMS_FOLDER)


def last_call(facts: Facts, evidence: Iterable[EvidenceRecord]) -> Optional[EvidenceRecord]:
    """The newest evidence of the call reviewed last: only a review quotes a file, so the file is the call. A call need
    not leave a sample of speech, so its `call_result` alone does not tell. A call that is not read yet (`call_unread.py`) is
    none, whatever a try that failed left of it; nor does what a reading of the call wrote before its review
    (`call_evidence.before_review`)."""
    unread = {c.file for c in unread_calls(facts)}
    own = (facts.latest_evidence.get(kind) for kind in (CALL_RESULT, CALL_TASK, CALL_PACE))
    return max((e for e in (*own, *evidence) if e is not None and e.source.file and e.source.file not in unread
                and not before_review(e)), key=lambda e: e.envelope.at, default=None)


def call_reviewed(facts: Facts) -> str:
    extra = _extra(facts, *WORKED)
    if extra is None:
        return ""
    call = last_call(facts, (e for kind in WORKED for e in extra.evidence.get(kind, ())))
    return f"last call reviewed {_day(call.envelope.on)}" if call is not None else _NO_CALL


def _last_held(facts: Facts) -> Optional[SittingRecord]:
    """The lesson closed last that somebody held."""
    return next((s for s in last_lessons(facts, len(facts.recent_sittings)) if not s.by_code_alone), None)


def owing_lesson(facts: Facts) -> Optional[SittingRecord]:
    lesson = _last_held(facts)
    return lesson if lesson is not None and owes_its_call(lesson) else None


def _waits(facts: Facts, calls: Sequence[HeldCall] = ()) -> Optional[Waiting]:
    """The sheet a call now plays, over the lessons a chat reads, which go as far back as the call's own read."""
    points = facts.standing.points if facts.standing is not None else None
    lessons = [s for s in (points.sittings if points is not None else facts.recent_sittings) if s.box == LESSON]
    return sheet_waiting(lessons, calls, points.plans if points is not None else ())


def _of_key(facts: Facts, key: str) -> Optional[SittingRecord]:
    points = facts.standing.points if facts.standing is not None else None
    return next((s for s in (*(points.sittings if points is not None else ()), *facts.recent_sittings) if s.envelope.id == key), None)


def _sheet_lesson(facts: Facts) -> Optional[SittingRecord]:
    """The lesson whose sheet the summary shows: the open one's; then the one held last while it owes its call and has no sheet,
    since the coach owes it one; else the one whose sheet waits."""
    now, last = facts.standing.open_sitting if facts.standing is not None else None, _last_held(facts)
    if now is not None:
        return now
    if last is not None and owes_its_call(last) and sheet_of(last.record.get(SHEET_FIELD)) is None:
        return last
    waits = _waits(facts)
    return _of_key(facts, waits.opened.lesson) if waits is not None else last


def _rung_now(facts: Facts, calls: Sequence[HeldCall]) -> str:
    """What a call now plays, when that is another sheet than the one the summary shows: the sections know nothing of the calls."""
    waits, shown = _waits(facts, calls), _sheet_lesson(facts)
    if waits is None or shown is not None and shown.envelope.id == waits.opened.lesson or (
            (waits.late or not waits.of_lesson) and (facts.standing is None or facts.standing.line is None)):
        return ""                               # with no line left the final task of the unit comes before these
    lesson = _of_key(facts, waits.opened.lesson)
    day = _day(lesson.performed_on) if lesson is not None else waits.opened.lesson
    return _PLAYS_NOW.format(day=day, gives=signal_value(waits.opened.sheet.call_gives, _SHEET_CAP),
                             how="" if waits.of_lesson else ", once more, as practice")


def _call_stands(lesson: SittingRecord, call: Optional[HeldCall], today: date) -> str:
    since = today - lesson.performed_on
    more = "" if lesson.closed_at is None or owes_alone(LESSON_BOX, lesson) else _MORE_LACKS
    if call is not None:
        said = _STANDS[call.stands].format(on=_day(call.on), until=_day(call.until) if call.until is not None else "") + more
    elif since > timedelta(days=RECENT_DAYS):
        said = _NO_TRACE + more
    else:
        said = _NOT_RUNG + more + (_DROPPED if since >= LESSON_CALL_KEEP else "")
    return f"the call of the lesson of {_day(lesson.performed_on)}: {said}"


def _calls_stand(facts: Facts, calls: Sequence[HeldCall]) -> Tuple[Tuple[str, ...], Set[date]]:
    """How the calls stand that the lesson held last, the open one and the one whose debt is played owe, and the days of those
    named as not read."""
    now, last = facts.standing.open_sitting if facts.standing is not None else None, owing_lesson(facts)
    waits = _waits(facts, calls)
    debt = _of_key(facts, waits.opened.lesson) if waits is not None and waits.late else None
    rung = [(s, call_of(calls, s.envelope.id)) for s in (last, now, debt) if s is not None and owes_its_call(s)]
    shown = [(s, call) for s, call in rung if s is not now or call is not None]
    return tuple(_call_stands(s, call, facts.day) for s, call in shown), {
        call.on for _, call in shown if call is not None and call.stands in (CallStands.UNREAD, CallStands.GIVEN_UP)}


def voice_tutor(facts: Facts, calls: Sequence[HeldCall] = ()) -> Tuple[str, ...]:
    stand, named = _calls_stand(facts, calls)
    points = facts.standing.points if facts.standing is not None else None
    lessons = sum(1 for s in held(points.sittings if points is not None else facts.recent_sittings) if s.closed_at is not None)
    if facts.last_sitting_on is None or not lessons and whole(facts):
        return stand
    call = call_reviewed(facts)
    if call == _NO_CALL and whole(facts):
        call += f", {times(lessons, 'lesson')} held"
    unread = ", ".join(_day(c.on) for c in unread_calls(facts) if c.on not in named)
    ahead = next((on for on, _ in undecided(facts, "situations") if on >= facts.day), None)
    return tuple(p for p in (
        *stand, _rung_now(facts, calls), call, f"sent and not read yet: the call of {unread}" if unread else "",
        f"the nearest dated situation is on {_day(ahead)}, {away(facts, ahead)}" if ahead is not None else "") if p)


def beside_line(facts: Facts, line: SittingLine) -> str:
    standing = facts.standing
    now = standing.id_now(line) if standing is not None else None
    if standing is None or now is None:
        return ""
    ran = [s for s in {s.envelope.id: s for s in (*standing.begun, *facts.recent_sittings)}.values()
           if s.box == LESSON and isinstance(s.line, SittingLine) and standing.id_now(s.line) == now]
    last = max(ran, key=lambda s: (s.performed_on, s.seq), default=None)
    if last is None or not owes_alone(LESSON_BOX, last):
        return ""
    held = _last_held(facts)
    return (_LINE_WAITS_NOW if held is not None and held.envelope.id == last.envelope.id else _LINE_WAITS).format(
        day=_day(last.performed_on))


def kinds_of_work(facts: Facts) -> str:
    standing = facts.standing
    if standing is None or facts.last_sitting_on is None:
        return ""
    extra, since = _extra(facts, *WORKED), facts.day - timedelta(days=EVIDENCE_DAYS)
    if extra is None:
        return _block("KINDS OF WORK", [_NOT_READ])
    found = sorted((e for kind in WORKED for e in extra.evidence.get(kind, ()) if e.envelope.on >= since),
                   key=lambda e: e.envelope.on)
    last: Dict[str, date] = {str(e.fields.get("skill")): e.envelope.on for e in found}
    worked = [f"{skill} {_day(last[skill])}" for skill in sorted(set(SKILLS) & set(last), key=lambda s: last[s],
                                                                reverse=True)]
    absent = [skill for skill in ASKED_SKILLS if skill not in last]
    return _block("KINDS OF WORK", [
        f"last: {', '.join(worked)}" if worked else "",
        f"nothing in {EVIDENCE_DAYS} days: {', '.join(absent)}" if absent else ""])


def _homework(facts: Facts) -> Tuple[Optional[SittingRecord], Optional[EvidenceRecord], bool]:
    """The lesson whose homework is the last one set, what is recorded of it, and whether nothing is (`homework`)."""
    asked = next((s for s in last_lessons(facts) if sets_homework(s)), None)
    if asked is None:
        return None, None, False
    extra, last = _extra(facts, HOMEWORK_DONE), facts.latest_evidence.get(HOMEWORK_DONE)
    found = [*(extra.evidence.get(HOMEWORK_DONE, ()) if extra is not None else ()), *((last,) if last is not None else ())]
    done = max((e for e in found if asked.envelope.id in e.about), key=lambda e: e.envelope.at, default=None)
    if done is not None or last is None:
        return asked, done, done is None
    return asked, None, extra is not None and HOMEWORK_DONE in extra.evidence or last.envelope.at <= (
        asked.closed_at or asked.envelope.at)


def waiting_homework(facts: Facts) -> Optional[SittingRecord]:
    asked, _, waits = _homework(facts)
    return asked if waits and asked is not None and homework_set(asked.record) else None


def homework_words(lesson: SittingRecord) -> str:
    return signal_value(cut_at_word(homework_set(lesson.record), _HOMEWORK_CAP), _HOMEWORK_CAP)


def _kept(facts: Facts) -> str:
    """The homework of the lesson that has any last, while it was written and not surely given (`homework_kept.py`)."""
    lesson = next((s for s in last_lessons(facts) if has_homework(s) or kept_homework(s) is not None), None)
    kept = kept_homework(lesson) if lesson is not None else None
    if lesson is None or kept is None or lesson.envelope.id in answers(facts):
        return ""
    said = _NOT_SURE if kept.state is KeptState.POSTING else _NOT_GIVEN if not goes_by_itself(kept, facts) else (
        _BY_DAY if kept.by_day else _BY_ITSELF)
    return _block("HOMEWORK", [f"of the lesson of {_day(lesson.performed_on)}, {said}"],
                  signal_value(cut_at_word(kept.text, _KEPT_CAP), _KEPT_CAP))


def homework(facts: Facts) -> str:
    """The evidence of a homework names the lesson that set it. When the evidence of the last weeks was not read, the facts
    hold the newest alone: when that one is of another lesson and written after this one closed, what is recorded of this
    one is not known, and nothing is said; the answer to the last homework in the lesson that sets the next is the common
    case, and hides nothing. In an open lesson it stands until something is recorded of it. Homework that was written and is
    not surely given is said to be that, and never to wait for an answer."""
    kept = _kept(facts)
    if kept:
        return kept
    asked, done, waits = _homework(facts)
    if asked is None:
        return ""
    title = f"set on {_day(asked.performed_on)}"
    in_lesson = facts.standing is not None and facts.standing.open_sitting is not None
    if done is not None:
        outcome = str(done.fields.get("outcome") or "")
        return "" if in_lesson else _block("HOMEWORK", [
            f"{title}: {_CAME.get(outcome, outcome)}, recorded on {_day(done.envelope.on)}"])
    words = f", {homework_words(asked)}" if in_lesson else ""
    return _block("HOMEWORK", [f"{title}{words}: nothing recorded of it yet"]) if waits else ""


def _kept_words(facts: Facts) -> Optional[Tuple[DueWord, ...]]:
    extra = _extra(facts, WORDS_LEDGER)
    return tuple(known_words(word_records(extra.ledgers.get(WORDS_LEDGER, ())))) if extra is not None else None


def on_hold_words(facts: Facts) -> str:
    held = [_word(w) for w in _kept_words(facts) or () if w.clock.dropped is None and on_hold(w.clock)]
    return _block("PHRASES ON HOLD", [f"put right in a talk, and not said right in a call since: {_some(held, _DUE_NAMED)}"],
                  page=WORDS_PAGE) if held else ""


def _sheet_lines(sheet: Sheet, words_: Mapping[str, str]) -> List[str]:
    """The sheet as it is stored, a part a line, each quoted whole; a word of the learner's with what it is beside its id."""
    lines: List[str] = []
    for name, value in json.loads(sheet_text(sheet)).items():
        if name == LOOK_FOR:
            lines += [f"{name}: {s.id}{f' {words_[s.id]}' if s.id in words_ else ''}: {signal_value(s.moment, _SHEET_CAP)}"
                      for s in sheet.look_for]
        elif isinstance(value, str):
            lines.append(f"{name}: {signal_value(value, _SHEET_CAP)}")
        else:
            lines += [f"{name}: {signal_value(json.dumps(entry, ensure_ascii=False), _SHEET_CAP)}" for entry in value]
    return lines


def _shown_since(facts: Facts, lesson: SittingRecord, kept: Iterable[DueWord]) -> Optional[Set[str]]:
    """What has an answer on record from the day of `lesson` on, since those sent with its opening are written before it is
    there; None when the answers were not read, or not as far back."""
    extra = _extra(facts, *WORKED)
    if extra is None or facts.day - lesson.performed_on > timedelta(days=EVIDENCE_DAYS):
        return None
    return {i for kind in WORKED for e in extra.evidence.get(kind, ()) if e.envelope.on >= lesson.performed_on
            for i in LESSON_THINGS.told(e.fields)} | {
        w.record_id for w in kept if any(entry.day >= lesson.performed_on for entry in w.clock.history)}


def _sheet_short(sheet: Sheet, words_: Mapping[str, str]) -> List[str]:
    return [f"{GIVES}: {signal_value(sheet.call_gives, _SHEET_CAP)}",
            f"{LOOK_FOR}: {', '.join(f'{i} {words_[i]}' if i in words_ else i for i in sheet.ids)}", _WHOLE_SHEET]


def call_sheet(facts: Facts) -> str:
    return _call_sheet(facts, _sheet_short)


def whole_call_sheet(facts: Facts) -> str:
    return _call_sheet(facts, _sheet_lines)


def _call_sheet(facts: Facts, shown_as: Callable[[Sheet, Mapping[str, str]], List[str]]) -> str:
    now = facts.standing.open_sitting if facts.standing is not None else None
    lesson = _sheet_lesson(facts)
    if lesson is None or lesson.box != LESSON or not lesson.record.get(CALL_FIELD):
        return ""
    sheet, whose = sheet_of(lesson.record.get(SHEET_FIELD)), "the open lesson" if now is not None else (
        f"the lesson of {_day(lesson.performed_on)}")
    title = f"SHEET OF THE CALL OF {whose.upper() if now is not None else whose}"
    if sheet is None:
        return _block(title, ["none on record, so Lelik knows nothing of this lesson: send call_sheet with action record"]
                      ) if owes_its_call(lesson) else ""
    kept = _kept_words(facts) or ()
    left = ""
    if now is None:
        shown = _shown_since(facts, lesson, kept)
        open_ = left_open(sheet, shown) if shown is not None else ()
        left = f"on record since its day: {_NOT_READ}" if shown is None else (
            f"with nothing on record since its day: {', '.join(open_)}" if open_ else
            "each thing it was to show has something on record since its day")
    last = _last_held(facts)
    held = "its call is in" if not owes_its_call(lesson) else _PLAYS if now is not None or last is None or (
        last.envelope.id == lesson.envelope.id) else _PLAYS_DEBT
    return _block(title, [held, left], *shown_as(sheet, {w.record_id: signal_value(w.word, _WORD_CAP) for w in kept}))


def _in_part(facts: Facts, things: Tuple[str, ...]) -> List[str]:
    """Those of `things` held in part, each with the corner not seen, in the words of whoever set the label."""
    extra, said = _extra(facts, ITEM_LABEL), []
    for value in extra.values.get(ITEM_LABEL, ()) if extra is not None else ():
        item, _, skill = (value.key or "").partition(":")
        if item not in things or value.fields.get("value") != IN_PART or value.fields.get("excused"):
            continue
        corner = str(value.fields.get("check") or "").removeprefix(CORNER).strip()
        said.append(f"in part: {item}{f' ({skill})' if skill else ''}, " + (
            f"{CORNER}{signal_value(cut_at_word(corner, _CORNER_CAP), _CORNER_CAP)}" if corner else NO_CORNER))
    return said


def _lesson_forms(facts: Facts, line: Tuple[str, ...], touched: Tuple[str, ...]) -> List[str]:
    """The checks due on a form of the lesson's line, and on one only its plan works on; then those of both held in part."""
    checks = _checks(facts)
    if checks is None:
        return [f"checks: {_NOT_READ}"]
    due = [((v.key or "").partition(":")[0], _check(v, "due since")) for v in checks[0]]
    on_line = [words_ for item, words_ in due if item in line]
    in_plan = [words_ for item, words_ in due if item in touched and item not in line]
    return [f"check due on this line: {', '.join(on_line)}" if on_line else "",
            f"check due on what its plan works on: {', '.join(in_plan)}" if in_plan else "",
            *_in_part(facts, (*line, *touched))]


def _lesson_words(facts: Facts, added: Set[str], touched: Tuple[str, ...]) -> List[str]:
    """How the words of the lesson's plan were answered today, the words added in it, and the others answered today; a
    word is in one of the three."""
    extra, going = _extra(facts, WORDS_LEDGER), _going(facts)
    if extra is None or going is None:
        return [f"today: {_NOT_READ}"]
    if not going.kept:
        return []
    said = {str(r["id"]): signal_value(str(r.get("word") or ""), _WORD_CAP) for r in extra.ledgers.get(WORDS_LEDGER, ())}
    right, missed = {w.record_id for w in going.passed}, {w.record_id for w in going.missed}
    planned = [f"{i} {said[i]}, {'right' if i in right else 'missed' if i in missed else 'no answer today'}"
               for i in touched if i in said]
    rest = replace(going, passed=tuple(w for w in going.passed if w.record_id not in touched),
                   missed=tuple(w for w in going.missed if w.record_id not in touched))
    new = [_word(w) for w in going.new if w.record_id in added and w.record_id not in touched]
    others = _answered_words(rest) if rest.passed or rest.missed or not planned else ""
    return [f"in its plan: {' · '.join(planned)}" if planned else "",
            f"added in this lesson: {', '.join(new)}" if new else "",
            f"others {others}" if others and planned else others]


def lesson_forms(facts: Facts) -> str:
    standing = facts.standing
    held = standing.open_sitting if standing is not None else None
    if standing is None or held is None:
        return ""
    line = LESSON_THINGS.ids(standing.fields_of(held.line) or {}) if isinstance(held.line, SittingLine) else ()
    return _block("FORMS", _lesson_forms(facts, line, standing.touched or ()), page=ITEMS_FOLDER)


def lesson(facts: Facts) -> str:
    standing = facts.standing
    held = standing.open_sitting if standing is not None else None
    if standing is None or held is None:
        return ""
    return _block("WORDS", _lesson_words(facts, set(held.record.get("words") or ()), standing.touched or ()), page=WORDS_PAGE)


@dataclass(frozen=True)
class Tasks:
    """What the tasks of the open lesson's parts ask for (module docstring), with what the packs know. A class, so that
    two descriptors built from one package are equal."""

    things: CourseThings

    def __call__(self, facts: Facts) -> str:
        held = facts.standing.open_sitting if facts.standing is not None else None
        if held is None or held.plan is None:
            return ""
        done = {p.id for p in held.state.parts if p.stands is PartStands.FINISHED} if held.state is not None else set()
        asked = self.things.tasks(facts)
        parts: Dict[str, str] = {}                          # each id with the first open part that names it
        for part in held.plan.parts_now:
            for thing in part.ids if part.id not in done else ():
                parts.setdefault(thing, part.id)
        return _block("WHAT THE TASKS OF ITS PARTS ASK FOR", (), *(
            f"{thing} ({part}): {signal_value(asked[thing], TASK_CAP)}" for thing, part in parts.items() if thing in asked))
