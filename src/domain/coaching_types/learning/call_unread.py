"""The sent calls of a course that nobody has read yet: code's marks of them, and what the coach reads of them
(COACHING_PLATFORM_RFC §5.6.2). Pure.

A call's review is tried a bounded number of times (`call_tries.py`). When the first tries fail code leaves a mark of its own
in the course's evidence, `learning:call_unread`, dated by the call's day and quoting the call's file. The log is never
changed, so what becomes of the call is another mark of the same file, and the newest one says how it stands:

| The newest mark of a call | The call |
|---|---|
| `until`, no `outcome` | unread; the bot tries again by itself, the last time on that day |
| no `outcome`, `until` over or absent (a mark older than the late tries) | unread, and not tried again by itself |
| `outcome` `given_up` | the same: the last try failed too |
| `outcome` `read` | read after all; nothing is said of it |

`line` names the plan line the call was held for, as the kept file does (`kept_call.line_words`). A call that opened with a
lesson's sheet also has that lesson's key in the evidence's `about`, and the lesson does not count before the call is read;
a mark older than that names no lesson.

**Who is told.** Every run that speaks to the learner or decides what comes next: the chat, the day's message, however small,
a reminder, the review of another call, the planning run and, by the chat's own form, the fold. What the learner said in that
call is nowhere else, and a coach who does not know of it says that they never did it. The line gives facts for that, and
in the chat alone what to tell the learner: that the call was not read yet, once. It must not say that it was read in part,
which no record shows; so the line says how much an earlier try left, where the run's read tells it. The text
is kept, and the coach can read it when the learner wants; what he reads so is no evidence of speech (only a review's run
may quote a call). Beside the plan's lines, the one the call was held for says that its call is not judged yet
(`beside_line`): a lesson in the chat may have finished that line.

**How long.** For the kernel's recent days. Once a call of a later day is read after the mark the learner is told no more of it,
since a new call was what could be done, and the line is a short one, for the coach's own knowledge. A call read before the
mark does not count, since a call may wait for days in the learner's inbox and be sent after a later one.

**What it is read from.** The chat, the day's message and the planning run read two weeks of the marks (`strands.READS`),
so each of several calls is named. Any other run has the newest mark alone.

Public interface:
    GIVEN_UP, READ                                  a mark's `outcome`
    CallMark(file, on, at, until, outcome, line, lesson)    .is_read, .tried_on(day)
    lesson_in(about) -> str                         the lesson's key among what evidence is about; "" for none
    lesson_day(key) -> str                          the day of the lesson `key` names
    mark_of(record) -> CallMark
    newest_mark(evidence, file) -> Optional[CallMark]
    unread_calls(facts) -> Tuple[CallMark, ...]     the calls not read, the oldest first
    unread_call(facts, run_kind) -> str
    unread_lines(facts) -> ((line, over), ...)      the plan lines of the calls not read; `over`: the day the bot's tries were
                                                    over, None while they go on
    beside_line(facts, line) -> str                 what the plan line `line` says of its call; "" for none
    UNREAD_CALL                                     the summary's section
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Dict, Final, Iterable, List, Optional, Tuple

from ...coaching.api import RECENT_DAYS, EvidenceRecord, Facts, RunKind, SittingLine, SummarySection
from .boxes import LESSON
from .call_evidence import before_review
from .kept_call import line_from
from .vocabulary import CALL_PACE, CALL_RESULT, CALL_UNREAD, NOT_FOLLOWED

UNREAD_BUDGET: Final[int] = 1500
GIVEN_UP, READ = "given_up", "read"
_CHAT = RunKind.CHAT.value          # the kernel's run kind, as `render` receives it
_REVIEW = RunKind.CALL_REVIEW.value
_NAMED: Final[int] = 3              # the calls named, the newest ones; the others are a count
_BY_CODE: Final = (CALL_UNREAD, CALL_PACE)          # evidence of a call's file that no review wrote, beside a reading's


@dataclass(frozen=True)
class CallMark:
    """See the module docstring."""

    file: str
    on: date
    at: datetime
    until: Optional[date] = None
    outcome: str = ""
    line: Optional[SittingLine] = None
    lesson: str = ""

    @property
    def is_read(self) -> bool:
        return self.outcome == READ

    def tried_on(self, day: date) -> bool:
        """Whether the bot still tries it by itself on `day`."""
        return not self.outcome and self.until is not None and self.until >= day


def lesson_in(about: Iterable[str]) -> str:
    return next((key for key in about if f":{LESSON}:" in key), "")


def lesson_day(key: str) -> str:
    return key.partition(":")[0]


def mark_of(record: EvidenceRecord) -> CallMark:
    until = record.fields.get("until")
    return CallMark(record.source.file or "", record.envelope.on, record.envelope.at,
                    until if isinstance(until, date) else None, str(record.fields.get("outcome") or ""),
                    line_from(str(record.fields.get("line") or "")), lesson_in(record.about))


def newest_mark(evidence: Iterable[EvidenceRecord], file: str) -> Optional[CallMark]:
    marks = [mark_of(e) for e in evidence if e.evidence_kind == CALL_UNREAD and e.source.file == file]
    return max(marks, key=lambda m: m.at, default=None)


def unread_calls(facts: Facts) -> Tuple[CallMark, ...]:
    extra = facts.standing.extra if facts.standing is not None else None
    latest = facts.latest_evidence.get(CALL_UNREAD)
    records = [*(extra.evidence.get(CALL_UNREAD, ()) if extra is not None else ()), *([latest] if latest is not None else [])]
    newest: Dict[str, CallMark] = {}
    for mark in sorted(map(mark_of, records), key=lambda m: m.at):
        newest[mark.file] = mark
    since = facts.day - timedelta(days=RECENT_DAYS)
    return tuple(sorted((m for m in newest.values() if not m.is_read and m.on >= since), key=lambda m: (m.on, m.at)))


def _left(facts: Facts, call: CallMark) -> Optional[int]:
    """How much evidence an earlier try left of `call`; None when this run's read does not tell."""
    extra = facts.standing.extra if facts.standing is not None else None
    if extra is None or not extra.evidence:
        return None
    return sum(1 for kind, found in extra.evidence.items() if kind not in _BY_CODE for e in found
               if e.source.file == call.file and not before_review(e))


def _marked(facts: Facts, call: CallMark) -> str:
    """The places of it the learner did not follow, which a reading of the call may have left before its review."""
    extra = facts.standing.extra if facts.standing is not None else None
    places = sum(1 for e in extra.evidence.get(NOT_FOLLOWED, ()) if e.source.file == call.file) if extra is not None else 0
    return f", beside {places} place{'' if places == 1 else 's'} code marked where they did not follow Lelik" if places else ""


def _later_read(facts: Facts, call: CallMark) -> bool:
    read = facts.latest_evidence.get(CALL_RESULT)
    return read is not None and read.envelope.on > call.on and read.envelope.at > call.at


def _held_for(facts: Facts, call: CallMark) -> str:
    """The lesson the call is of, else the plan line, by the id it has now."""
    if call.lesson:
        return f" (the call of the lesson of {lesson_day(call.lesson)})"
    if call.line is None:
        return ""
    now = facts.standing.id_now(call.line) if facts.standing is not None else call.line.line
    return f" (held for {now})" if now else f" (held for {call.line.line} of an older version of the unit's plan)"


def _on_record(left: Optional[int]) -> str:
    if left is None:
        return "what is on record of it may not be all"
    if not left:
        return "no evidence of it is on record"
    return f"{left} piece{'' if left == 1 else 's'} of evidence an earlier try left {'is' if left == 1 else 'are'} all that is on record of it"


def _again(facts: Facts, call: CallMark) -> str:
    if not call.tried_on(facts.day) or call.until is None:
        return "it is not tried again by itself"
    return (f"it is tried again by itself, until {call.until.isoformat()} at the latest, and the learner then gets the answer "
            "as after any call, with a word that it is late")


def _row(facts: Facts, call: CallMark) -> str:
    on, held = call.on.isoformat(), _held_for(facts, call)
    if _later_read(facts, call):
        return f"- Not read either, though a later call was: that of {on}{held}; {_again(facts, call)}."
    return (f"- The call of {on} was not read to its end{held}: no try of its review came through; {_on_record(_left(facts, call))}{_marked(facts, call)}; "
            f"{_again(facts, call)}.")


def _tell(calls: List[CallMark]) -> str:
    which = ", ".join(f"workspace:{c.file}" for c in calls)
    return ("  Only you can tell the learner. Unless you have told them already, say so once, in a sentence: that it has not been "
            "read yet; not that it was read in part, nor that the reading broke off on the way. Its text is kept, and when "
            f"they want, you read it and answer them about it ({which}); how they speak is judged only by a review, of this "
            "call or of the next call they send.")


def unread_call(facts: Facts, run_kind: str) -> str:
    calls = unread_calls(facts)
    if not calls:
        return ""
    shown = calls[-_NAMED:]
    rows = [_row(facts, call) for call in shown]
    if len(calls) > len(shown):
        rows.append(f"- {len(calls) - len(shown)} earlier calls were not read either.")
    rows.append("  What was said in it you do not know: do not say, or plan, as if something was not said, asked, found out or "
                "done because neither the chat nor the record shows it.")
    if any(call.lesson for call in shown):
        rows.append("  The lesson it is of does not count before its call is read: while the call is tried again nothing more is "
                    "owed by the learner, and once it no longer is, the lesson owes a call again.")
    if any(call.line is not None and not call.lesson for call in shown):
        rows.append("  The line it was held for has no judgement of its call yet, however that line stands in the plan.")
    if run_kind == _REVIEW:
        rows.append("  If it is the call this run reviews, all this is of the tries before this one.")
    to_tell = [call for call in shown if not _later_read(facts, call)]
    if run_kind == _CHAT and to_tell:
        rows.append(_tell(to_tell))
    return "\n".join(rows)


def unread_lines(facts: Facts) -> Tuple[Tuple[SittingLine, Optional[date]], ...]:
    return tuple((call.line, None if call.tried_on(facts.day) else
                  call.until if call.until is not None and not call.outcome else call.at.date())
                 for call in unread_calls(facts) if call.line is not None)


def beside_line(facts: Facts, line: SittingLine) -> str:
    standing = facts.standing
    now = standing.id_now(line) if standing is not None else None
    for call in reversed(unread_calls(facts)):
        if call.line is not None and (call.line == line or now is not None and standing is not None
                                      and standing.id_now(call.line) == now):
            return f"its call of {call.on.isoformat()} is not read, so not judged yet"
    return ""


UNREAD_CALL: Final[SummarySection] = SummarySection("learning:call_unread", UNREAD_BUDGET, unread_call, inside=True, always=True)
