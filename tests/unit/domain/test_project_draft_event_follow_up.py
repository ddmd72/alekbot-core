"""The header of a draft event's turn tells the model the owner has already seen code's receipt, so its answer is a
follow-up: a marker, no restating, only what the change means for the work."""
import pytest

from src.domain.project_draft import ProjectDraftKind
from src.domain.project_draft_event import DraftEventResult
from src.domain.project_draft_event_texts import render_event_header

FOLLOW_UP = ("open with a short follow-up marker in the language of this conversation (the equivalent of "
             "\"Update:\")")


@pytest.mark.parametrize("kind", list(ProjectDraftKind))
def test_a_done_press_header_makes_the_answer_a_follow_up_of_the_receipt(kind):
    header = render_event_header(kind, "harbor-notes", "ab12", DraftEventResult.DONE)
    assert FOLLOW_UP in header
    assert "do not repeat what the receipt said" in header
    assert "what the change means for the project's work" in header


def test_a_done_command_header_makes_the_answer_a_follow_up_of_the_receipt():
    header = render_event_header(ProjectDraftKind.MODE, "harbor-notes", "n1", DraftEventResult.DONE,
                                 "`$project mode area-standard`")
    assert FOLLOW_UP in header
    assert "do not repeat what the receipt said" in header
    assert "the press" not in header.split("His command is in force.")[1]


def test_a_refused_save_header_has_its_own_follow_up_sentence():
    header = render_event_header(ProjectDraftKind.MODE, "harbor-notes", "ab12", DraftEventResult.REFUSED)
    assert FOLLOW_UP in header
    assert "do not repeat the reason the reply gives" in header
    assert "do not repeat what the receipt said" not in header
