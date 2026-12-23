"""What the last reviewed call left for the next lesson, in the chat's summary (COACHING_PLATFORM_RFC §5.6.2). Pure.

A call's review writes what it heard as evidence and word results, and the learner reads its answer. The coach opens the
next lesson from the summary alone, which otherwise gives of the call no more than its day: a mistake heard there stands
on a page nobody opens, and a phrase missed there looks like any other that is due. These lines name the few things the
call asks of the next lesson, by their ids, and each points to the page that holds it whole.

| What | Its record |
|---|---|
| whether the task was held to its end | `learning:call_task`, written by the call's desk whatever became of that day's lesson |
| how fast Lelik spoke, when it was not as asked or a wish about it was not met | `learning:call_pace`, written by code once the review is over (`call_pace.py`) |
| what went wrong | the evidence quoted from the call's file: an error, a wrong verdict, an attempt not managed; one of each id |
| the phrases missed | the words file: a miss on the call's calendar day, not answered since. The file keeps a day's first answer and not where it was given, so the line speaks of the day and says that it may have been outside the call |

**Which call**: the one reviewed last, by its newest evidence (`strands.last_call`); of two calls between two lessons only
the later is told of here, though a phrase missed in either on that day is named.

**How long**: until a lesson was opened after the review, or the next call is reviewed, and never longer than the
kernel's recent days. A lesson open while the review ran has not taken it up; nor has one that code opened for a phrase
and nobody held, the record a call leaves of itself, or a lesson told of later that was held before the call.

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
from ...coaching.api import RECENT_DAYS, EvidenceRecord, Facts, SummarySection
from .boxes import LESSON, SENT_CALL
from .learning_signal_finders import known_records
from .pages import WORDS_LEDGER
from .strands import WORKED, last_call
from .vocabulary import CALL_PACE, CALL_TASK, ERROR, TASK_DONE
from .word_lists import word_records
from .word_schedule import WordResult

FOUND_BUDGET: Final[int] = 1100
_CHAT: Final[str] = "chat"                  # the kernel's run kind, as `render` receives it
_WENT_WRONG, _MISSED = 4, 4                 # how many of each are named; the rest is a count
_QUOTE_CAP: Final[int] = 48
_NAMED: Final[Tuple[str, ...]] = ("item", "can_do", "task", "mistake")      # a mistake of no item goes by its own id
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
    """What the learner did not manage in the call, the first time each; an error before the verdict on the same words."""
    found: Dict[Any, str] = {}
    for e in sorted(evidence, key=lambda e: (e.evidence_kind != ERROR, e.envelope.at, e.envelope.id)):
        thing = next((str(e.fields[name]) for name in _NAMED if e.fields.get(name)), "")
        if thing and (e.evidence_kind == ERROR or any(e.fields.get(name) == bad for name, bad in _FAILED)):
            mistake = f" ({e.fields['mistake']})" if e.fields.get("mistake") not in (None, "", thing) else ""
            found.setdefault(thing, f"{thing}{mistake} {_quoted(e.answer_text)}")
    return list(found.values())


def _missed(facts: Facts, day: date) -> Optional[List[str]]:
    """The phrases whose last answer is a miss of the calendar day `day`; None when the words were not read."""
    extra = facts.standing.extra if facts.standing is not None else None
    if extra is None or WORDS_LEDGER in extra.unread:
        return None
    return [f"{w.record_id} {_quoted(w.word)}" for _, w in known_records(word_records(extra.ledgers.get(WORDS_LEDGER, ())))
            if w.clock.dropped is None and w.clock.history and w.clock.history[-1].day == day
            and w.clock.history[-1].result is WordResult.FAIL]


def call_found(facts: Facts, run_kind: str) -> str:
    if run_kind != _CHAT or facts.standing is None:
        return ""
    evidence = _evidence(facts)
    call = last_call(facts, evidence or ())
    if call is None or call.envelope.on < facts.day - timedelta(days=RECENT_DAYS) or _taken_up(facts, call):
        return ""
    file, on, task = call.source.file or "", call.envelope.on, facts.latest_evidence.get(CALL_TASK)
    held = task.fields.get("outcome") if task is not None and task.source.file == file else None
    pace = facts.latest_evidence.get(CALL_PACE)
    wrong = _went_wrong(e for e in evidence if e.source.file == file) if evidence is not None else None
    missed = _missed(facts, call_project_file_day(file.rsplit("/", 1)[-1]) or on)
    parts = [
        "" if held is None else f"its task was {'held to its end' if held == TASK_DONE else 'broken off'}",
        f"{pace.fields.get('text')}; weigh it before the next call's pace; a line already planned keeps its own until you change it (coach-call-brief)"
        if pace is not None and pace.source.file == file else "",
        "what went wrong: not computed" if wrong is None else
        f"went wrong → client/evidence/{on:%Y-%m}.md: {_some(wrong, _WENT_WRONG)}" if wrong else "",
        "phrases missed: not computed" if missed is None else
        f"phrases missed that day, in the call or outside it, and not answered since: {_some(missed, _MISSED)}" if missed else ""]
    said = [p for p in parts if p]
    return " · ".join([f"THE LAST CALL REVIEWED, {on.strftime('%a')} {on.isoformat()}, not taken up by a lesson yet", *said]) if said else ""


CALL_FOUND: Final[SummarySection] = SummarySection("learning:call_found", FOUND_BUDGET, call_found, inside=True)
