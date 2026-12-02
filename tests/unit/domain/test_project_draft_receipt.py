"""What the owner is shown for a project draft (today's kinds: the owner texts) and for the save (decision `project_owner_texts_by_draft.md`): the
exact text as a file, the header by who drafted it, the reason line, the command, the Save button, and the answers of a
save."""
import pytest

from src.domain.project_draft import DraftOrigin, ProjectDraft, ProjectDraftKind, SaveOutcome, SaveRefusal
from src.domain.project_draft_receipt import (
    PROJECT_DRAFT_SAVE_KIND,
    draft_data,
    refusal_reply,
    render,
    save_button_message,
    saved_reply,
)
from src.domain.project_owner_text import OwnerTextPayload
from src.domain.ui_messages import UIMessage
from src.locales import en

BRIEF_TEXT = "Purpose: ship the garden plan.\nOut of scope: the shed {and} its roof.\n"


def strings(message: UIMessage) -> str:
    return en.UI_STRINGS[message.value]


def text(message: UIMessage, fields) -> str:
    return strings(message).format(**fields)


def _draft(kind: ProjectDraftKind = ProjectDraftKind.BRIEF, origin: DraftOrigin = DraftOrigin.MODEL,
           heading: str = "Standard") -> ProjectDraft:
    return ProjectDraft(user_id="u1", slug="garden-plan", kind=kind, reason="You said the shed waits {until} spring.",
                        origin=origin, generation=3, payload=OwnerTextPayload(text=BRIEF_TEXT, base="0", heading=heading))


def test_a_turn_draft_files_the_text_byte_for_byte_and_returns_the_command_alone():
    notice, command = render(draft_data(_draft(), "ab12"), strings)
    assert notice.text == BRIEF_TEXT and notice.content == BRIEF_TEXT.encode("utf-8")
    assert notice.filename == "garden-plan-brief.md"
    header, reason = notice.message.split("\n")
    assert header == strings(UIMessage.PROJECT_TEXT_DRAFT_TURN).format(slug="garden-plan", part="section Standard")
    assert reason == "Why: You said the shed waits {until} spring."
    assert command == "`$project save ab12`"


def test_a_fold_draft_of_the_rules_says_the_fold_proposes_it():
    notice, _ = render(draft_data(_draft(ProjectDraftKind.RULES, DraftOrigin.FOLD), "cd34"), strings)
    assert notice.filename == "garden-plan-rules.md"
    assert notice.message.split("\n")[0] == strings(UIMessage.PROJECT_TEXT_DRAFT_FOLD).format(
        slug="garden-plan", part="rules (rules.md)")


def test_the_save_button_carries_the_project_and_the_code():
    message = save_button_message("garden-plan", "ab12", "Save")
    assert message.prompt == "`$project save ab12`"
    assert (message.binding.kind, message.binding.id) == (PROJECT_DRAFT_SAVE_KIND, "garden-plan")
    assert [(o.id, o.label) for o in message.options] == [("ab12", "Save")]


@pytest.mark.parametrize("outcome,expected", [
    (SaveOutcome.SAVED, "Saved: the section Brief of project `garden-plan` is in force from your next message."),
    (SaveOutcome.SAVED_NEXT_FOLD, "Saved in the files of project `garden-plan`: the section Brief. The project is "
                                  "being folded right now, so I follow the new text once that is done."),
])
def test_a_save_that_wrote_names_the_project_and_the_part(outcome, expected):
    assert saved_reply(outcome, _draft(heading="Brief")).render(text) == expected


@pytest.mark.parametrize("refusal", list(SaveRefusal))
def test_every_refusal_renders_with_or_without_a_draft(refusal):
    with_draft = refusal_reply(refusal, _draft(ProjectDraftKind.RULES)).render(text)
    without = refusal_reply(refusal, None).render(text)
    assert with_draft and without and "{" not in with_draft and "{" not in without
    if refusal in (SaveRefusal.STALE, SaveRefusal.NO_PROJECT):
        assert "garden-plan" in with_draft
    if refusal is SaveRefusal.STALE:
        assert "rules (rules.md)" in with_draft


def test_the_item_data_names_the_kind_and_carries_the_payload():
    assert draft_data(_draft(ProjectDraftKind.RULES), "ab12") == {
        "slug": "garden-plan", "kind": "rules", "origin": "model", "reason": "You said the shed waits {until} spring.",
        "code": "ab12", "text": BRIEF_TEXT, "heading": "Standard"}
