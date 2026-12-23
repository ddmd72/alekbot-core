"""What only a language course has to say of how it goes: its sections among the kernel's strands of a chat's summary
(COACHING_PLATFORM_RFC §5.3.4, §5.6.1; the course, the last lessons, the learner's dates and wishes are the kernel's).
Pure.

Under each message the tutor decides how much of today goes to words that wait, which form is due a check, and which kind
of work was left long ago. Each section gives the number, which way it moves and what is stuck, as facts, never as an
instruction, and names the page that holds more.

| Section | What it says |
|---|---|
| `words` | how many are due, how many some days ago, how many are new, what was answered today; the ones that keep failing; the longest due by name (`word_lists.words_going`) |
| `forms` | the checks set for a form that have come due, and the next one |
| `kinds_of_work` | the last day each skill was worked at, and the last call |
| `lesson` | with a lesson open, only what touches it: a check due on a form of its line, the words added in it and answered today |

**What is not here, because no record holds it**: the time the learner agreed to give the words a day, so a number of
words has no norm beside it (`_load` is where minutes go once it is recorded); a call that was sent and waits for its
review, so the last one is called the last reviewed. A skill's last day before the evidence window is not read: the
skill is named as absent.

**Each falls alone.** What a section needs and could not be read is said to be not computed, there and nowhere else
(`PageExtra.unread`). With no word kept there is nothing to say of the words, so the section is not there.

Public interface:
    READS                                                   what these read beside the facts, each with its window
    words, forms, kinds_of_work, lesson(facts) -> str       a section's text, "" for none
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, Final, Iterable, List, Mapping, Optional, Sequence, Tuple

from ...code_signal import signal_value
from ...coaching.api import RECENT_DAYS, Facts, PageExtra, PageRead, PageSource, SittingLine, ValueRecord
from ...project_registry import RegistryRecord
from .lesson_rule import named_by
from .pages import ITEMS_FOLDER, WORDS_LEDGER, WORDS_PAGE
from .vocabulary import CALL_RESULT, CAN_DO_ATTEMPT, CHECK_TASK, ERROR, ITEM_LABEL, SAMPLE, SKILLS, TASK_STEP, VERDICT
from .word_leech import RECENT_WINDOW, LeechReason
from .word_lists import Failing, WordsGoing, words_going
from .word_schedule import DueWord

EVIDENCE_DAYS: Final[int] = RECENT_DAYS     # the kernel's window for the answers: one read serves both
_WORKED: Final[Tuple[str, ...]] = (VERDICT, CAN_DO_ATTEMPT, TASK_STEP, CHECK_TASK, ERROR, SAMPLE)


def _labels_of(line: Mapping[str, Any]) -> Tuple[str, ...]:
    """The keys of the labels of a line's items, in every skill (`vocabulary.yaml`)."""
    return tuple(f"{item}:{skill}" for item in line.get("items") or () for skill in SKILLS)


READS: Final[Tuple[PageRead, ...]] = (
    PageRead(PageSource.LEDGER, WORDS_LEDGER), PageRead(PageSource.DUE_VALUES, ITEM_LABEL, line_keys=_labels_of),
    *(PageRead(PageSource.EVIDENCE, kind, days=EVIDENCE_DAYS) for kind in _WORKED))

_WORD_CAP: Final[int] = 60                  # characters of one quoted word
_DUE_NAMED, _FAILING_NAMED, _CHECKS_NAMED = 10, 5, 8
_PAGE: Final[str] = " → client/"
_NOT_READ: Final[str] = "not computed"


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
    rows = extra.ledgers.get(WORDS_LEDGER, ())
    return words_going([RegistryRecord(str(r["id"]), "", {k: str(v) for k, v in r.items() if k != "id"} or None)
                        for r in rows], facts.day)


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
    checks = _checks(facts)
    if checks is None:
        return _block("FORMS", [f"checks: {_NOT_READ}"]) if facts.standing is not None else ""
    due, ahead = checks
    if not due and not ahead:
        return ""
    extra = _extra(facts, ITEM_LABEL)
    count = f"{len(due)}{' or more' if not ahead and extra is not None and ITEM_LABEL in extra.cut else ''}"
    shown = f"checks due, {count}: {_some([_check(v, 'since') for v in due], _CHECKS_NAMED)}" if due else "no check due"
    return _block("FORMS", [shown, f"next check: {_check(ahead[0], 'on')}" if ahead else ""], page=ITEMS_FOLDER)


def kinds_of_work(facts: Facts) -> str:
    standing = facts.standing
    if standing is None or facts.last_sitting_on is None:
        return ""
    extra, since = _extra(facts, *_WORKED), facts.day - timedelta(days=EVIDENCE_DAYS)
    if extra is None:
        return _block("KINDS OF WORK", [_NOT_READ])
    found = sorted((e for kind in _WORKED for e in extra.evidence.get(kind, ()) if e.envelope.on >= since),
                   key=lambda e: e.envelope.on)
    last: Dict[str, date] = {str(e.fields.get("skill")): e.envelope.on for e in found}
    worked = [f"{skill} {_day(last[skill])}" for skill in sorted(set(SKILLS) & set(last), key=lambda s: last[s],
                                                                reverse=True)]
    absent = [skill for skill in SKILLS if skill not in last]
    call = facts.latest_evidence.get(CALL_RESULT)
    return _block("KINDS OF WORK", [
        f"last: {', '.join(worked)}" if worked else "",
        f"nothing in {EVIDENCE_DAYS} days: {', '.join(absent)}" if absent else "",
        f"last call reviewed {_day(call.envelope.on)}" if call is not None else "no call reviewed yet"])


def lesson(facts: Facts) -> str:
    standing = facts.standing
    held = standing.open_sitting if standing is not None else None
    if standing is None or held is None:
        return ""
    ids = named_by(standing.fields_of(held.line) or {}) if isinstance(held.line, SittingLine) else ()
    checks, going = _checks(facts), _going(facts)
    due = [_check(v, "due since") for v in (checks[0] if checks is not None else ())
           if (v.key or "").partition(":")[0] in ids]
    forms_ = [f"check due on this line: {', '.join(due)}" if due else "", f"checks: {_NOT_READ}" if checks is None else ""]
    mine = set(held.record.get("words") or ())
    added = [_word(w) for w in going.new if w.record_id in mine] if going is not None else []
    said = ([f"today: {_NOT_READ}"] if going is None else
            [f"added in this lesson: {', '.join(added)}" if added else "", _answered_words(going)] if going.kept else [])
    return "\n".join(p for p in (_block("FORMS", forms_, page=ITEMS_FOLDER), _block("WORDS", said, page=WORDS_PAGE)) if p)
