"""ProjectDraftEventSender (`src/services/project_draft_event_sender.py`): the worker task it queues carries the event the
domain builds, with the reply the owner was shown rendered in English, under the event's key and the given deadline."""
from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.domain.exceptions import ProjectDraftRefused
from src.domain.project_command import ProjectReply
from src.domain.project_draft import ProjectDraftKind, ProjectDraftSaved, SaveOutcome, SaveRefusal
from src.domain.project_draft_event import ProjectDraftEvent
from src.domain.ui_messages import UIMessage
from src.services.project_draft_event_sender import ProjectDraftEventSender
from tests.support.memory_inbox_rhythm import RecordingTaskQueue
from tests.support.project_draft_events import HERE, USER, draft
from tests.support.project_text_world import PACKAGES


def _sender():
    queue = RecordingTaskQueue()
    return ProjectDraftEventSender(queue, FileLocalizationAdapter(), deadline_seconds=720, packages=PACKAGES), queue


async def test_a_done_save_queues_its_event_with_the_reply_in_english():
    sender, queue = _sender()
    reply = ProjectReply.of(UIMessage.PROJECT_MODULE_ADDED, module="catalogue", slug="garden-shed", files="-")
    await sender.saved("ab12", ProjectDraftSaved(outcome=SaveOutcome.APPLIED, draft=draft(ProjectDraftKind.ATTACH),
                                                 reply=reply))
    [call] = queue.created
    event = ProjectDraftEvent.model_validate(call["payload"])
    assert call["task_type"] == "project_draft_event"
    assert call["dedup_key"] == event.key == "project_draft_event:usr-1:ab12:done:applied"
    assert call["deadline_seconds"] == 720
    assert (event.user_id, event.kind.value, event.channel) == (USER, "attach", HERE)
    assert event.reply.startswith("Module `catalogue` is attached to project `garden-shed`")


async def test_an_owner_text_save_renders_its_saved_line():
    sender, queue = _sender()
    await sender.saved("ab12", ProjectDraftSaved(outcome=SaveOutcome.SAVED, draft=draft(ProjectDraftKind.BRIEF)))
    event = ProjectDraftEvent.model_validate(queue.created[0]["payload"])
    assert event.reply == "Saved: the section Brief of project `garden-shed` is in force from your next message."
    assert event.channel is None


async def test_a_final_refusal_queues_a_refused_event_and_one_with_no_draft_queues_nothing():
    sender, queue = _sender()
    await sender.refused("ab12", ProjectDraftRefused(SaveRefusal.STALE, draft(ProjectDraftKind.ATTACH)))
    await sender.refused("cd34", ProjectDraftRefused(SaveRefusal.STALE))
    [call] = queue.attempts
    event = ProjectDraftEvent.model_validate(call["payload"])
    assert (event.result.value, event.outcome, event.code) == ("refused", "stale", "ab12")
    assert event.reply.startswith("Not done: this proposal is out of date")


async def test_the_structure_note_of_a_done_structure_save_travels_with_the_queued_event():
    from src.domain.project_proposal import MoveSpec, StructurePayload
    sender, queue = _sender()
    structure = draft(ProjectDraftKind.RESTRUCTURE)
    structure = structure.model_copy(update={"payload": StructurePayload(
        moves=[MoveSpec(item="T3", source="", target="S1", target_heading="Notes", new_item="N1", line="T3 · a · -",
                        line_digest="d")], children_digest="0", channel_id="C0SHED1", origin=HERE)})
    await sender.saved("ab12", ProjectDraftSaved(outcome=SaveOutcome.APPLIED, draft=structure,
                                                 reply=ProjectReply.of(UIMessage.PROJECT_STRUCTURE_SAVED,
                                                                       project="x", tree="y")))
    event = ProjectDraftEvent.model_validate(queue.created[0]["payload"])
    assert "Moved T3 from the project to S1 as N1." in event.structure_note
    assert event.structure_note in event.label()
