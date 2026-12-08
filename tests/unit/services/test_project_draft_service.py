"""ProjectDraftService's save hands the turn after it to `events` (`src/services/project_draft_service.py`): once the
applier wrote, and once it refused for good; never for a kind whose press ends the conversation, a save with an option,
a refusal that keeps the button, or a code that finds no draft. A failure to queue the turn changes nothing of the save.

The drafts live in the real repository on the evaluating fake; the appliers are scripted (each kind's own applier has
its own tests); the events are recorded."""
import logging
from types import SimpleNamespace
from typing import Any, Optional

import pytest

from src.adapters.firestore_project_draft_repository import FirestoreProjectDraftRepository
from src.domain.exceptions import ProjectDraftRefused
from src.domain.project_command import ProjectReply
from src.domain.project_draft import ProjectDraftKind, SaveOutcome, SaveRefusal
from src.domain.ui_messages import UIMessage
from src.services.project_draft_service import ProjectDraftService
from tests.support.firestore_eval import EvalDb
from tests.support.project_draft_events import USER, RecordingEvents, draft

REPLY = ProjectReply.of(UIMessage.PROJECT_MODULE_ADDED, module="catalogue", slug="garden-shed", files="-")


class Applier:
    """Answers `result`, or raises `refusal`; records the option it was given."""

    def __init__(self, result: Any = REPLY, refusal: Optional[ProjectDraftRefused] = None) -> None:
        self.result, self.refusal, self.options = result, refusal, []

    async def apply(self, draft, code, option=None):
        self.options.append(option)
        if self.refusal is not None:
            raise self.refusal
        return self.result


class World:
    def __init__(self, applier: Applier, events: Optional[RecordingEvents] = None) -> None:
        self.repo = FirestoreProjectDraftRepository(EvalDb(), SimpleNamespace(project_drafts_collection="drafts"))
        self.events = events if events is not None else RecordingEvents()
        self.service = ProjectDraftService(self.repo, {kind: applier for kind in ProjectDraftKind}, events=self.events)

    async def store(self, kind: ProjectDraftKind) -> str:
        code = await self.repo.store_draft(draft(kind), lambda: "ab12")
        assert code == "ab12"
        return code


@pytest.mark.parametrize("kind", [k for k in ProjectDraftKind if k not in (ProjectDraftKind.UNBIND,
                                                                         ProjectDraftKind.ARCHIVE)])
async def test_a_done_save_hands_its_result_over_once_the_draft_is_gone(kind):
    world = World(Applier())
    code = await world.store(kind)
    saved = await world.service.save(USER, code)
    assert [(what, c, value) for what, c, value in world.events.calls] == [("saved", code, saved)]
    assert saved.outcome is SaveOutcome.APPLIED and saved.reply == REPLY
    assert await world.repo.get_draft(USER, code) is None


async def test_an_owner_text_save_hands_over_its_own_outcome():
    world = World(Applier(result=SaveOutcome.SAVED))
    code = await world.store(ProjectDraftKind.BRIEF)
    saved = await world.service.save(USER, code)
    assert world.events.calls == [("saved", code, saved)] and saved.outcome is SaveOutcome.SAVED


@pytest.mark.parametrize("kind", [ProjectDraftKind.UNBIND, ProjectDraftKind.ARCHIVE])
async def test_a_press_that_ends_the_conversation_gets_no_turn(kind):
    world = World(Applier())
    await world.service.save(USER, await world.store(kind))
    assert world.events.calls == []


async def test_a_save_with_an_option_gets_no_turn():
    applier = Applier()
    world = World(applier)
    await world.service.save(USER, await world.store(ProjectDraftKind.MODEL), "fresh")
    assert applier.options == ["fresh"] and world.events.calls == []


@pytest.mark.parametrize("reason", [SaveRefusal.STALE, SaveRefusal.NO_PROJECT, SaveRefusal.REJECTED])
async def test_a_final_refusal_is_handed_over_and_still_raised(reason):
    world = World(Applier(refusal=ProjectDraftRefused(reason, draft(ProjectDraftKind.ATTACH))))
    code = await world.store(ProjectDraftKind.ATTACH)
    with pytest.raises(ProjectDraftRefused) as raised:
        await world.service.save(USER, code)
    assert world.events.calls == [("refused", code, raised.value)]
    assert await world.repo.get_draft(USER, code) is not None          # a refusal leaves the draft


async def test_a_refusal_that_keeps_the_button_gets_no_turn():
    world = World(Applier(refusal=ProjectDraftRefused(SaveRefusal.UNAVAILABLE, draft(ProjectDraftKind.ATTACH))))
    with pytest.raises(ProjectDraftRefused):
        await world.service.save(USER, await world.store(ProjectDraftKind.ATTACH))
    assert world.events.calls == []


async def test_a_refused_close_gets_no_turn():
    world = World(Applier(refusal=ProjectDraftRefused(SaveRefusal.STALE, draft(ProjectDraftKind.ARCHIVE))))
    with pytest.raises(ProjectDraftRefused):
        await world.service.save(USER, await world.store(ProjectDraftKind.ARCHIVE))
    assert world.events.calls == []


async def test_a_code_with_no_draft_or_no_applier_gets_no_turn():
    world = World(Applier())
    with pytest.raises(ProjectDraftRefused) as raised:
        await world.service.save(USER, "zz99")
    assert raised.value.reason is SaveRefusal.NOT_FOUND
    repo = FirestoreProjectDraftRepository(EvalDb(), SimpleNamespace(project_drafts_collection="drafts"))
    code = await repo.store_draft(draft(ProjectDraftKind.ATTACH), lambda: "cd34")
    events = RecordingEvents()
    with pytest.raises(ProjectDraftRefused) as raised:
        await ProjectDraftService(repo, {}, events=events).save(USER, code)
    assert raised.value.reason is SaveRefusal.UNAVAILABLE
    assert world.events.calls == [] and events.calls == []


async def test_a_turn_that_cannot_be_queued_changes_nothing_of_the_save(caplog):
    world = World(Applier(), RecordingEvents(failing=True))
    code = await world.store(ProjectDraftKind.ATTACH)
    with caplog.at_level(logging.ERROR):
        saved = await world.service.save(USER, code)
    assert saved.reply == REPLY and await world.repo.get_draft(USER, code) is None
    assert any("the turn after the save of ab12 (attach of garden-shed" in r.getMessage() for r in caplog.records
               if r.levelno == logging.ERROR)


async def test_a_refusal_whose_turn_cannot_be_queued_still_raises_the_refusal(caplog):
    refusal = ProjectDraftRefused(SaveRefusal.STALE, draft(ProjectDraftKind.ATTACH))
    world = World(Applier(refusal=refusal), RecordingEvents(failing=True))
    with caplog.at_level(logging.ERROR), pytest.raises(ProjectDraftRefused) as raised:
        await world.service.save(USER, await world.store(ProjectDraftKind.ATTACH))
    assert raised.value is refusal
    assert any(r.levelno == logging.ERROR and "was not queued" in r.getMessage() for r in caplog.records)


async def test_without_events_the_save_is_as_before():
    repo = FirestoreProjectDraftRepository(EvalDb(), SimpleNamespace(project_drafts_collection="drafts"))
    code = await repo.store_draft(draft(ProjectDraftKind.ATTACH), lambda: "ab12")
    saved = await ProjectDraftService(repo, {ProjectDraftKind.ATTACH: Applier()}).save(USER, code)
    assert saved.reply == REPLY and await repo.get_draft(USER, code) is None


async def test_a_stale_refusal_queues_no_turn_and_is_still_raised():
    refusal = ProjectDraftRefused(SaveRefusal.STALE, draft(ProjectDraftKind.ATTACH))
    world = World(Applier(refusal=refusal))
    with pytest.raises(ProjectDraftRefused) as raised:
        await world.service.save(USER, await world.store(ProjectDraftKind.ATTACH))
    assert raised.value is refusal
    assert world.events.calls == []
