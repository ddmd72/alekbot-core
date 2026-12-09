"""The turn after a project draft's save, as the domain decides it (`src/domain/project_draft_event.py`,
`project_draft_event_texts.py`): which saves get one, where it runs, what it says changed, the frame history keeps and the
keyed header the model reads."""
import pytest

from src.domain.project_draft import ProjectDraftKind, SaveOutcome, SaveRefusal
from src.domain.project_draft_event import (
    EVENT_KINDS,
    DraftEventResult,
    ProjectDraftEvent,
    change_lines,
    draft_event,
    draft_event_frame,
    draft_event_label,
    emits_on_refusal,
    emits_on_save,
)
from src.domain.project_draft_event_texts import render_event_header
from tests.support.project_draft_events import HERE, SLUG, USER, draft

ALL = list(ProjectDraftKind)


@pytest.mark.parametrize("kind", ALL)
def test_every_kind_but_unbind_and_close_gets_its_turn_and_no_save_with_an_option_does(kind):
    expected = kind not in (ProjectDraftKind.UNBIND, ProjectDraftKind.ARCHIVE)
    assert (kind in EVENT_KINDS, emits_on_save(kind, None), emits_on_save(kind, "fresh")) == (
        expected, expected, False)


@pytest.mark.parametrize("reason, told", [
    (SaveRefusal.STALE, False), (SaveRefusal.NO_PROJECT, True), (SaveRefusal.REJECTED, True),
    (SaveRefusal.UNAVAILABLE, False), (SaveRefusal.NOT_FOUND, False),
])
def test_only_a_final_refusal_gets_its_turn(reason, told):
    assert emits_on_refusal(ProjectDraftKind.ATTACH, reason, None) is told
    assert emits_on_refusal(ProjectDraftKind.ARCHIVE, reason, None) is False
    assert emits_on_refusal(ProjectDraftKind.MODEL, reason, "fresh") is False


@pytest.mark.parametrize("kind, here, reopens, line", [
    (ProjectDraftKind.CREATE, True, False,
     "Project garden-shed was created: type goal; modules: catalogue:kind=tools; model: openai · eco · low; this "
     "channel is its workroom."),
    (ProjectDraftKind.CREATE, False, False,
     "Project garden-shed was created: type goal; modules: catalogue:kind=tools; model: openai · eco · low; it has no "
     "channel yet."),
    (ProjectDraftKind.BIND, True, False, "This channel is now the workroom of project garden-shed."),
    (ProjectDraftKind.BIND, True, True,
     "This channel is now the workroom of project garden-shed; the project was closed and is open again."),
    (ProjectDraftKind.ATTACH, True, False, "Module catalogue:kind=tools is attached to project garden-shed."),
    (ProjectDraftKind.DETACH, True, False,
     "Module catalogue:kind=tools is removed from project garden-shed; its files stay as plain files and its sections "
     "leave the state at the next fold."),
    (ProjectDraftKind.MODEL, True, False,
     "Project garden-shed runs on openai · eco · low instead of claude · balanced · medium, from now on."),
    (ProjectDraftKind.BRIEF, True, False,
     "Project garden-shed: the drafted Brief text is saved, in force from now on."),
    (ProjectDraftKind.RULES, True, False,
     "Project garden-shed: the drafted rules text is saved, in force from now on."),
    (ProjectDraftKind.UNBIND, True, False, "The unbind proposal of project garden-shed was saved."),
    (ProjectDraftKind.RENAME, True, False,
     "Project garden-shed is now called Garden shed; its other names: shed. Its id, files and channel are unchanged."),
])
def test_a_done_save_says_what_changed_in_code_built_lines(kind, here, reopens, line):
    outcome = SaveOutcome.SAVED.value if kind in (ProjectDraftKind.BRIEF, ProjectDraftKind.RULES) else "applied"
    assert change_lines(draft(kind, here=here, reopens=reopens), DraftEventResult.DONE, outcome) == [line]


def test_a_refused_save_says_nothing_changed_and_why():
    assert change_lines(draft(ProjectDraftKind.ATTACH), DraftEventResult.REFUSED, "stale") == [
        "Nothing changed: the save of this proposal was refused (stale)."]


@pytest.mark.parametrize("kind, here, place", [
    (ProjectDraftKind.CREATE, True, ("slack", "C0SHED1")),
    (ProjectDraftKind.CREATE, False, ("slack", "D0ALEX1")),
    (ProjectDraftKind.MODEL, True, ("slack", "C0SHED1")),
    (ProjectDraftKind.BRIEF, True, None),          # an owner text has no place: the project's workroom
])
def test_the_turn_runs_where_the_proposal_was_made(kind, here, place):
    event = draft_event(draft(kind, here=here), "ab12", DraftEventResult.DONE, "applied", "Done.")
    assert event.place() == place


@pytest.mark.parametrize("channel", ["slack", "slack:", ":C0SHED1", ""])
def test_a_place_that_does_not_parse_is_the_workroom(channel):
    event = ProjectDraftEvent(user_id=USER, code="ab12", kind=ProjectDraftKind.ATTACH, slug=SLUG,
                              result=DraftEventResult.DONE, outcome="applied", channel=channel)
    assert event.place() is None


def test_the_event_carries_the_reply_the_model_for_a_done_switch_and_one_key_per_draft_and_outcome():
    done = draft_event(draft(ProjectDraftKind.MODEL), "ab12", DraftEventResult.DONE, "applied", "Switched.")
    refused = draft_event(draft(ProjectDraftKind.MODEL), "ab12", DraftEventResult.REFUSED, "stale", "Not done.")
    assert (done.user_id, done.code, done.kind, done.slug, done.channel, done.reply, done.model) == (
        USER, "ab12", ProjectDraftKind.MODEL, SLUG, HERE, "Switched.", "openai · eco · low")
    assert refused.model is None
    assert done.key == "project_draft_event:usr-1:ab12:done:applied"
    assert refused.key == "project_draft_event:usr-1:ab12:refused:stale"
    assert ProjectDraftEvent.model_validate(done.model_dump(mode="json")) == done


def test_the_frame_is_a_bare_system_line_naming_the_press():
    label = draft_event_label(SLUG, "ab12", ProjectDraftKind.ATTACH, DraftEventResult.DONE)
    assert label == "project garden-shed — the owner pressed Save on proposal ab12 (attach): done"
    assert draft_event_frame(SLUG, "ab12", ProjectDraftKind.ATTACH, DraftEventResult.DONE) == f"[System: {label}]"
    with pytest.raises(ValueError):
        draft_event_frame("Garden Shed]", "ab12", ProjectDraftKind.ATTACH, DraftEventResult.DONE)


def test_the_header_explains_the_press_then_says_what_to_do_for_its_result_and_its_limits():
    done = render_event_header(ProjectDraftKind.ATTACH, SLUG, "ab12", DraftEventResult.DONE)
    refused = render_event_header(ProjectDraftKind.ATTACH, SLUG, "ab12", DraftEventResult.REFUSED)
    assert done.startswith("This note is about project garden-shed. The owner has just saved proposal ab12, "
                           "the module you proposed to add, by its button or by `$project save`, and code has already "
                           "carried out his choice")
    assert "take the next step the two of you agreed before his save" in done
    assert "nothing changed" not in done
    assert "The save was refused and nothing changed" in refused and "never present the change as made" in refused
    for header in (done, refused):
        assert header.index("You receive this note because") < header.index("answer it once")
        assert header.endswith("do not describe such a change as made or agreed.")


@pytest.mark.parametrize("kind", sorted(EVENT_KINDS, key=lambda k: k.value))
def test_a_stale_refusal_gets_no_turn_but_no_project_and_rejected_still_do(kind):
    assert emits_on_refusal(kind, SaveRefusal.STALE, None) is False
    assert emits_on_refusal(kind, SaveRefusal.NO_PROJECT, None) is True
    assert emits_on_refusal(kind, SaveRefusal.REJECTED, None) is True
