"""The header of a draft event's turn tells the model the owner has already seen code's receipt, so its answer is a
follow-up: a marker, no restating, only what the change means for the work. The act is named per value: a save (by its
button or by `$project save`, one path) or a command."""
import pytest

from src.domain.project_draft import ProjectDraftKind
from src.domain.project_draft_event import DraftEventResult
from src.domain.project_draft_event_texts import render_event_header

MARKER = ("open with a short follow-up marker in the language of this conversation (the equivalent of "
          "\"Update:\")")
COMMAND = "`$project mode area-standard`"


@pytest.mark.parametrize("kind", list(ProjectDraftKind))
def test_a_done_save_header_makes_the_answer_a_follow_up_of_the_receipt(kind):
    header = render_event_header(kind, "harbor-notes", "ab12", DraftEventResult.DONE)
    assert MARKER in header
    assert "do not repeat what the receipt said" in header
    assert "say only what the change means for the project's work and what it affects" in header
    assert "within moments of his save" in header
    assert "agreed before his save" in header
    assert "by its button or by `$project save`" in header
    assert "press" not in header
    assert "what to do next and" not in header


def test_a_done_command_header_makes_the_answer_a_follow_up_of_the_receipt():
    header = render_event_header(ProjectDraftKind.MODE, "harbor-notes", "n1", DraftEventResult.DONE, COMMAND)
    assert MARKER in header
    assert "do not repeat what the receipt said" in header
    assert "within moments of the command" in header
    assert "agreed before the command" in header
    assert "press" not in header and "his save" not in header


@pytest.mark.parametrize("kind", [ProjectDraftKind.MODE, ProjectDraftKind.RULES, ProjectDraftKind.ATTACH])
def test_a_refused_save_header_has_its_own_follow_up_sentence(kind):
    header = render_event_header(kind, "harbor-notes", "ab12", DraftEventResult.REFUSED)
    assert MARKER in header
    assert "within moments of his save" in header
    assert "do not repeat the reply" in header
    assert "what the refusal means for the project's work and for the step the two of you had agreed" in header
    assert "what he can do about it" not in header
    assert "do not repeat what the receipt said" not in header
    assert "press" not in header


@pytest.mark.parametrize("kind", [ProjectDraftKind.MODE, ProjectDraftKind.RULES])
def test_a_refused_save_header_claims_no_approval_but_keeps_where_further_changes_go(kind):
    header = render_event_header(kind, "harbor-notes", "ab12", DraftEventResult.REFUSED)
    assert "approved" not in header
    assert header.endswith("do not describe such a change as made or agreed.")
    done = render_event_header(kind, "harbor-notes", "ab12", DraftEventResult.DONE)
    assert "His save approved this one proposal and nothing more." in done
