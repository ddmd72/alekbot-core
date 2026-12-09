"""`$project add` queues the same turn a saved attach proposal gets (`ProjectCommandService` with `events`, the real
`ProjectDraftEventSender` over a recording queue): one `project_draft_event` task in the channel the command ran in,
whose event names the command and quotes the module's procedure when its name enters the project. A refused command
queues nothing, and a queue that fails leaves the command's reply and the attach as they are.

The world is the command service's own (`test_project_command_service.World`), its service rebuilt with `events`."""
import logging

import pytest

from src.adapters.file_localization_adapter import FileLocalizationAdapter
from src.domain.project import AttachedModule
from src.domain.project_draft_event import ProjectDraftEvent
from src.domain.ui_messages import UIMessage
from src.services.channel_session_handoff import ChannelSessionHandoff
from src.services.project_command_service import ProjectCommandQueues, ProjectCommandService
from src.services.project_draft_event_sender import ProjectDraftEventSender
from tests.support.memory_inbox_rhythm import RecordingTaskQueue
from tests.unit.services.test_project_command_service import DM, MATERIALS, P1, PACKAGES, SLUG, World

M = UIMessage
LEARNING_TEXT = PACKAGES.module_package("learning").agent_text


@pytest.fixture
async def world(kit_db):
    w = World(kit_db, folds=False)
    await w.state.save_primary("u1", "slack", DM)
    w.queue = RecordingTaskQueue()
    w.service = ProjectCommandService(
        store=w.store, sessions=w.sessions, packages=PACKAGES, bindings=w.bindings, workspace=w.workspace,
        workspace_store=w.ws, handoff=ChannelSessionHandoff(w.chat_sessions, w._route, w._batch),
        notification_state=w.state, channel_info=w.lookup, main_setting=w._setting, new_id=lambda: "n1",
        queues=ProjectCommandQueues(events=ProjectDraftEventSender(w.queue, FileLocalizationAdapter(),
                                                                   deadline_seconds=720, packages=PACKAGES)))
    assert (await w.run(f"project {SLUG} goal-dispatcher")).messages()[0] is M.PROJECT_CREATED
    return w


async def test_an_added_module_queues_the_turn_that_quotes_its_procedure_in_this_channel(world):
    assert (await world.run("project add learning")).messages() == (M.PROJECT_MODULE_ADDED,)
    [call] = world.queue.created
    event = ProjectDraftEvent.model_validate(call["payload"])
    assert call["task_type"] == "project_draft_event" and call["dedup_key"] == event.key
    assert (event.user_id, event.slug, event.channel, event.code) == ("u1", SLUG, f"slack:{P1}", "n1")
    assert (event.command, event.module, event.module_text) == ("`$project add learning`", "learning", LEARNING_TEXT)
    assert event.reply.startswith(f"Module `learning` is attached to project `{SLUG}`")
    assert event.frame().startswith(f"[System: project {SLUG} — the owner ran the command `$project add learning`: done")
    assert (await world.store.get_project("u1", SLUG)).modules == [MATERIALS, AttachedModule(name="learning")]


async def test_a_second_module_of_a_name_already_there_is_told_without_a_procedure(world):
    await world.run("project add catalogue:kind=sources,fields=url")
    event = ProjectDraftEvent.model_validate(world.queue.created[0]["payload"])
    assert event.command == "`$project add catalogue:kind=sources,fields=url`"
    assert (event.module, event.module_text) == ("", None)      # the materials catalogue's procedure is in force


async def test_a_refused_add_queues_nothing(world):
    assert (await world.run("project add no-such-module")).messages() == (M.PROJECT_ADD_REFUSED,)
    assert world.queue.attempts == []


async def test_a_queue_that_fails_is_logged_and_the_add_stands(world, caplog):
    world.queue.failing = True
    with caplog.at_level(logging.ERROR):
        assert (await world.run("project add learning")).messages() == (M.PROJECT_MODULE_ADDED,)
    assert "was not queued" in caplog.text
    assert (await world.store.get_project("u1", SLUG)).modules == [MATERIALS, AttachedModule(name="learning")]



# ------------------------------------------------------------------------------------------------ $project mode

from datetime import datetime, timezone  # noqa: E402

from src.domain.project import ProjectArchive  # noqa: E402
from src.domain.project_command import ProjectReply  # noqa: E402
from tests.unit.services.test_project_command_service import P2  # noqa: E402


@pytest.mark.parametrize("word, expected", [
    ("goal-dispatcher", (M.PROJECT_MODE_UNCHANGED,)), ("area-topic", (M.PROJECT_MODE_REFUSED,)),
    ("shaping", (M.PROJECT_MODE_REFUSED,)), ("goal-engineer", (M.PROJECT_MODE_SET,))])
async def test_project_mode_sets_a_mode_of_the_channels_project_or_refuses(world, word, expected):
    reply = await world.run(f"project mode {word}")
    assert reply.messages() == expected
    project = await world.store.get_project("u1", SLUG)
    assert project.mode == (word if expected == (M.PROJECT_MODE_SET,) else "goal-dispatcher")


async def test_project_mode_appends_with_no_proposal_the_record_generation_and_one_queued_turn(world):
    await world.run("project mode goal-engineer")
    project = await world.store.get_project("u1", SLUG)
    assert [(e.mode, e.proposal, e.generation) for e in project.modes] == [("goal-dispatcher", None, 0),
                                                                           ("goal-engineer", None, 0)]
    assert project.session.generation == 0
    [call] = world.queue.created
    event = ProjectDraftEvent.model_validate(call["payload"])
    assert (event.kind.value, event.mode, event.previous_mode, event.command) == (
        "mode", "goal-engineer", "goal-dispatcher", "`$project mode goal-engineer`")
    assert event.frame().startswith(f"[System: project {SLUG} — the owner ran the command `$project mode goal-engineer`: done")


async def test_project_mode_outside_a_project_channel_or_in_a_closed_project_changes_nothing(world):
    assert (await world.run("project mode goal-shaping", channel=P2)).messages() == (M.PROJECT_NOT_BOUND,)
    await world.store.archive_project("u1", SLUG, ProjectArchive(outcome="reached", archived_at=datetime(2026, 12, 3, tzinfo=timezone.utc)))
    assert (await world.run("project mode goal-shaping")).messages() == (M.PROJECT_IS_ARCHIVED,)
    assert world.queue.created == []


async def test_the_status_names_the_mode(world):
    reply = await world.run("project")
    # The mode is the status's own sentence (PROJECT_STATUS_MODE), carried as a nested reply in the `mode` field.
    assert dict(next(f for m, f in reply.lines if m is M.PROJECT_STATUS))["mode"] == ProjectReply.of(
        M.PROJECT_STATUS_MODE, mode="goal-dispatcher")



@pytest.mark.parametrize("word, expected", [("goal-engineer", M.PROJECT_MODE_SET),
                                            ("goal-dispatcher", M.PROJECT_MODE_UNCHANGED)])
async def test_project_mode_names_the_project_by_its_title_then_its_id(world, word, expected):
    await world.store.set_names("u1", SLUG, "Garden plan", [], expected_title=None, expected_aliases=[])
    reply = await world.run(f"project mode {word}")
    assert reply.lines == ((expected, {"project": f"Garden plan (`{SLUG}`)", "mode": word}),)
