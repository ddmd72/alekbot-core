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


# --- the projects specialist's proposals: a new project and a bind (design project_conversational_management.md) ------

from src.domain.exceptions import ProjectDraftRefused  # noqa: E402
from src.domain.project import AttachedModule, ProjectExecutionSetting  # noqa: E402
from src.domain.project_command import ProjectReply  # noqa: E402
from src.domain.project_draft import ProjectDraftSaved  # noqa: E402
from src.domain.project_draft_receipt import (  # noqa: E402
    button_label,
    draft_button_label,
    refusal_answer,
    saved_answer,
)
from src.domain.project_proposal import BindPayload, NewProjectPayload, ProposalChannel  # noqa: E402
from src.domain.user import PerformanceTier  # noqa: E402

CHANNEL = ProposalChannel(platform="slack", channel_id="C0PROJ1", channel_type="channel")
NEW_BRIEF = "Purpose: a herb bed by May.\nDone when: -\n"


def _new(channel=CHANNEL, ratio=0.5, cost_class="low") -> ProjectDraft:
    return ProjectDraft(
        user_id="u1", slug="herb-bed", kind=ProjectDraftKind.CREATE, origin=DraftOrigin.MODEL, reason="a result",
        generation=0, payload=NewProjectPayload(
            project_type="goal", brief=NEW_BRIEF, channel=channel, origin="slack:C0PROJ1",
            modules=[AttachedModule(name="catalogue", params={"kind": "plants", "fields": ["bed", "sown"]})],
            execution=ProjectExecutionSetting(provider="claude", tier=PerformanceTier.ECO, thinking_effort="low"),
            type_reason="It ends with the bed planted.", modules_reason="You track each plant.",
            model_reason="Routine notes need no large model.", cost_class=cost_class, ratio=ratio))


def _bind() -> ProjectDraft:
    return ProjectDraft(user_id="u1", slug="herb-bed", kind=ProjectDraftKind.BIND, origin=DraftOrigin.MODEL,
                        reason="You said this channel is for the herb bed.", generation=0,
                        payload=BindPayload(channel=CHANNEL, origin="slack:C0PROJ1"))


def test_a_new_project_files_its_brief_and_lists_each_choice_with_its_reason_and_cost():
    notice, command = render(draft_data(_new(), "ef56", "Brief"), strings)
    assert notice.text == NEW_BRIEF and notice.filename == "herb-bed-brief.md"
    assert notice.message.split("\n") == [
        strings(UIMessage.PROJECT_NEW_DRAFT_HERE).format(slug="herb-bed", heading="Brief"),
        "Type: goal. Why: It ends with the bed planted.",
        "Modules: catalogue:kind=plants,fields=bed,sown. Why: You track each plant.",
        "Model: claude · eco · low; cost low, x0.5 the price of your main setting. Why: Routine notes need no large "
        "model.",
    ]
    assert command == "`$project save ef56`"


def test_a_new_project_without_a_channel_or_a_price_says_so():
    notice, _ = render(draft_data(_new(channel=None, ratio=None, cost_class=None), "ef56", "Brief"), strings)
    lines = notice.message.split("\n")
    assert lines[0] == strings(UIMessage.PROJECT_NEW_DRAFT_NO_CHANNEL).format(slug="herb-bed", heading="Brief")
    assert "cost unknown, ? the price" in lines[3]


def test_a_new_project_with_no_module_says_none():
    draft = _new()
    draft.payload.modules = []
    notice, _ = render(draft_data(draft, "ef56", "Brief"), strings)
    assert notice.message.split("\n")[2] == "Modules: none. Why: You track each plant."


def test_a_bind_has_no_file_and_names_the_project_and_the_reason():
    notice, command = render(draft_data(_bind(), "gh78"), strings)
    assert notice.text == ""
    assert notice.message == strings(UIMessage.PROJECT_BIND_DRAFT).format(
        slug="herb-bed", reason="You said this channel is for the herb bed.")
    assert command == "`$project save gh78`"


@pytest.mark.parametrize("draft, label", [
    (_new(), UIMessage.PROJECT_CREATE_HERE_BUTTON), (_new(channel=None), UIMessage.PROJECT_CREATE_NO_CHANNEL_BUTTON),
    (_bind(), UIMessage.PROJECT_BIND_HERE_BUTTON), (_draft(), UIMessage.PROJECT_DRAFT_SAVE_BUTTON),
    (None, UIMessage.PROJECT_DRAFT_SAVE_BUTTON)])
def test_each_kind_has_its_button_label_from_the_draft_and_from_the_posted_data(draft, label):
    assert draft_button_label(draft) is label
    if draft is not None:
        data = draft_data(draft, "x")
        assert button_label(data["kind"], bool(data.get("channel", True))) is label


def test_a_kind_that_answers_itself_carries_its_reply_on_the_save_and_on_the_refusal():
    reply = ProjectReply.of(UIMessage.PROJECT_CREATED_NO_CHANNEL, slug="herb-bed", template="goal")
    assert saved_answer(ProjectDraftSaved(SaveOutcome.APPLIED, _new(), reply)) is reply
    assert refusal_answer(ProjectDraftRefused(SaveRefusal.STALE, _new(), reply)) is reply
    plain = ProjectDraftSaved(SaveOutcome.SAVED, _draft())
    assert saved_answer(plain) == saved_reply(SaveOutcome.SAVED, _draft())


@pytest.mark.parametrize("refusal, message", [
    (SaveRefusal.STALE, UIMessage.PROJECT_PROPOSAL_STALE), (SaveRefusal.NO_PROJECT, UIMessage.PROJECT_PROPOSAL_NO_PROJECT),
    (SaveRefusal.REJECTED, UIMessage.PROJECT_DRAFT_REJECTED), (SaveRefusal.UNAVAILABLE, UIMessage.PROJECT_DRAFT_UNAVAILABLE)])
def test_a_proposal_refused_without_a_reply_names_the_project(refusal, message):
    for draft in (_new(), _bind()):
        answer = refusal_answer(ProjectDraftRefused(refusal, draft))
        assert answer == ProjectReply.of(message, slug="herb-bed", part="")
        assert "{" not in answer.render(text)
