"""What code counts in a learner's files to find a Learning code signal (`learning_signal`;
`decisions/learning_run_start_signals.md`). Pure: stdlib and domain.

`find_signals` is the one seam: every signal pending for a project on a learner's day, read from the learner's files
alone, each carrying its subject, by the order of `learning_signal.SIGNAL_CARDS`, at most `MAX_FACTS_PER_KIND` of one
kind (the first in file order; the rest are found once those close). A new kind adds one finder here, and the input it
reads when it needs another file. Nothing is stored: a fact is pending while its cause is in the files and closes when
the files show it handled, so a fact the run did not take up is simply found again on the next run.

One kind. The leech (`word_leech.leech_finding`, its thresholds): a word of `words.md` that keeps failing. It
closes when the word is handled as the file shows it: parked or dropped (out of the rounds), or any measure recorded on
the word (a reset, a reworded word or meaning, a part split off: each goes with a `measure`, which code dates,
`learner_record_write.last_measure_on`); after a measure only two new fails find it again.

Public interface:
    known_records(records) -> list[(record, DueWord)]        the lines whose clock reads, each with its word
    known_words(records) -> list[DueWord]                   the words alone
    stuck_finding(record, day, clock=None) -> Optional[LeechFinding]     whether this one word keeps failing
    find_signals(records, day) -> list[CodeSignal]          every pending signal, each with its subject
"""
from __future__ import annotations

from datetime import date
from typing import Final, List, Optional, Sequence, Tuple

from .learner_record_write import MEASURE_FIELD, WORD_FIELD, last_measure_on
from .learning_signal import MAX_FACTS_PER_KIND, CodeSignal, SignalKind, in_card_order
from .learning_signal_texts import leech_fact
from ...project_registry import RegistryRecord
from .word_leech import LeechFinding, leech_finding
from .word_schedule import DueWord, WordClock, clock_from_fields, out_of_rounds

_WORD: Final[str] = WORD_FIELD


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


def _leech_signals(records: Sequence[RegistryRecord], day: date) -> List[CodeSignal]:
    found: List[CodeSignal] = []
    for record in records:
        finding = stuck_finding(record, day)
        if finding is not None:
            word = (record.fields or {}).get(_WORD, "")
            found.append(CodeSignal(SignalKind.WORD_LEECH,
                                    leech_fact(record.record_id, word, finding.reason, finding.fails),
                                    subject=record.record_id))
        if len(found) == MAX_FACTS_PER_KIND:
            break
    return found


def find_signals(records: Sequence[RegistryRecord], day: date) -> List[CodeSignal]:
    """Every signal pending on the learner's `day` over the records of the words ledger (`records`)."""
    return list(in_card_order(_leech_signals(records, day)))
