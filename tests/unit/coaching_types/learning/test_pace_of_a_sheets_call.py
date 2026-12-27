"""The pace part of a sent call's file, whatever part code writes under it (`call_pace.py`, `kept_call.py`,
COACHING_PLATFORM_RFC §5.6.2). Every value is invented."""
from datetime import datetime, timezone

import pytest

from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import render_call_text_file
from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning.call_pace import PACE_HEADING, PaceTold, pace_kept, with_pace
from src.domain.coaching_types.learning.kept_call import CallTask, opened_of, task_of, with_sheet, with_task
from src.domain.coaching_types.learning.lesson_sheet import LookFor, OpenedSheet, Sheet
from src.domain.coaching_types.learning.tutor_call_block import MustSayWord
from src.domain.coaching_types.learning.tutor_call_review_texts import with_must_say
from src.domain.voice_pace import VoicePace

TOLD = PaceTold("toy words of the pace", VoicePace.SLOW)
LINE = SittingLine("plan-1", 1, "u1", 1, "u1:l1")
SHEET = OpenedSheet("2027-03-08:learning:lesson:1", LINE, Sheet("Toy aim.", "Toy scene.", "Toy end.", (LookFor("G01", "Toy moment."),)))
TASK, WORDS = CallTask("Toy talk", None), (MustSayWord("W1", "toy one", "toy meaning"),)


def _file(told, sheet=None, task=None, words=(), said="Toy line one"):
    text = render_call_text_file("Toy call", datetime(2027, 3, 8, tzinfo=timezone.utc), 60, "", [CallTextEntry(said, "Toy answer")])
    text = with_task(with_sheet(with_pace(text, told), sheet), task)
    return with_must_say(text, words) if words else text


@pytest.mark.parametrize("sheet, task, words", [(SHEET, None, ()), (None, TASK, ()), (None, TASK, WORDS), (None, None, ()),
                                                (None, None, WORDS)], ids=["sheet", "task", "older", "nothing", "words-alone"])
def test_the_pace_is_read_back_and_every_part_under_it_as_well(sheet, task, words):
    kept = _file(TOLD, sheet, task, words)
    assert (pace_kept(kept), opened_of(kept), task_of(kept)) == (TOLD, sheet, task)
    assert pace_kept(_file(None, sheet, task, words)) is None


def test_the_same_words_said_in_the_call_are_no_pace():
    words = f'\n---\n\n{PACE_HEADING}\n\n- "toy words"\n'
    assert pace_kept(_file(None, SHEET, said=words)) is None and pace_kept(_file(TOLD, SHEET, said=words)) == TOLD
