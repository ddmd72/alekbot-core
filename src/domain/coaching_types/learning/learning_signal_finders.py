"""What code counts in a learner's files to find a Learning code signal (`learning_signal`;
`decisions/learning_run_start_signals.md`). Pure: stdlib and domain.

`find_signals` is the one seam: every signal pending for a project on a learner's day, read from the learner's files
alone, each carrying its subject, by the order of `learning_signal.SIGNAL_CARDS`, at most `MAX_FACTS_PER_KIND` of one
kind (those missed last; on one day, by file order; the rest are found once those close). The kinds counted on the day's message alone need
no file and are in `cards.py`. Nothing is stored: a fact is pending while its cause is in the files and closes when
the files show it handled, so a fact the run did not take up is simply found again on the next run.

One kind. The leech (`word_leech.leech_finding`, its thresholds): a word of `words.md` that keeps failing
now (`failing_now`): the misses its rule needs lie among its last `RECENT_WINDOW` answers, and one of them among the last
`NOW_WINDOW`. It closes when its last answers are right, since its misses are then an old story, and when the word is handled as the file shows it: parked or dropped (out of the rounds), or any measure recorded on
the word (a reset, a reworded word or meaning, a part split off: each goes with a `measure`, which code dates,
`learner_record_write.last_measure_on`); after a measure only two new fails find it again.

Public interface:
    known_records(records) -> list[(record, DueWord)]        the lines whose clock reads, each with its word
    known_words(records) -> list[DueWord]                   the words alone
    stuck_finding(record, day, clock=None) -> Optional[LeechFinding]     whether this one word keeps failing
    NOW_WINDOW                                              the last answers of which one is a miss while a word fails now
    failing_now(record, day, clock=None) -> Optional[LeechFinding]       the same, of a word that fails now
    last_miss(clock) -> date                                the day of the last miss, for the order
    find_signals(records, day) -> list[CodeSignal]          every pending signal, each with its subject
"""
from __future__ import annotations

from datetime import date
from typing import Final, List, Optional, Sequence, Tuple

from .learner_record_write import MEASURE_FIELD, WORD_FIELD, last_measure_on
from .learning_signal import MAX_FACTS_PER_KIND, CodeSignal, SignalKind, in_card_order
from .learning_signal_texts import leech_fact
from ...project_registry import RegistryRecord
from .word_leech import (FAILS_AFTER_FIRST_PASS, NEW_FAILS_TO_RAISE_AGAIN, RECENT_WINDOW, LeechFinding, LeechReason,
                         leech_finding)
from .word_schedule import DueWord, WordClock, WordResult, clock_from_fields, out_of_rounds

_WORD: Final[str] = WORD_FIELD
NOW_WINDOW: Final[int] = 2


def known_records(records: Sequence[RegistryRecord]) -> List[Tuple[RegistryRecord, DueWord]]:
    """The lines of the words ledger whose clock reads, each with its word, in file order."""
    known: List[Tuple[RegistryRecord, DueWord]] = []
    for record in records:
        clock = clock_from_fields(record.fields) if record.fields is not None else None
        if clock is not None and record.fields is not None:
            known.append((record, DueWord(record.record_id, record.fields.get(_WORD, ""), clock)))
    return known


def known_words(records: Sequence[RegistryRecord]) -> List[DueWord]:
    """The words of the words ledger whose clock reads, in file order; a line that does not parse is left out."""
    return [word for _, word in known_records(records)]


def stuck_finding(record: RegistryRecord, day: date, clock: Optional[WordClock] = None) -> Optional[LeechFinding]:
    """The leech threshold this line's word crosses on `day`, None when it crosses none, is out of rounds (parked
    until later, dropped) or its clock does not read. `clock`: the line's own, when it was read already."""
    fields = record.fields
    if clock is None and fields is not None:
        clock = clock_from_fields(fields)
    if fields is None or clock is None or out_of_rounds(clock, day):
        return None
    return leech_finding(clock.added, clock.history, last_measure_on=last_measure_on(fields.get(MEASURE_FIELD, ""), day))


def failing_now(record: RegistryRecord, day: date, clock: Optional[WordClock] = None) -> Optional[LeechFinding]:
    """`stuck_finding`, but of a word that fails now: a miss among its last `NOW_WINDOW` answers, and the misses its rule
    needs among its last `RECENT_WINDOW`. Three misses of years ago and one slip of today make no word that keeps failing."""
    if clock is None and record.fields is not None:
        clock = clock_from_fields(record.fields)
    if clock is None or not any(e.result is WordResult.FAIL for e in clock.history[-NOW_WINDOW:]):
        return None
    finding = stuck_finding(record, day, clock)
    if finding is None:
        return None
    needed = NEW_FAILS_TO_RAISE_AGAIN if finding.reason is LeechReason.FAILED_AGAIN else FAILS_AFTER_FIRST_PASS
    recent = sum(1 for e in clock.history[-RECENT_WINDOW:] if e.result is WordResult.FAIL)
    return finding if recent >= needed else None


def last_miss(clock: WordClock) -> date:
    """The day of the word's last miss; the day it was added for a word never missed."""
    return max((e.day for e in clock.history if e.result is WordResult.FAIL), default=clock.added)


def _leech_signals(records: Sequence[RegistryRecord], day: date) -> List[CodeSignal]:
    failing = [(word, finding) for record, word in known_records(records)
               if (finding := failing_now(record, day, word.clock)) is not None]
    failing.sort(key=lambda found: last_miss(found[0].clock), reverse=True)
    return [CodeSignal(SignalKind.WORD_LEECH, leech_fact(word.record_id, word.word, finding.reason, finding.fails),
                       subject=word.record_id) for word, finding in failing[:MAX_FACTS_PER_KIND]]


def find_signals(records: Sequence[RegistryRecord], day: date) -> List[CodeSignal]:
    """Every signal pending on the learner's `day` over the records of the words ledger (`records`)."""
    return list(in_card_order(_leech_signals(records, day)))
