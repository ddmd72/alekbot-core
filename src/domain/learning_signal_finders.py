"""What code counts in a learner's files to find a Learning code signal (`learning_signal`;
`decisions/learning_run_start_signals.md`). Pure: stdlib and domain.

`find_signals` is the one seam: every signal pending for a project on a learner's day, read from the learner's files
alone, each carrying its subject, by the order of `learning_signal.SIGNAL_CARDS`, at most `MAX_FACTS_PER_KIND` of one
kind (the first in file order; the rest are found once those close). A new kind adds one finder here, and the input it
reads when it needs another file. Nothing is stored: a fact is pending while its cause is in the files and closes when
the files show it handled, so a fact the run did not take up is simply found again on the next run.

Two kinds. The leech (`word_leech.leech_finding`, its thresholds): a word of `words.md` that keeps failing. It
closes when the word is handled as the file shows it: parked or dropped (out of the rounds), or any measure recorded on
the word (a reset, a reworded word or meaning, a part split off: each goes with a `measure`, which code dates,
`learner_record_write.last_measure_on`); after a measure only two new fails find it again.
The target-stuck (`target_stuck.stuck_finding`): a grammar form or a sound of the course map whose latest states are
the threshold's rounds in a row of another_round. It reads the parsed map (`course_map`, None when the project has none
or it was not read: no such fact), the items in file order. It closes when any state is written on the item after the
counting round, and comes back after as many further rounds as its threshold.

Public interface:
    known_words(records) -> list[DueWord]                   the words whose clock reads (the round's input too)
    find_signals(records, day, course_map=None) -> list[CodeSignal]   every pending signal, each with its subject
"""
from __future__ import annotations

from datetime import date
from typing import Final, List, Optional, Sequence

from .course_map import CourseMap
from .learner_record_write import MEASURE_FIELD, WORD_FIELD, last_measure_on
from .learning_clock_texts import leech_fact
from .learning_signal import MAX_FACTS_PER_KIND, CodeSignal, SignalKind, in_card_order
from .learning_signal_texts import target_stuck_fact
from .project_registry import RegistryRecord
from .target_stuck import stuck_finding
from .word_leech import leech_finding
from .word_schedule import DueWord, clock_from_fields, out_of_rounds

_WORD: Final[str] = WORD_FIELD


def known_words(records: Sequence[RegistryRecord]) -> List[DueWord]:
    """The words of the words ledger whose clock reads, in file order; a line that does not parse is left out."""
    known: List[DueWord] = []
    for record in records:
        clock = clock_from_fields(record.fields) if record.fields is not None else None
        if clock is not None and record.fields is not None:
            known.append(DueWord(record.record_id, record.fields.get(_WORD, ""), clock))
    return known


def _leech_signals(records: Sequence[RegistryRecord], day: date) -> List[CodeSignal]:
    found: List[CodeSignal] = []
    for record in records:
        fields = record.fields
        clock = clock_from_fields(fields) if fields is not None else None
        if fields is None or clock is None or out_of_rounds(clock, day):
            continue
        handled = last_measure_on(fields.get(MEASURE_FIELD, ""), day)
        finding = leech_finding(clock.added, clock.history, last_measure_on=handled)
        if finding is not None:
            found.append(CodeSignal(SignalKind.WORD_LEECH,
                                    leech_fact(record.record_id, fields.get(_WORD, ""), finding.reason,
                                               finding.fails),
                                    subject=record.record_id))
        if len(found) == MAX_FACTS_PER_KIND:
            break
    return found


def _target_stuck_signals(course_map: CourseMap) -> List[CodeSignal]:
    found: List[CodeSignal] = []
    for part in course_map.parts:
        for item in part.items:
            finding = stuck_finding(item)
            if finding is not None:
                found.append(CodeSignal(SignalKind.TARGET_STUCK, target_stuck_fact(item.item_id, item.text, finding),
                                        subject=item.item_id))
            if len(found) == MAX_FACTS_PER_KIND:
                return found
    return found


def find_signals(records: Sequence[RegistryRecord], day: date,
                 course_map: Optional[CourseMap] = None) -> List[CodeSignal]:
    """Every signal pending on the learner's `day` over the records of the words ledger (`records`) and the course map
    (`course_map`, None: no target-stuck fact)."""
    stuck = _target_stuck_signals(course_map) if course_map is not None else []
    return list(in_card_order([*_leech_signals(records, day), *stuck]))
