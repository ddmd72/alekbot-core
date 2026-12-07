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
])
def test_a_save_that_wrote_names_the_project_and_the_part(outcome, expected):
    assert saved_reply(_draft(heading="Brief")).render(text) == expected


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
        strings(UIMessage.PROJECT_NEW_DRAFT_HERE).format(slug="herb-bed", project="`herb-bed`", heading="Brief"),
        "Type: goal. Why: It ends with the bed planted.",
        "Modules: catalogue:kind=plants,fields=bed,sown. Why: You track each plant.",
        "Model: claude · eco · low; cost low, x0.5 the price of your main setting. Why: Routine notes need no large "
        "model.",
    ]
    assert command == "`$project save ef56`"


def test_a_new_project_without_a_channel_or_a_price_says_so():
    notice, _ = render(draft_data(_new(channel=None, ratio=None, cost_class=None), "ef56", "Brief"), strings)
    lines = notice.message.split("\n")
    assert lines[0] == strings(UIMessage.PROJECT_NEW_DRAFT_NO_CHANNEL).format(slug="herb-bed", project="`herb-bed`",
                                                                      heading="Brief")
    # An unknown ratio drops the ratio clause (PROJECT_RATIO_CLAUSE, f1ba9ea50) instead of showing "? the price".
    assert "; cost unknown. Why: " in lines[3] and "the price" not in lines[3] and "?" not in lines[3]


def test_a_new_project_with_no_module_says_none():
    draft = _new()
    draft.payload.modules = []
    notice, _ = render(draft_data(draft, "ef56", "Brief"), strings)
    assert notice.message.split("\n")[2] == "Modules: none. Why: You track each plant."


def test_a_bind_has_no_file_and_names_the_project_and_the_reason():
    notice, command = render(draft_data(_bind(), "gh78"), strings)
    assert notice.text == ""
    assert notice.message == strings(UIMessage.PROJECT_BIND_DRAFT).format(
        slug="herb-bed", project="`herb-bed`", reason="You said this channel is for the herb bed.")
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
    assert saved_answer(plain) == saved_reply(_draft())


@pytest.mark.parametrize("refusal, message", [
    (SaveRefusal.STALE, UIMessage.PROJECT_PROPOSAL_STALE), (SaveRefusal.NO_PROJECT, UIMessage.PROJECT_PROPOSAL_NO_PROJECT),
    (SaveRefusal.REJECTED, UIMessage.PROJECT_DRAFT_REJECTED), (SaveRefusal.UNAVAILABLE, UIMessage.PROJECT_DRAFT_UNAVAILABLE)])
def test_a_proposal_refused_without_a_reply_names_the_project(refusal, message):
    for draft in (_new(), _bind()):
        answer = refusal_answer(ProjectDraftRefused(refusal, draft))
        assert answer == ProjectReply.of(message, slug="herb-bed", part="")
        assert "{" not in answer.render(text)


# ------------------------------------------------------------------------------------------------ changes of a project

from src.domain.project_draft import FRESH_START  # noqa: E402
from src.domain.project_draft_receipt import (  # noqa: E402
    fresh_offered,
    option_allowed,
    option_id,
    split_option,
)
from src.domain.project_proposal import ModelPayload, ModulePayload, UnbindPayload  # noqa: E402

LEARN = AttachedModule(name="learning")
PEOPLE = AttachedModule(name="catalogue", params={"kind": "people", "fields": ["role"]})
OLD = ProjectExecutionSetting(provider="claude", tier=PerformanceTier.BALANCED, thinking_effort="medium")
NEW = ProjectExecutionSetting(provider="openai", tier=PerformanceTier.ECO)


def _change(kind: ProjectDraftKind, payload) -> ProjectDraft:
    return ProjectDraft(user_id="u1", slug="herb-bed", kind=kind, origin=DraftOrigin.MODEL, reason="You asked {so}.",
                        generation=2, payload=payload)


def _module(kind, module=LEARN, **over) -> ProjectDraft:
    return _change(kind, ModulePayload(module=module, expected=[PEOPLE], channel_id="C0PROJ1", origin="slack:C0PROJ1",
                                       **over))


def _model(fresh=True, cost_class="low", ratio=0.05) -> ProjectDraft:
    return _change(ProjectDraftKind.MODEL, ModelPayload(
        execution=NEW, previous=OLD, channel_id="C0PROJ1", origin="slack:C0PROJ1", trade_off="Shorter answers.",
        fresh_offered=fresh, cost_class=cost_class, ratio=ratio))


def _unbind() -> ProjectDraft:
    return _change(ProjectDraftKind.UNBIND, UnbindPayload(channel_id="C0PROJ1", origin="slack:C0PROJ1"))


def test_an_attach_has_no_file_and_names_the_module_and_the_reason():
    notice, command = render(draft_data(_module(ProjectDraftKind.ATTACH), "ab12"), strings)
    assert (notice.text, command) == ("", "`$project save ab12`")
    assert notice.message == strings(UIMessage.PROJECT_ATTACH_DRAFT).format(slug="herb-bed", module="learning",
                                                                             reason="You asked {so}.")


def test_a_detach_says_what_stays_and_what_goes_line_by_line():
    data = draft_data(_module(ProjectDraftKind.DETACH, files=["mistakes.md", "review.md"],
                              sections=["Recurring mistakes"]), "ab12")
    notice, _ = render(data, strings)
    lines = notice.message.split("\n")
    assert lines[0].startswith("Proposal for project `herb-bed`: remove the module `learning`. Why: You asked {so}.")
    assert lines[1] == "What stays: its files (`mistakes.md`, `review.md`), as plain files I no longer keep up."
    assert lines[2] == "What goes: its sections of the project's state (`Recurring mistakes`), at the next fold."
    nothing, _ = render(draft_data(_module(ProjectDraftKind.DETACH, module=PEOPLE, files=["people.md"]), "ab12"),
                        strings)
    assert "(none), at the next fold" in nothing.message


def test_a_model_switch_shows_both_models_the_cost_the_trade_off_and_the_one_time_cost():
    notice, _ = render(draft_data(_model(), "ab12"), strings)
    lines = notice.message.split("\n")
    assert lines[0].startswith("Proposal for project `herb-bed`: run it on openai · eco instead of claude · balanced · "
                               "medium; cost low, x0.05 the price of your main setting. Why: You asked {so}.")
    assert lines[1] == "What you trade: Shorter answers."
    assert lines[2].startswith("One-time cost: the first message on the new model reads")
    assert lines[3] == strings(UIMessage.PROJECT_MODEL_FRESH_LINE)
    plain, _ = render(draft_data(_model(fresh=False, cost_class=None, ratio=None), "ab12"), strings)
    # An unknown ratio drops the ratio clause (PROJECT_RATIO_CLAUSE, 1bba71518) instead of showing "? the price".
    first = plain.message.split("\n")[0]
    assert len(plain.message.split("\n")) == 3 and "; cost unknown. Why: You asked {so}." in first
    assert "the price" not in first and "?" not in first


def test_an_unbind_names_the_project_and_how_to_open_it_again():
    notice, _ = render(draft_data(_unbind(), "ab12"), strings)
    assert notice.text == "" and "`$project herb-bed` in another channel" in notice.message


@pytest.mark.parametrize("draft, label", [
    (_module(ProjectDraftKind.ATTACH), UIMessage.PROJECT_ATTACH_BUTTON),
    (_module(ProjectDraftKind.DETACH), UIMessage.PROJECT_DETACH_BUTTON),
    (_model(), UIMessage.PROJECT_SWITCH_BUTTON),
    (_unbind(), UIMessage.PROJECT_UNBIND_BUTTON),
])
def test_each_change_has_its_button_label(draft, label):
    assert draft_button_label(draft) is label
    assert button_label(draft_data(draft, "ab12")["kind"]) is label


def test_only_a_model_switch_offering_it_carries_the_fresh_button_and_its_option():
    assert fresh_offered(_model()) and not fresh_offered(_model(fresh=False)) and not fresh_offered(_unbind())
    assert not fresh_offered(None)
    message = save_button_message("herb-bed", "ab12", "Switch", "Switch and start fresh")
    assert [(o.id, o.label) for o in message.options] == [("ab12", "Switch"), ("ab12.fresh", "Switch and start fresh")]
    assert split_option("ab12.fresh") == ("ab12", FRESH_START) and split_option("ab12") == ("ab12", None)
    assert option_id("ab12") == "ab12"
    assert option_allowed(ProjectDraftKind.MODEL, FRESH_START) and option_allowed(ProjectDraftKind.ATTACH, None)
    assert not option_allowed(ProjectDraftKind.ATTACH, FRESH_START)
    assert not option_allowed(ProjectDraftKind.MODEL, "other")


def test_a_refused_change_names_the_project():
    reply = refusal_reply(SaveRefusal.STALE, _unbind())
    assert reply == ProjectReply.of(UIMessage.PROJECT_PROPOSAL_STALE, slug="herb-bed", part="")


# ------------------------------------------------------------------------------------- the close and the reopen

def _close_draft():
    from src.domain.project_proposal import ArchivePayload
    return ProjectDraft(user_id="u1", slug="garden-plan", kind=ProjectDraftKind.ARCHIVE, origin=DraftOrigin.MODEL,
                        reason="The bed is planted.", generation=2,
                        payload=ArchivePayload(outcome="reached", channel_id="C0PROJ2", origin="slack:C0PROJ2"))


def _reopen_draft():
    from src.domain.project_proposal import BindPayload, ProposalChannel
    channel = ProposalChannel(platform="slack", channel_id="C0PROJ1", channel_type="channel")
    return ProjectDraft(user_id="u1", slug="garden-plan", kind=ProjectDraftKind.BIND, origin=DraftOrigin.MODEL,
                        reason="This channel is for the garden.", generation=0,
                        payload=BindPayload(channel=channel, origin="slack:C0PROJ1", reopens=True))


def test_a_close_is_stored_by_its_kind_and_shows_its_outcome_and_a_close_button():
    from src.domain.project_draft_receipt import button_label, draft_button_label
    draft = _close_draft()
    assert ProjectDraft(**draft.model_dump()) == draft
    notice, command = render(draft_data(draft, "ab12"), strings)
    assert notice.text == "" and command == "`$project save ab12`"
    assert notice.message.split("\n") == [
        line.format(slug="garden-plan", project="`garden-plan`", outcome="reached", reason="The bed is planted.")
        for line in strings(UIMessage.PROJECT_CLOSE_DRAFT).split("\n")]
    assert draft_button_label(draft) is UIMessage.PROJECT_CLOSE_BUTTON is button_label("archive")


def test_a_bind_of_a_closed_project_is_shown_as_its_reopen():
    from src.domain.project_draft_receipt import button_label, draft_button_label
    data = draft_data(_reopen_draft(), "cd34")
    notice, _ = render(data, strings)
    assert notice.message == text(UIMessage.PROJECT_REOPEN_DRAFT,
                                  {"slug": "garden-plan", "project": "`garden-plan`",
                                   "reason": "This channel is for the garden."})
    assert draft_button_label(_reopen_draft()) is UIMessage.PROJECT_REOPEN_BUTTON
    assert button_label("bind", True, data["reopens"]) is UIMessage.PROJECT_REOPEN_BUTTON
    assert button_label("bind") is UIMessage.PROJECT_BIND_HERE_BUTTON


# --- names: the project as the owner knows it, and the rename -------------------------------------------------------

from src.domain.project_proposal import RenamePayload  # noqa: E402


def test_a_titled_project_is_named_title_first_and_a_new_ones_aliases_get_their_own_line():
    titled = _new().model_copy(update={"title": "Herb bed", "payload": _new().payload.model_copy(
        update={"title": "Herb bed", "aliases": ["herbs", "the bed"]})})
    notice, _ = render(draft_data(titled, "ef56", "Brief"), strings)
    lines = notice.message.split("\n")
    assert lines[0].startswith("Proposal: a new project Herb bed (`herb-bed`), with this channel as its workroom.")
    assert lines[-1] == "Also called: herbs, the bed"
    bind = _bind().model_copy(update={"title": "Herb bed"})
    notice, _ = render(draft_data(bind, "gh78"), strings)
    assert notice.message.startswith("Proposal: make this channel the workroom of your project Herb bed (`herb-bed`).")
    untitled, _ = render(draft_data(_bind(), "gh78"), strings)
    assert untitled.message.startswith("Proposal: make this channel the workroom of your project `herb-bed`.")
    assert "Also called" not in render(draft_data(_new(), "ef56", "Brief"), strings)[0].message


def _rename(aliases=("shed",)) -> ProjectDraft:
    return ProjectDraft(user_id="u1", slug="garden-shed", kind=ProjectDraftKind.RENAME, origin=DraftOrigin.MODEL,
                        reason="You call it the tool shed now.", generation=2, title="Garden shed",
                        payload=RenamePayload(title="Tool shed", aliases=list(aliases), previous_title="Garden shed",
                                              previous_aliases=["shed"], channel_id=None, origin="slack:D0DM1"))


def test_a_rename_shows_the_new_names_and_what_stays_with_a_rename_button():
    draft = _rename()
    assert ProjectDraft(**draft.model_dump()) == draft
    notice, command = render(draft_data(draft, "ab12"), strings)
    assert notice.text == "" and command == "`$project save ab12`"
    assert notice.message.split("\n") == [
        "Proposal: rename project Garden shed (`garden-shed`). Its title becomes «Tool shed»; the other names it "
        "answers to: shed. Why: You call it the tool shed now.",
        "Its id `garden-shed`, its files under `projects/garden-shed/` and its channel stay as they are. Nothing changes "
        "until you press «Rename» or paste the command that follows."]
    assert "the other names it answers to: none." in render(draft_data(_rename(()), "ab12"), strings)[0].message
    assert draft_button_label(draft) is UIMessage.PROJECT_RENAME_BUTTON is button_label("rename")


# --- the description on the cards, in every language -------------------------------------------------------------------

from src.locales import es, fr, uk  # noqa: E402

SHED_LINE = "A dry garden shed, standing and locking by June {soon}"     # braces: model text is never formatted


def _described_new() -> ProjectDraft:
    draft = _new()
    return draft.model_copy(update={"title": "Garden shed", "payload": draft.payload.model_copy(
        update={"title": "Garden shed", "description": SHED_LINE})})


def _described_rename(description=SHED_LINE, previous=None) -> ProjectDraft:
    draft = _rename()
    return draft.model_copy(update={"payload": draft.payload.model_copy(
        update={"description": description, "previous_description": previous})})


@pytest.mark.parametrize("locale", [en, uk, fr, es], ids=["en", "uk", "fr", "es"])
def test_the_new_project_and_the_rename_cards_show_the_description_in_every_language(locale):
    def local(message: UIMessage) -> str:
        return locale.UI_STRINGS[message.value]
    line = local(UIMessage.PROJECT_DESCRIPTION_LINE).format(description=SHED_LINE)
    assert SHED_LINE in line and line != SHED_LINE

    created, _ = render(draft_data(_described_new(), "ef56", "Brief"), local)
    assert created.message.split("\n")[-1] == line and created.text == NEW_BRIEF

    renamed, _ = render(draft_data(_described_rename(), "ab12"), local)
    lines = renamed.message.split("\n")
    head = local(UIMessage.PROJECT_RENAME_DRAFT).split("\n")
    assert len(lines) == len(head) + 1 and lines[1] == line           # after the new names, before what stays


def test_a_card_shows_no_description_line_where_there_is_none_or_it_does_not_change():
    plain, _ = render(draft_data(_new(), "ef56", "Brief"), strings)
    kept, _ = render(draft_data(_described_rename(previous=SHED_LINE), "ab12"), strings)
    old, _ = render(draft_data(_rename(), "ab12"), strings)          # a draft stored before descriptions
    for notice in (plain, kept, old):
        assert "Description:" not in notice.message
    assert draft_data(_described_new(), "ef56", "Brief")["description"] == SHED_LINE


# --- the mode ------------------------------------------------------------------------------------------------------------

from src.domain.project_proposal import ModePayload  # noqa: E402


def test_a_new_project_shows_its_mode_line_and_a_mode_change_its_button():
    new = _new()
    new = new.model_copy(update={"payload": new.payload.model_copy(
        update={"mode": "goal-shaping", "mode_reason": "The shed is not specified yet."})})
    notice, _ = render(draft_data(new, "ab12"), strings)
    # The mode line (PROJECT_NEW_MODE_LINE) follows the type line, before the modules.
    assert notice.message.split("\n")[1:4] == ["Type: goal. Why: It ends with the bed planted.",
                                               "Mode: goal-shaping. Why: The shed is not specified yet.",
                                               "Modules: catalogue:kind=plants,fields=bed,sown. Why: You track each plant."]
    change = ProjectDraft(user_id="u1", slug="herb-bed", kind=ProjectDraftKind.MODE, origin=DraftOrigin.MODEL,
                          reason="The result is now checkable.", generation=1,
                          payload=ModePayload(mode="goal-dispatcher", previous="goal-shaping", channel_id="C0PROJ2",
                                              origin="slack:C0PROJ2"))
    assert ProjectDraft(**change.model_dump()) == change
    notice, command = render(draft_data(change, "cd34"), strings)
    assert command == "`$project save cd34`"
    assert notice.message.split("\n")[0] == ("Proposal: run project `herb-bed` in mode `goal-dispatcher` from now on, "
                                              "instead of `goal-shaping`. Why: The result is now checkable.")
    assert draft_button_label(change) is UIMessage.PROJECT_MODE_BUTTON is button_label("mode")



@pytest.mark.parametrize("previous, message", [
    ("goal-shaping", UIMessage.PROJECT_MODE_DRAFT), (None, UIMessage.PROJECT_MODE_DRAFT_FIRST)])
def test_a_mode_proposal_has_one_text_per_previous_mode(previous, message):
    from src.domain.project_proposal import ModePayload
    change = ProjectDraft(user_id="u1", slug="herb-bed", kind=ProjectDraftKind.MODE, origin=DraftOrigin.MODEL,
                          reason="The result is now checkable.", generation=1,
                          payload=ModePayload(mode="goal-dispatcher", previous=previous, channel_id="C0PROJ2",
                                              origin="slack:C0PROJ2"))
    notice, _ = render(draft_data(change, "cd34"), strings)
    fields = {"project": "`herb-bed`", "mode": "goal-dispatcher", "current": previous or "",
              "reason": "The result is now checkable."}
    assert notice.message.split("\n")[0] == strings(message).split("\n")[0].format(**fields)


# ------------------------------------------------------------------------------------- subprojects (SP7)

def _structure(kind: ProjectDraftKind = ProjectDraftKind.RESTRUCTURE) -> ProjectDraft:
    from src.domain.project_proposal import CloseSpec, MoveSpec, OpenSpec, StaySpec, StructurePayload
    from src.domain.subproject import SubprojectSummary
    payload = StructurePayload(
        opens=[OpenSpec(id="S1", title="Garden shed", aliases=["shed"], description="A dry garden shed, felt 10 m2",
                        template="goal", mode="goal-dispatcher", mode_reason="The way to the shed is clear.",
                        brief="Purpose: a dry shed.", replaces=None)],
        closes=[CloseSpec(id="S2", outcome="dropped", summary=SubprojectSummary(
            done="Two beds dug.", result="Soil tested.", ending="The family chose another plan."))],
        moves=[MoveSpec(item="T3", source="", target="S1", target_heading="Notes", new_item="N1",
                        line="T3 · garden shed · topics/garden-shed.md", line_digest="d")],
        stays=[StaySpec(item="RC1", source="", reason="a goal has no place for recurring checks")],
        children_digest="x", channel_id="C0PROJ1", origin="slack:C0PROJ1")
    return ProjectDraft(user_id="u1", slug="oak-street", kind=kind, origin=DraftOrigin.MODEL,
                        reason="The shed is a goal of its own.", generation=2, payload=payload,
                        title="Home at 12 Oak Street")


def test_a_structure_proposal_shows_each_part_move_and_stay_and_its_button():
    notice, command = render(draft_data(_structure(), "k7"), strings)
    lines = notice.message.split("\n")
    assert lines[0] == ("Proposal: change the parts of project Home at 12 Oak Street (`oak-street`). Why: The shed is a "
                        "goal of its own.")
    assert lines[1:5] == [
        "Open S1 · Garden shed — goal, goal-dispatcher — The way to the shed is clear.",
        "Its purpose, the one line (at most 150 characters) I will see for this part: A dry garden shed, felt 10 m2",
        "Its Brief: Purpose: a dry shed.",
        "Close S2 as `dropped`"]
    assert lines[5:8] == ["Done: Two beds dug.", "Came of it: Soil tested.", "Ended: The family chose another plan."]
    assert lines[8:10] == ["T3 · garden shed · topics/garden-shed.md → S1",
                           "RC1 stays: a goal has no place for recurring checks"]
    assert lines[10] == "Nothing changes until you press «Restructure» or paste the command that follows."
    assert command == "`$project save k7`"


@pytest.mark.parametrize("kind, label", [(ProjectDraftKind.SUBPROJECT, "Open subproject"),
                                          (ProjectDraftKind.RESTRUCTURE, "Restructure"),
                                          (ProjectDraftKind.CLOSE_SUBPROJECT, "Close subproject")])
def test_each_structure_kind_has_its_button(kind, label):
    from src.domain.project_draft_receipt import draft_button_label
    assert strings(draft_button_label(_structure(kind))) == label
    assert all(en.UI_STRINGS[m.value] and uk.UI_STRINGS[m.value] and fr.UI_STRINGS[m.value] and es.UI_STRINGS[m.value]
               for m in (UIMessage.PROJECT_STRUCTURE_DRAFT, UIMessage.PROJECT_STRUCTURE_SAVED))


def test_a_move_to_the_project_names_the_project():
    draft = _structure()
    draft.payload.moves[0] = draft.payload.moves[0].model_copy(update={"source": "S1", "target": ""})
    notice, _ = render(draft_data(draft, "k7"), strings)
    assert "T3 · garden shed · topics/garden-shed.md → the project" in notice.message
