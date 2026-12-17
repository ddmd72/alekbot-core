"""What code counts in a learner's files to raise a Learning code signal (`learning_signal`;
`decisions/learning_run_start_signals.md`). Pure: stdlib and domain.

`find_signals` is the one seam: every signal code finds for a project on a learner's day, each carrying its subject, in
the order a run reads them (`learning_signal.take_signals` cuts them by priority later). A new kind adds its finding
here. Each kind owns its re-raise rule, read from the project's raises (`Project.clock`); the store then refuses a
raise whose key it holds (`<kind>:<subject>:<day>`), so one fact is raised once a day whatever is found.

Today one kind: the leech (`word_leech.leech_finding`, its thresholds and its re-raise rule: two new fails after the
last raise of the word). A parked or dropped word raises nothing: its measure is in force.

Public interface:
    known_words(records) -> list[DueWord]                   the words whose clock reads (the round's input too)
    find_signals(words, clock, day) -> list[CodeSignal]     every signal found, each with its subject
"""
from __future__ import annotations

from datetime import date
from typing import Final, List, Optional, Sequence

from .learning_clock_state import LearningClockState
from .learning_clock_texts import leech_fact
from .learning_signal import CodeSignal, SignalKind
from .project_registry import RegistryRecord
from .word_leech import leech_finding
from .word_schedule import DueWord, clock_from_fields, out_of_rounds

_WORD_FIELD: Final[str] = "word"


def known_words(records: Sequence[RegistryRecord]) -> List[DueWord]:
    """The words of the words ledger whose clock reads, in file order; a line that does not parse is left out."""
    known: List[DueWord] = []
    for record in records:
        clock = clock_from_fields(record.fields) if record.fields is not None else None
        if clock is not None and record.fields is not None:
            known.append(DueWord(record.record_id, record.fields.get(_WORD_FIELD, ""), clock))
    return known


def _leech_signals(words: Sequence[DueWord], clock: Optional[LearningClockState], day: date) -> List[CodeSignal]:
    found: List[CodeSignal] = []
    for word in words:
        if out_of_rounds(word.clock, day):
            continue
        last = clock.last_raise(SignalKind.WORD_LEECH.value, word.record_id) if clock is not None else None
        finding = leech_finding(word.clock.added, word.clock.history, last_raised_on=last)
        if finding is not None:
            found.append(CodeSignal(SignalKind.WORD_LEECH,
                                    leech_fact(word.record_id, word.word, finding.reason, finding.fails),
                                    subject=word.record_id))
    return found


def find_signals(words: Sequence[DueWord], clock: Optional[LearningClockState], day: date) -> List[CodeSignal]:
    """Every signal code finds on `day` over the learner's words, given the project's raises so far (`clock`)."""
    return _leech_signals(words, clock, day)
