"""The note of a run that chose to end with no reply (`ProjectStorePort.keep_silent_note`, decisions/project_turn_note.md),
over the real path: `UserNotificationService.notify` starts Smart as a reminder does, the note goes through the project session service to
the store (evaluating Firestore fake), and the project's next run is shown it. The owner sees nothing of such a run."""
import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import src.services.user_notification_service as notification_module
from src.domain.channel_binding import BINDING_KIND_PROJECT, ChannelBinding
from src.domain.notification import NotificationChannel
from src.domain.notification_kind import NotificationKind
from src.domain.notify_result import EMPTY_ANSWER_ERROR
from src.domain.project_turn_keys import PROJECT_EXECUTION_KEY
from src.domain.system_fingerprint import wrap_system
from src.domain.turn_note import ReplyNote
from src.domain.turn_note_render import render_silent_note
from src.infrastructure.notification_sla import NOTIFICATION_SLA
from src.services.project_session_target import ProjectSessionTarget
from src.services.user_notification_service import UserNotificationService
from tests.support.clock_instants import pin_datetime
from tests.support.scripted_llm import ScriptedLLM, tools
from tests.support.tool_e2e import smart_rig
from tests.unit.agents.core.test_smart_project_cache_prefix import (  # noqa: F401  (the `world` fixture)
    ACCOUNT, KEY, OWN, PARTS, SLUG, STORE_CLOCK, USER, ZONE, ProjectPromptBuilder, _own, _texts, world,
)
from tests.unit.agents.core.test_smart_project_turn_note import NOTE, _hint
from tests.unit.services.test_user_notification_service import _LinkChannels

ROOM = "C0SHED"
SILENT = {"reply_purpose": "stayed silent: the felt has not come and nothing is new",
          "expected_answer": "none, since nothing was sent",
          "next_step": "one short line when the felt is there, not before"}
RUN = STORE_CLOCK + timedelta(hours=2)


def _silent_part(request):
    found = [p for p in request.messages[-1].parts if p.text and "Your note on your run of" in p.text]
    return found[0] if found else None


class _Bindings:
    async def get(self, channel_id):
        return ChannelBinding(channel_id=channel_id, agent_type="project", intent="project", created_by=USER,
                              kind=BINDING_KIND_PROJECT, project_slug=SLUG)


class _Room:
    """The project's channel with the notification service in front of a real Smart."""

    def __init__(self, world, monkeypatch) -> None:  # noqa: F811
        self.world, self.monkeypatch = world, monkeypatch
        self.channels = _LinkChannels()
        state = AsyncMock()
        state.get.return_value = NotificationChannel(
            user_id=USER, platform="slack", channel_id=ROOM, updated_at=STORE_CLOCK)
        state.get_primary.return_value = None
        self.llm = ScriptedLLM([])
        self.target = ProjectSessionTarget(_Bindings(), world.sessions)
        self.service = UserNotificationService(
            state_repo=state, channel_factory=self.channels,
            coordinator=SimpleNamespace(route_message=self._route), notification_sla=NOTIFICATION_SLA,
            session_store=AsyncMock(), project_target=self.target)

    async def _route(self, message):
        message.context.pop(PROJECT_EXECUTION_KEY)          # the rig's one scripted model answers every setting
        agent = smart_rig(self.llm, user_id=USER, prompt_builder=ProjectPromptBuilder([]),
                          session_store=self.world.reader, user_timezone=ZONE, project_prompts=self.world.prompts)
        return await agent.execute(message)

    async def fire(self, answer: dict, at, kind=NotificationKind.REMINDER, **kw):
        """One background run that answers `answer`, started at `at`; its result and its request."""
        pin_datetime(self.monkeypatch, notification_module, at)
        self.llm = ScriptedLLM([tools(("deliver_response", {"response": json.dumps(answer)}))])
        result = await self.service.notify(USER, ACCOUNT, "look whether the felt has come", kind=kind,
                                           fire_key=f"fire-{at.isoformat()}", channel_id_override=ROOM,
                                           platform_override="slack", **kw)
        return result, self.llm.requests[0]

    async def project(self):
        return await self.world.store.get_project(USER, SLUG)

    async def silent_note(self):
        return (await self.world.prompts.load(USER, SLUG)).silent_note

    async def turns(self):
        return (await self.world.sessions.load_session(USER, SLUG)).turns


@pytest.fixture
def room(world, monkeypatch):  # noqa: F811
    return _Room(world, monkeypatch)


async def _silence(room, at=RUN, **kw):
    return await room.fire({"full_response": "", "response_summary": "", **SILENT}, at, **kw)


async def test_a_silent_runs_note_is_kept_and_the_owner_and_the_history_see_nothing_of_the_run(room):
    await room.world.turn(OWN[0], PARTS[0])
    before = await room.project()
    result, _ = await _silence(room)
    assert not result.delivered and not result.sent and result.turn_started and result.error == EMPTY_ANSWER_ERROR
    assert room.channels.sent == []
    assert (await room.silent_note()).model_dump() == {**SILENT, "run_started_at": RUN, "missed_at": None}
    assert [t.text for t in await room.turns()] == [OWN[0]]
    assert await room.project() == before                                     # no seq, no turn note, nothing else


async def test_the_next_run_is_shown_it_beside_the_note_on_the_reply_the_owner_may_still_answer(room):
    await room.world.sessions.append_owner_turn(
        USER, SLUG, turn_id="t1", started_at=STORE_CLOCK, text=OWN[0], tool_activity="", answer="Shall I order it?",
        prompt_tokens=None, note=ReplyNote(**NOTE), run_started_at=STORE_CLOCK)
    await _silence(room)
    _, request = await room.world.turn(OWN[1], PARTS[1])
    header, lines = render_silent_note(await room.silent_note(), ZONE)
    part = _silent_part(request)
    assert part.turn_local and part.text == wrap_system(header, KEY) + "\n" + "\n".join(lines)
    assert "the owner saw nothing of it" in part.text and SILENT["next_step"] in part.text
    reply = _hint(SimpleNamespace(requests=[request]))
    assert NOTE["next_step"] in reply.text and "carried no note" not in reply.text


async def test_the_cached_prefix_is_the_same_with_and_without_it(room):
    _, first = await room.world.turn(OWN[0], PARTS[0])
    await _silence(room)
    _, second = await room.world.turn(OWN[1], PARTS[1])
    _, third = await room.world.turn(OWN[2], PARTS[2])
    assert _silent_part(first) is None and _silent_part(second) is not None
    for earlier, later in ((first, second), (second, third)):
        cut = len(earlier.messages) - 1
        assert later.system_instruction == earlier.system_instruction and later.tools == earlier.tools
        assert [_texts(m) for m in later.messages[:cut]] == [_texts(m) for m in earlier.messages[:cut]]
        assert _texts(later.messages[cut]) == _own(earlier.messages[cut])
    assert SILENT["next_step"] not in repr(await room.turns())


async def test_the_next_background_run_reads_it_and_its_own_reply_ends_it(room):
    await _silence(room)
    later = RUN + timedelta(days=1)
    result, request = await room.fire({"full_response": "The felt is here.", "response_summary": "Felt", **NOTE}, later)
    assert [text for _, _, text in room.channels.sent] == ["The felt is here."] and SILENT["next_step"] in _silent_part(request).text
    project = await room.project()
    assert await room.silent_note() is None and project.turn_note.run_started_at == later


async def test_of_two_silent_runs_the_later_ones_note_stands(room):
    await _silence(room)
    again = RUN + timedelta(days=1)
    _, request = await _silence(room, again)
    assert _silent_part(request) is not None and (await room.silent_note()).run_started_at == again


@pytest.mark.parametrize("answer, kind, kw", [
    ({"full_response": "", "response_summary": ""}, NotificationKind.REMINDER, {}),                       # no note in it
    ({"full_response": "", "response_summary": "", **SILENT}, NotificationKind.INTERACTIVE, {}),         # may not be silent
    ({"full_response": "", "response_summary": "", **SILENT}, NotificationKind.REMINDER, {"save_history": False}),
])
async def test_what_leaves_no_note(room, answer, kind, kw):
    await room.fire(answer, RUN, kind, **kw)
    assert await room.silent_note() is None


async def test_a_note_that_cannot_be_written_changes_nothing_of_the_run(room, monkeypatch):
    monkeypatch.setattr(room.world.store, "keep_silent_note", AsyncMock(side_effect=RuntimeError("store down")))
    result, _ = await _silence(room)
    assert result.error == EMPTY_ANSWER_ERROR and result.turn_started and not result.sent


async def test_a_note_that_cannot_be_read_stops_no_turn(room, monkeypatch):
    await _silence(room)
    monkeypatch.setattr(room.world.store, "silent_note", AsyncMock(side_effect=RuntimeError("store down")))
    _, request = await room.world.turn(OWN[1], PARTS[1])
    assert _silent_part(request) is None
    assert len(await room.turns()) == 1
