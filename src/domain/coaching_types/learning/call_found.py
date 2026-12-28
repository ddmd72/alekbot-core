"""What the last reviewed call left for the next lesson, in the chat's summary (COACHING_PLATFORM_RFC §5.6.2). Pure.

A call's review writes what it heard as evidence and word results, and the learner reads its answer. The coach opens the
next lesson from the summary alone, which otherwise gives of the call no more than its day: a mistake heard there stands
on a page nobody opens, and a phrase missed there looks like any other that is due. These lines name the few things the
call asks of the next lesson, by their ids, and each points to the page that holds it whole.

| What | Its record |
|---|---|
| whether what the call was for came up, and whether the lesson it is of still owes its call | `learning:call_task`, written by the call's desk with the lesson's key in `about`, and that lesson's own record; of a call older than sheets, whether its task was held to its end |
| what happened in its scene: who Lelik was, what was settled, what the learner told of himself | the `note` of a sample of the call (of another piece that is no mistake, when no sample has one), as the review is asked to write it (`lang-call-review`) |
| how fast Lelik spoke, when it was not as asked or a wish about it was not met | `learning:call_pace`, written by code once the review is over (`call_pace.py`) |
| what went wrong | the evidence quoted from the call's file: an error, a wrong verdict, an attempt not managed; one of each id |
| the places the learner did not follow what Lelik had said | `learning:not_followed`, written by code from a reading of the whole call (`call_marks.py`) |
| the phrases missed | the words file: a miss on the call's calendar day, not answered since. The file keeps a day's first answer and not where it was given, so the line speaks of the day and says that it may have been outside the call |

**Which call**: the one reviewed last, by its newest evidence (`strands.last_call`); of two calls between two lessons only
the later is told of here, though a phrase missed in either on that day is named.

**What happened stays longer and is told to more.** The story goes on in the lessons and in the day's message, and a person the
learner has met is not to be met anew, so that line stands also in an open lesson, on an ordinary day's message and in the
planning run, until the next call is reviewed or the recent days are over. The others are for the next lesson alone.

**How long** those stand: until a lesson was opened after the review, or the next call is reviewed, and never longer than the
kernel's recent days. A lesson open while the review ran has not taken it up; nor has one that code opened for a phrase
and nobody held, the record a call leaves of itself, or a lesson told of later that was held before the call.

**The places not followed** stand in a line of their own. Its reading may come through hours after the review, so the line stands
until a lesson was opened after the newest of both. It is no measure of listening, as Lelik's words stand on the learner's
screen, and says so; and a call without such a record has no line, since what cannot be told of an answer is not that it was
followed.

A call that left nothing of this has no line. What could not be read is said to be not computed.

Public interface:
    call_found(facts, run_kind) -> str
    CALL_FOUND                              the summary's section
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, Final, Iterable, List, Optional, Sequence, Tuple

from ...call_text_markdown import call_project_file_day
from ...code_signal import cut_at_word, signal_value
from ...coaching.api import MAX_EVIDENCE_NOTE, RECENT_DAYS, DayRow, EvidenceRecord, Facts, RunKind, SummarySection
from .boxes import LESSON, SENT_CALL
from .call_evidence import before_review
from .call_unread import lesson_day, lesson_in
from .learning_signal_finders import known_records
from .lesson_rule import CALL_FIELD, OWED
from .pages import WORDS_LEDGER
from .strands import EVIDENCE_DAYS, WORKED, last_call
from .vocabulary import CALL_PACE, CALL_TASK, ERROR, NOT_FOLLOWED, SAMPLE, TASK_DONE
from .word_lists import word_records
from .word_schedule import WordResult

FOUND_BUDGET: Final[int] = 2700             # a story in Cyrillic takes two bytes a letter
_CHAT: Final[str] = RunKind.CHAT.value      # the kernel's run kind, as `render` receives it
_PLANNING, _DAY = RunKind.PLANNING.value, RunKind.DAY_MESSAGE.value
_STORIES: Final[int] = 2                    # the notes told of what happened, when more than one piece has one
_WENT_WRONG, _MISSED = 4, 4                 # how many of each are named; the rest is a count
_QUOTE_CAP: Final[int] = 48
_PLACES, _ASKED_CAP = 3, 80                 # the places not followed that are named, the last ones; of Lelik's words there
_NAMED: Final[Tuple[str, ...]] = ("item", "can_do", "task", "mistake")      # a mistake of no item goes by its own id
_HELPED: Final = {"repeated": "a repeat helped", "simpler": "simpler words helped", "own_language": "their own language helped",
                  "nothing": "nothing after it helped"}
_FAILED: Final = (("verdict", "wrong"), ("help", "not_done"))


def _evidence(facts: Facts) -> Optional[List[EvidenceRecord]]:
    """The evidence of the recent days that a chat reads; None when it was not read."""
    extra = facts.standing.extra if facts.standing is not None else None
    if extra is None or set(WORKED) & set(extra.unread):
        return None
    return [e for kind in WORKED for e in extra.evidence.get(kind, ())]


def _taken_up(facts: Facts, call: EvidenceRecord) -> bool:
    return any(s.box == LESSON and s.origin != SENT_CALL and not s.by_code_alone and s.opened_at > call.envelope.at
               and s.performed_on >= call.envelope.on for s in facts.recent_sittings)


def _some(shown: Sequence[str], cap: int) -> str:
    return ", ".join([*shown[:cap], *([f"{len(shown) - cap} more"] if len(shown) > cap else [])])


def _quoted(text: str) -> str:
    return signal_value(cut_at_word(text, _QUOTE_CAP), _QUOTE_CAP)


def _went_wrong(evidence: Iterable[EvidenceRecord]) -> List[str]:
    """What the learner did not manage in the call, the first time each. What its review names comes first, as a reading of a call of the intake marks every
    form and phrase; what that reading alone holds follows, for a review that finds the very same leaves no record of its
    own. An error before the verdict on the same words."""
    found: Dict[Any, str] = {}
    for e in sorted(evidence, key=lambda e: (before_review(e), e.evidence_kind != ERROR, e.envelope.at, e.envelope.id)):
        thing = next((str(e.fields[name]) for name in _NAMED if e.fields.get(name)), "")
        if thing and _failed(e):
            mistake = f" ({e.fields['mistake']})" if e.fields.get("mistake") not in (None, "", thing) else ""
            found.setdefault(thing, f"{thing}{mistake} {_quoted(e.answer_text)}")
    return list(found.values())


def _not_followed(facts: Facts, call: EvidenceRecord, evidence: Iterable[EvidenceRecord]) -> str:
    """The places of the call, the last ones by their words, and how many the recent days hold (module docstring)."""
    marked = [e for e in evidence if e.evidence_kind == NOT_FOLLOWED and e.source.file]
    here = sorted((e for e in marked if e.source.file == call.source.file), key=lambda e: int(e.fields.get("answer") or 0))
    if not here or _taken_up(facts, max((call, *here), key=lambda e: e.envelope.at)):
        return ""
    on, count, calls = call.envelope.on, len(here), len({e.source.file for e in marked})
    named = "; ".join(_place(e) for e in here[-_PLACES:])
    recent = f" · in all, {len(marked)} in {calls} calls of the last {EVIDENCE_DAYS} days" if calls > 1 else ""
    return (f"NOT FOLLOWED IN THE LAST CALL, {on.strftime('%a')} {on.isoformat()}, {count} place{'' if count == 1 else 's'} "
            f"→ client/evidence/{on:%Y-%m}.md: {named}{recent} · no level of listening, since his words stand on the screen; and "
            "of the other answers it is not said that all were followed")


def _place(e: EvidenceRecord) -> str:
    asked = str(e.fields.get("asked") or "")
    said = f"Lelik {signal_value(cut_at_word(asked, _ASKED_CAP), _ASKED_CAP)}, they " if asked else ""
    return f"{said}{_quoted(e.answer_text)}, {_HELPED.get(str(e.fields.get('helped')), 'what helped is not known')}"


def _missed(facts: Facts, day: date) -> Optional[List[str]]:
    """The phrases whose last answer is a miss of the calendar day `day`; None when the words were not read."""
    extra = facts.standing.extra if facts.standing is not None else None
    if extra is None or WORDS_LEDGER in extra.unread:
        return None
    return [f"{w.record_id} {_quoted(w.word)}" for _, w in known_records(word_records(extra.ledgers.get(WORDS_LEDGER, ())))
            if w.clock.dropped is None and w.clock.history and w.clock.history[-1].day == day
            and w.clock.history[-1].result is WordResult.FAIL]


def _failed(e: EvidenceRecord) -> bool:
    return e.evidence_kind == ERROR or any(e.fields.get(name) == bad for name, bad in _FAILED)


def _happened(evidence: Iterable[EvidenceRecord]) -> str:
    """What the review noted of the call's story (module docstring)."""
    noted = [e for e in sorted(evidence, key=lambda e: (e.envelope.at, e.envelope.id)) if e.note.strip() and not _failed(e)]
    told = [e for e in noted if e.evidence_kind == SAMPLE] or noted
    return " · ".join(dict.fromkeys(signal_value(e.note, MAX_EVIDENCE_NOTE) for e in told[:_STORIES]))


def _told_in(facts: Facts, run_kind: str) -> bool:
    return run_kind in (_CHAT, _PLANNING) or (run_kind == _DAY and facts.day_message is not None
                                              and facts.day_message.row is DayRow.PRACTICE)


def call_found(facts: Facts, run_kind: str) -> str:
    if facts.standing is None or not _told_in(facts, run_kind):
        return ""
    evidence = _evidence(facts)
    call = last_call(facts, evidence or ())
    if call is None or call.envelope.on < facts.day - timedelta(days=RECENT_DAYS):
        return ""
    happened = _happened(e for e in evidence or () if e.source.file == call.source.file)
    day = f"{call.envelope.on.strftime('%a')} {call.envelope.on.isoformat()}"
    story = f"WHAT HAPPENED IN THE LAST CALL, {day}, as its review noted it; the learner knows it, so go on from it: {happened}" if happened else ""
    left = _for_the_lesson(facts, call, evidence) if run_kind == _CHAT and not _taken_up(facts, call) else ""
    places = _not_followed(facts, call, evidence or ()) if run_kind == _CHAT else ""
    return "\n".join(line for line in (left, places, story) if line)


def _how_it_went(facts: Facts, task: EvidenceRecord) -> str:
    came_up, key = task.fields.get("outcome") == TASK_DONE, lesson_in(task.about)
    if not key:
        return f"its task was {'held to its end' if came_up else 'broken off'}"
    owes = next((s.record.get(CALL_FIELD) == OWED for s in facts.recent_sittings if s.envelope.id == key), None)
    stands = "" if owes is None else ", and the lesson still owes a call" if owes else ", and the lesson's call is in"
    return f"it was the call of the lesson of {lesson_day(key)}: what it was for {'came up' if came_up else 'never came up'}{stands}"


def _for_the_lesson(facts: Facts, call: EvidenceRecord, evidence: Optional[List[EvidenceRecord]]) -> str:
    file, on, task = call.source.file or "", call.envelope.on, facts.latest_evidence.get(CALL_TASK)
    pace = facts.latest_evidence.get(CALL_PACE)
    wrong = _went_wrong(e for e in evidence if e.source.file == file) if evidence is not None else None
    missed = _missed(facts, call_project_file_day(file.rsplit("/", 1)[-1]) or on)
    parts = [
        _how_it_went(facts, task) if task is not None and task.source.file == file else "",
        f"{pace.fields.get('text')}; weigh it before the pace of the next call's sheet (coach-call-brief)"
        if pace is not None and pace.source.file == file else "",
        "what went wrong: not computed" if wrong is None else
        f"went wrong → client/evidence/{on:%Y-%m}.md: {_some(wrong, _WENT_WRONG)}" if wrong else "",
        "phrases missed: not computed" if missed is None else
        f"phrases missed that day, in the call or outside it, and not answered since: {_some(missed, _MISSED)}" if missed else ""]
    said = [p for p in parts if p]
    return " · ".join([f"THE LAST CALL REVIEWED, {on.strftime('%a')} {on.isoformat()}, not taken up by a lesson yet", *said]) if said else ""


CALL_FOUND: Final[SummarySection] = SummarySection("learning:call_found", FOUND_BUDGET, call_found, inside=True)
