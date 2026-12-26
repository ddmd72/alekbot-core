"""A call's task of no plan line that measures nothing, a talk or a situation played once more: it reaches the review as any
other, and a file needs no words due for its task to be read. Every value is invented."""
from datetime import datetime, timezone

import pytest

from src.domain.call_text_file import CallTextEntry
from src.domain.call_text_markdown import render_call_text_file
from src.domain.coaching.api import SittingLine
from src.domain.coaching_types.learning.call_measure import Measure
from src.domain.coaching_types.learning.kept_call import CallTask, opened_of, task_of, with_sheet, with_task
from src.domain.coaching_types.learning.lesson_sheet import OpenedSheet, parse_sheet
from src.domain.coaching_types.learning.tutor_call_review_texts import TASK_HEADING, with_must_say
from src.domain.coaching_types.learning.tutor_lesson_opening import LessonOpening

LINE = SittingLine("pln-3", 2, "u1", 1, "u1:l7")
TALK = CallTask("Toy situation", None)
TASKS = [TALK, CallTask("Toy sample", None, Measure.INTAKE), CallTask("Toy final task", None, Measure.UNIT),
         CallTask("Toy scene", None, practice=True), CallTask("Toy task", LINE),
         CallTask("Toy check", LINE, Measure.CHECK, ("CHK01",))]
SHEET = OpenedSheet("2027-03-08:learning:lesson:1", LINE, parse_sheet(
    {"call_gives": "Toy aim.", "situation": "Toy scene.", "settled": "Toy end.",
     "look_for": [{"id": "G01", "moment": "Toy moment."}]}, ("G01",)))


def _file(*entries):
    return render_call_text_file("Toy call", datetime(2025, 8, 10, 14, 5, tzinfo=timezone.utc), 60, "",
                                 [CallTextEntry(*e) for e in entries or [("a", "b")]])


@pytest.mark.parametrize("task", TASKS)
def test_every_task_reads_back_from_its_record_its_opening_and_its_file(task):
    assert CallTask.from_record(task.to_record()) == task
    opening = LessonOpening("vokabeln", (), task)
    assert LessonOpening.from_record(opening.to_record()) == opening
    assert task_of(with_task(_file(), task)) == task
    assert task_of(with_must_say(with_task(_file(), task), ())) == task         # as a file of before has it


def test_a_talk_has_a_field_of_its_own_that_a_revision_from_before_leaves_out():
    record = LessonOpening("vokabeln", (), TALK).to_record()
    assert record["talk"] == TALK.to_record() and "task" not in record
    assert LessonOpening.from_record({**record, "talk": CallTask("Toy task", LINE).to_record()}) is None


def test_a_file_with_a_sheet_or_with_nothing_names_no_task_and_a_heading_said_in_the_call_is_none():
    assert task_of(_file()) is None
    with_its_sheet = with_sheet(_file(), SHEET)
    assert task_of(with_its_sheet) is None and opened_of(with_its_sheet) == SHEET
    said = '- of no plan line: "Spoken marker"'
    assert task_of(_file(("", f"---\n\n{TASK_HEADING}\n\n{said}"))) is None     # one turn is one line of the file
    spoken = _file(("", "---"), ("", TASK_HEADING), ("", said), ("Learner marker", ""))
    assert task_of(spoken) is None and task_of(with_task(spoken, TALK)) == TALK
