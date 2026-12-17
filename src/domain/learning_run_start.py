"""What a Learning project's files say at the start of a run (`services.learning_signal_reader`). Pure: stdlib and domain.

The reader reads the learner's files once per run and hands the playbook pilot this one value: the code signals pending
(`learning_signal_finders`) and whether the latest lesson is still open (owner 2026-12-17: the lesson card reaches the
bot on every owner turn of an unclosed lesson). There is no lesson record: the latest lesson is the group of phrases
words.md holds (`topic_map.latest_lesson`), and it is closed once journal.md holds the row code wrote when its sheet was
sent (`learner_record_write.lesson_closed`). Nothing is stored here.

Public interface:
    LearningRunStart(signals=(), lesson_open=None)
    lesson_open(words, words_text, journal, journal_text) -> bool
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

from .learner_record_write import lesson_closed
from .learning_signal import CodeSignal
from .project_template import LedgerFile
from .topic_map import latest_lesson, read_phrases


@dataclass(frozen=True)
class LearningRunStart:
    """The run-start read of a Learning project: its pending code signals, and whether its latest lesson is open (None:
    not known, a failed read included, which places no lesson card)."""
    signals: Tuple[CodeSignal, ...] = ()
    lesson_open: Optional[bool] = None


def lesson_open(words: LedgerFile, words_text: str, journal: Optional[LedgerFile], journal_text: str) -> bool:
    """Whether the latest lesson of `words_text` (words.md) is open: there is one and `journal_text` (journal.md) holds
    no closing row for it. No lesson phrase: False."""
    lesson = latest_lesson(read_phrases(words, words_text))
    if lesson is None:
        return False
    return not lesson_closed(journal, journal_text, lesson.block_id, lesson.day)
