"""A course whose project is closed and opened again (COACHING_PLATFORM_RFC §5.7 row 5): the owner's own close and
reopen (`ProjectCommandService`) over the course's real store, and what the course knows of it afterwards, in the
summary under the learner's next message and on its page."""
from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import pytest

from src.domain.coaching.client_day import client_day
from src.domain.coaching.run_kind import RunKind
from src.domain.coaching.summary import render_summary
from src.domain.coaching_hooks import LifecycleEvent
from src.domain.project_template import ProjectType
from src.domain.ui_messages import UIMessage
from src.infrastructure.coaching.coaching_tool import build_coaching_declaration
from src.services.channel_session_handoff import ChannelSessionHandoff
from src.services.coaching.client_pages import ClientPagesService
from src.services.coaching.programme_lifecycle import ProgrammeLifecycle
from src.services.coaching.programme_reader import ProgrammeReader
from src.services.project_command_service import ProjectCommandQueues, ProjectCommandService
from tests.support.coaching_store_kit import SLUG, USER
from tests.unit.coaching.write_world import ZONE, item
from tests.unit.coaching_types.learning.lesson_world import LessonWorld
from tests.unit.coaching_types.learning.test_learning_records import LEARNING, REGISTRY
from tests.unit.services.test_project_command_service import DM, P1, PACKAGES, SETTING, info
from tests.unit.services.test_project_command_service import World as CommandWorld

SAID = "the project was closed on Tue 2027-03-09 and opened again on Tue 2027-03-16"


class ClosingWorld(LessonWorld):
    """A course in a project that the owner's close and reopen reach."""

    def __init__(self, kit_db) -> None:
        super().__init__(kit_db)
        chat = CommandWorld(kit_db)
        chat.lookup.channels[P1] = info(P1)

        async def setting(_user_id):
            return SETTING

        async def user(_user_id):
            return SimpleNamespace(config=SimpleNamespace(timezone=ZONE))

        self.commands = ProjectCommandService(
            store=self.host.projects, sessions=self.host.sessions,
            packages=replace(PACKAGES, registered_coaching_types=frozenset({ProjectType.LEARNING})),
            bindings=chat.bindings, workspace=self.host.service, workspace_store=self.host.store,
            queues=ProjectCommandQueues(lifecycle=ProgrammeLifecycle(
                REGISTRY, self.store, SimpleNamespace(get_user=user), clock=self.clock).lifecycle),
            handoff=ChannelSessionHandoff(chat.chat_sessions, chat._route, chat._batch),
            notification_state=chat.state, channel_info=chat.lookup, main_setting=setting)
        self.commands._clock = self.clock
        self.chat = chat

    async def close(self) -> None:
        applied = await self.commands.close_project(USER, SLUG, "closed", channel_id=None)
        assert applied.done, applied.reply

    async def reopen(self):
        return await self.commands.bind_here(USER, "slack", P1, "channel", SLUG, reopen=True)

    async def kept(self):
        """The close's fields in every value written of it, the oldest first."""
        log = (await self.store.history(USER, SLUG, "project_closed")).records
        return [dict(v.fields) for v in sorted(log, key=lambda v: v.envelope.at)]


BOTH = {"closed_on": date(2027, 3, 9), "outcome": "closed", "opened_on": date(2027, 3, 16)}


@pytest.fixture
async def world(kit_db):
    w = await ClosingWorld(kit_db).begin()
    await w.chat.state.save_primary(USER, "slack", DM)
    return w


async def test_the_course_knows_that_it_was_closed_and_opened_again_and_for_how_long_it_says_so(world):
    assert "closed on" not in (await world.turn()).note
    world.night()
    await world.close()
    world.night(7)
    applied = await world.reopen()
    assert applied.done and UIMessage.PROJECT_REOPENED in applied.reply.messages()
    assert await world.kept() == [BOTH]
    note = (await world.turn()).note
    assert note.count(SAID) == 1 and "PROGRAMME · unit u1" in note
    world.night(14)
    assert SAID in (await world.turn()).note
    world.night()
    assert SAID not in (await world.turn()).note                    # the record stays, the line does not
    pages = ClientPagesService(ProgrammeReader(world.store, REGISTRY, {}), world.store, clock=world.clock)
    page = await pages.read(USER, SLUG, "programme.md")
    assert "2027-03-09" in page and "2027-03-16" in page


async def test_the_days_message_is_not_told_of_the_close(world):
    await world.close()
    assert (await world.reopen()).done
    root = await world.store.read_root(USER, SLUG)
    day = client_day(world.clock(), ZONE, REGISTRY.entry(root.package).switches.day_cutoff_hour)
    read = await ProgrammeReader(world.store, REGISTRY, {}).read(USER, SLUG, root.package, day, root.start_on, state=True)
    assert "opened again" in render_summary(read, RunKind.CHAT).text
    message = render_summary(read, RunKind.DAY_MESSAGE).text
    assert "PROGRAMME" in message and "opened again" not in message


async def test_a_close_writes_nothing_an_opening_told_twice_is_one_value_and_a_second_pair_is_another(world):
    world.night()
    await world.close()
    world.night()
    await world.close()                                             # the same press again: the first day stands
    assert await world.kept() == []
    world.night(6)
    project = await world.host.projects.get_project(USER, SLUG)
    for _ in range(2):                                              # the host's own write failed after the first
        assert await world.commands._lifecycle(LifecycleEvent.REOPENED, project) is None
    assert await world.kept() == [BOTH]
    assert (await world.reopen()).done and await world.kept() == [BOTH]
    world.night(3)
    await world.close()
    assert (await world.reopen()).done                              # closed and opened again on one day
    again = date(2027, 3, 19)
    assert await world.kept() == [BOTH, {"closed_on": again, "outcome": "closed", "opened_on": again}]
    note = (await world.turn()).note
    assert note.count("opened again on") == 1 and "closed on Fri 2027-03-19 and opened again on Fri 2027-03-19" in note


async def test_an_opening_that_cannot_be_recorded_leaves_the_project_closed_and_the_same_press_completes_it(
        world, monkeypatch):
    async def down(*_args, **_kwargs):
        raise RuntimeError("toy store down")
    world.night()
    await world.close()
    world.night(7)
    with monkeypatch.context() as broken:
        broken.setattr(world.store, "commit", down)
        with pytest.raises(RuntimeError, match="toy store down"):
            await world.reopen()
    closed = await world.host.projects.get_project(USER, SLUG)
    assert closed.archived is not None and closed.archived.outcome == "closed" and await world.kept() == []
    assert (await world.reopen()).done and await world.kept() == [BOTH]


async def test_the_tutor_never_writes_it_and_the_tool_does_not_name_its_fields(world):
    turn = await world.turn()
    refused = await turn.coaching("start", item("set", attribute="project_closed", fields={"outcome": "closed"}))
    assert refused.failed and "project_closed is written by code" in refused.result_str and await world.kept() == []
    fields = build_coaching_declaration(LEARNING)["parameters"]["properties"]["records"]["items"]["properties"]["fields"]
    assert not {"closed_on", "opened_on"} & set(fields["properties"])
